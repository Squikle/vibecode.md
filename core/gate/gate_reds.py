"""A gate's reds judged (`gate.py`): known reds, reruns alone, the stop cap's whole run, the mass-red
guard, the verdict and the result lines."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import math
import shutil
import time
from pathlib import Path

import gate_core as core
import gate_slots
import gate_part
import gate_base
import lock
from lock import Lock, check_stop, say


# ---------------------------------------------------------------- known reds and the verdict

def load_known() -> list[dict]:
    return json.loads(core.data("known-reds.json").strip() or "{}").get("reds", [])


def needed(entry: dict | None) -> int:
    """Green runs alone that make a red known: none for a listed red, 3 for a listed flake, 2 for one not listed."""
    return 2 if entry is None else 3 if entry.get("kind") == "flake" else 0


def rerun(parts: list[dict], plan_parts: list[dict], config: dict, tree: Path, logs: Path, sha: str, known: list[dict]) -> None:
    """Each red alone, as often as `needed`, then judged: listed, green alone, or new (new-flaky when green alone
    2 of 2 and not listed: the ship names it so it gets listed). A locked part's runs alone hold the lock it ran under;
    a wait for it past `wait_minutes` leaves the reds that needed them `unjudged` (the part is WAITED, never NEW)."""
    by_name = {p["name"]: p for p in plan_parts}
    for part in parts:
        part.update({"known": 0, "green_alone": 0, "new": [], "new_flaky": []})
        if part.get("error") or part.get("busy") or part.get("waited"):
            continue
        spec = by_name[part["name"]]
        if wide(part, spec, config, tree, logs, sha, known):
            continue
        lock = waited = None
        if part.get("lock") and spec.get("rerun") and any(needed(core.listed(r, part, known))
                                                          for r in part.get("reds", [])):
            lock = Lock(config, [part["lock"]], f"gate-{sha[:8]}", tag=part["name"])
            if waited := lock.take():
                part["waited"], part["unjudged"], lock = "rerun alone: " + waited, 0, None
        try:
            judge_reds(part, spec, config, tree, logs, known, waited)
        finally:
            if lock:
                lock.release()


def judge_reds(part: dict, spec: dict, config: dict, tree: Path, logs: Path, known: list[dict], waited) -> None:
    for i, item in enumerate(part.get("reds", [])):
        entry = core.listed(item, part, known)
        need = needed(entry)
        green = runs = 0
        began = time.monotonic()
        if need and waited:
            part["unjudged"] += gate_part.tests(item)
            item.update(alone="", why="unjudged: its runs alone waited for the lock")
            continue
        if need and spec.get("rerun") and spec.get("junit"):  # without a report nothing shows that the test ran
            cmd = spec["rerun"]
            for k in ("id", "name", "classname", "file"):
                cmd = cmd.replace("{" + k + "}", item[k])
            for n in range(need):
                for old in gate_part.reports(tree, spec):
                    old.unlink(missing_ok=True)
                args, shell, cwd = core.command(spec, config, tree, core.fill(cmd, part))
                done = core.run(args, cwd=cwd, shell=shell, env=core.held_env(part),
                                timeout=spec.get("timeout", 30) * 60, log=logs / f"{part['name']}.alone{i}.{n}.log")
                runs += 1
                if done.returncode != 0:
                    break
                if not gate_part.shows_pass(tree, spec, item["id"]):
                    item["blank"] = "exit 0, but its report does not show this test passed: correct the part's `rerun`"
                    break
                green += 1
        item["alone"] = f"{green}/{runs}" if runs else ""
        if runs:  # one run alone's seconds: what the base check costs (`base_cost`)
            item["alone_s"] = round((time.monotonic() - began) / runs, 1)
        if need == 0:
            part["known"] += gate_part.tests(item)
            item["why"] = "listed"
        elif runs >= need and green == runs:
            part["green_alone"] += gate_part.tests(item)
            item["why"] = f"green alone {green} of {runs}"
            if entry is None:
                part["new_flaky"].append(item["id"])
        else:
            part["new"].append(item)


# The mass-red guard: a first pass with more new reds than `threshold` (max(`wide_least` 20, `wide_share` 5% of the
# part's tests)) is not rerun alone red by red; the whole part runs once more on a quiet machine (no other gate's CPU
# or software slot, CPU under `quiet_cpu` 60%, waited at most `quiet_minutes` 20, then retried anyway). Still over:
# NEW-RED `wide break`, none rerun alone. Under: its reds go on to their runs alone. Why (the source project): a
# CPU-starved browser suite gave 40-129 "new" reds a run, each rerun alone, 110-180 min a gate; a count that large is
# load or a wide break, never 129 separate reds, and a quiet rerun tells which. The first pass's log stays as
# `<part>-first.log`; both runs' counts in `attempts`.

# ---------------------------------------------------------------- the lane's stop cap
# A lane's first pass of a part with `stop_flag` (pytest `--maxfail={n}`, Playwright `--max-failures={n}`) stops at
# `stop_reds` (5) reds plus the known-reds entries that part may meet, so a broken lane hears it in minutes, not after
# the whole suite; a cap of 5 alone stopped a part with 5 or more listed reds on every gate. Never on `main` (or a
# detached tree), a sha already in the base, a remote part, runs alone or the whole rerun. A part stopped with no new
# red runs whole once more without the cap, in the same gate (`uncapped`): its known or green-alone reds say nothing of
# the tests it never ran. (The source project ERRORs it and asks for another gate.)

def mark_stop(plan: dict, config: dict, name: str, known: list[dict]) -> None:
    """`stop` on each part a lane's first pass caps."""
    n = int(config.get("stop_reds", 0))
    if n <= 0 or name in ("", *core.TRUNKS) or plan.get("since") == plan["sha"]:
        return
    for p in plan["parts"]:
        if p.get("stop_flag") and p.get("junit") and not p.get("remote"):
            p["stop"] = n + sum(1 for e in known if e.get("part") in (None, "any", p["name"]))


def uncapped(parts: list[dict], plan_parts: list[dict], config: dict, tree: Path, logs: Path, sha: str,
             known: list[dict]) -> list[str]:
    """Each part stopped at its cap with no new red, run whole once more without it and judged again; the capped
    log kept as `<part>-capped.log`, its flakes and its old reds (the base check's, same id and `at`) carried into
    the whole run. Answers the names of the parts it ran."""
    by_name, ran = {p["name"]: p for p in plan_parts}, []
    for k, part in enumerate(parts):
        if not part.get("stopped") or part.get("new") or any(part.get(x) for x in ("error", "waited", "busy", "wide")):
            continue
        check_stop()
        log = logs / f"{part['name']}.log"
        capped = {"stopped": part["stopped"], "failed": part.get("failed", 0), "log": part.get("log", "")}
        if log.exists():
            capped["log"] = capped["log"][:-len(".log")] + "-capped.log"
            shutil.copyfile(log, log.with_name(f"{part['name']}-capped.log"))
        say(f"{part['name']}: stopped at {part['stopped']} reds, none new: runs whole once more, no cap")
        spec = {key: v for key, v in by_name[part["name"]].items() if key != "stop"}
        got = gate_part.run_part(spec, config, tree, logs, sha)
        rerun([got], [spec], config, tree, logs, sha, known)
        old = {(i["id"], i.get("at")): i for i in part.get("old", [])}
        if carried := [i for i in got.get("new", []) if (i["id"], i.get("at")) in old]:
            got["new"] = [i for i in got["new"] if i not in carried]
            got["old"] = [old[i["id"], i.get("at")] for i in carried]
        got["new_flaky"] = list(dict.fromkeys(part.get("new_flaky", []) + got.get("new_flaky", [])))
        parts[k] = {**got, "capped": capped}
        ran.append(part["name"])
    return ran


def judged(parts: list[dict], plan_parts: list[dict], config: dict, tree: Path, logs: Path, sha: str,
           known: list[dict], minutes, setup_s: float) -> dict:
    """The reds of a gate's parts, each judged alone (`rerun`) in its line right after its pass (`gate_line.py`),
    judged at the base (`old_reds`), then each part stopped at its cap and left with no NEW red run whole
    (`uncapped`): a cap stopped by reds the base check made old must not ship the tests it never ran (review r2,
    `5fb89980`). The whole runs' new reds get their own base check. Answers the result's `base_run`."""
    first = gate_base.old_reds(parts, plan_parts, config, logs, sha, minutes(), setup_s)
    if not (ran := uncapped(parts, plan_parts, config, tree, logs, sha, known)):
        return first
    return joined(first, gate_base.old_reds(parts, plan_parts, config, logs, sha, minutes(), setup_s, names=ran))


def joined(a: dict, b: dict) -> dict:
    """Two base checks' `base_run`s as one: counts summed when both ran; one that did not run adds its why as `also`."""
    if not a or not b:
        return a or b
    if "reds" in a and "reds" in b:
        return {"base": a["base"], "reds": a["reds"] + b["reds"], "old": a["old"] + b["old"],
                "faults": a["faults"] + b["faults"]}
    ran, other = (a, b) if "reds" in a else (b, a)
    return {**ran, "also": other["why"]} if "reds" in ran else {"why": f"{a['why']}; then {b['why']}"}


def fresh(part: dict, known: list[dict]) -> list[dict]:
    """The part's reds that need runs alone (`needed`): not listed as plain reds."""
    return [r for r in part.get("reds", []) if needed(core.listed(r, part, known))]


def threshold(part: dict, config: dict) -> int:
    return max(int(config["wide_least"]), math.ceil(float(config["wide_share"]) * (part.get("passed", 0) + part.get("failed", 0))))


def attempt(part: dict, known: list[dict]) -> dict:
    out = {"passed": part.get("passed", 0), "failed": part.get("failed", 0), "new": len(fresh(part, known)),
           "ids": [r["id"] for r in fresh(part, known)][:5], "log": part.get("log", "")}
    return {**out, **{k: part[k] for k in ("error", "waited") if part.get(k)}}


def quiet(config: dict, sha: str) -> str:
    limit, top, start, told = float(config["quiet_minutes"]), float(config["quiet_cpu"]), time.monotonic(), None
    rooms = [gate_slots.Slot(config, room, int(config[f"{room}_slots"]), f"gate-{sha[:8]}", "quiet") for room in ("cpu", "software")]
    while True:
        busy, cpu, waited = sum(len(s.holders()) for s in rooms), core.CPU(), (time.monotonic() - start) / 60
        if not busy and cpu < top:
            return f"quiet after {waited:.0f} min (CPU {cpu:g}%)"
        if waited >= limit:
            return f"not quiet after {limit:g} min (CPU {cpu:g}%, {busy} other runs): retried anyway"
        if (now := f"waiting for a quiet machine to retry: CPU {cpu:g}%, {busy} other runs") != told:
            say(now)
            told = now
        check_stop()
        time.sleep(lock.WAIT_S)


def wide(part: dict, spec: dict, config: dict, tree: Path, logs: Path, sha: str, known: list[dict]) -> bool:
    """The guard on one part (`rerun`'s, before any run alone): whether it judged the part here (the retry errored
    or waited: the first pass's reds stand, unjudged; or still over: `wide`). False: judge as any part."""
    if (n := len(fresh(part, known))) <= (limit := threshold(part, config)):
        return False
    first, log = attempt(part, known), logs / f"{part['name']}.log"
    if log.exists():
        first["log"] = first["log"][:-len(".log")] + "-first.log"
        shutil.copyfile(log, log.with_name(f"{part['name']}-first.log"))
    say(f"{part['name']}: {n} new reds, over {limit}: one whole quiet retry instead of {n} runs alone")
    calm = quiet(config, sha)
    got = gate_part.run_part(spec, config, tree, logs, sha)
    second = {**attempt(got, known), "after": calm}
    if got.get("error") or got.get("waited"):  # no evidence: the first pass stands, never GREEN
        key = "error" if got.get("error") else "waited"
        part.update(attempts=[first, second], unjudged=n, **{key: "quiet retry: " + got[key]})
        return True
    keep = {k: part[k] for k in ("known", "green_alone", "new", "new_flaky")}
    part.clear()
    part.update(got, attempts=[first, second], **keep)
    if (n := len(fresh(part, known))) <= limit:
        return False
    judge_reds(part, {**spec, "rerun": ""}, config, tree, logs, known, None)  # no runs alone: each not listed is new
    part["wide"] = f"wide break: {n} new reds after a quiet retry ({first['new']} in the first pass; over {limit}, so none rerun alone)"
    return True


def verdict(parts: list[dict]) -> str:
    worst = 0
    for p in parts:
        worst = max(worst, 5 if p.get("error") else 4 if p.get("new") else 3 if p.get("waited") else 2 if p.get("busy")
                    else 1 if p.get("failed") else 0)
    return core.VERDICTS[worst]


def duration(s: float) -> str:
    m, s = divmod(int(round(s)), 60)
    return f"{m}m{s:02d}s"


def part_text(p: dict) -> str:
    text, c = part_words(p), p.get("carried")
    return (f"{text} ({p['reused']})" if p.get("reused") else
            f"{text} (carried {c['from']}, {c['files']} files)" if c else text)


def part_words(p: dict) -> str:
    if p.get("busy"):
        return f"{p['name']} BUSY ({p['reason']})"
    if p.get("error"):
        return f"{p['name']} ERROR"
    if p.get("waited") and "unjudged" not in p:  # nothing ran
        return f"{p['name']} WAITED"
    if p.get("single") and not p.get("failed"):
        return f"{p['name']} ok"
    text = f"{p['name']} {p.get('passed', 0)}/{p.get('failed', 0)}"
    if p.get("failed"):
        bits = ([f"known {p['known']}"] + ([f"alone {p['green_alone']}"] if p["green_alone"] else [])
                + ([f"waited {p['unjudged']}"] if "unjudged" in p else [])
                + ([f"old {gate_part.count(p['old'])}"] if p.get("old") else []) + [f"new {gate_part.count(p['new'])}"])
        text += f" ({', '.join(bits)})"
    return text


def status_line(r: dict) -> str:
    bits = [f"GATE {r['sha'][:8]} {r['verdict']} {duration(r['seconds'])}"] + [part_text(p) for p in r["parts"]]
    bits += [f"{s['name']} off ({s['reason']})" for s in r["skipped"]]
    if r.get("new_flaky"):
        bits.append(f"new-flaky {len(r['new_flaky'])} ({', '.join(f['part'] + ' ' + f['id'] for f in r['new_flaky'])})")
    if r.get("blind"):
        import skips  # noqa: PLC0415 - read by the gate's line only
        bits.append(skips.text(r["blind"]))
    if r.get("untested"):
        bits.append(r["untested"])
    if r.get("stopped"):
        bits.append(f"stopped: {r['stopped']}")
    bits.append("shipped: " + ((r.get("shipped") or {}).get("summary") or "no"))
    return " | ".join(bits)


def details(r: dict) -> list[str]:
    lines = []
    for p in r["parts"]:
        if p.get("error"):
            lines.append(f"  ERROR {p['name']}: {p['error']} (log {p['log']})")
        if p.get("waited"):
            done = f"{p['unjudged']} red(s) unjudged" if "unjudged" in p else "nothing ran"
            lines.append(f"  WAITED {p['name']}: {p['waited']}: {done}; run again when the holder is done")
        if p.get("moved"):
            lines.append(f"  MOVED {p['name']}: {p['moved']}")
        if p.get("wide"):
            lines.append(f"  WIDE {p['name']}: {p['wide']}; first pass {p['attempts'][0]['log']}")
        if p.get("stopped") and p.get("new"):
            lines.append(f"  CAP {p['name']}: stopped at {p['stopped']} reds (a lane's first pass); the tests after "
                         "them never ran")
        for item in p.get("new", []):
            alone = f", alone {item['alone']}" if item.get("alone") else ""
            alone += f" ({item['blank']})" if item.get("blank") else ""
            before = f" [{item['seen']}]" if item.get("seen") else ""  # the red history (`mark_seen`)
            base = f"; {item['base']}" if item.get("base") else ""  # the base check (`old_reds`)
            lines.append(f"  NEW {p['name']} {item['id']}{alone}: {item['error']}{before}{base} (log {p['log']})")
        for item in p.get("old", []):
            lines.append(f"  OLD {p['name']} {item['id']}: {item['why']}; list it: its `listing` in the json")
    if r.get("blind"):
        import skips  # noqa: PLC0415
        lines += skips.lines(r["blind"])
    if b := r.get("base_run"):
        lines.append(f"  BASE {b['base'][:8]}: {b['reds']} NEW red(s) run there alone, {b['old']} old"
                     + "".join(f"; {f['part']} waited: {f['waited']}" for f in b["faults"])
                     + (f"; a second check not run: {b['also']}" if b.get("also") else "")
                     if "reds" in b else f"  BASE not run: {b['why']}")
    return lines


def show(r: dict, quiet: bool, note: str = "") -> str:
    lines = [*([note] if note else []), status_line(r), *details(r)]
    if quiet:
        if len(lines) > core.QUIET_LINES - 1:
            lines = lines[: core.QUIET_LINES - 2] + [f"  ... {len(lines) - core.QUIET_LINES + 2} more in the log"]
        lines.append(f"log: {r['logs']}")
    return "\n".join(lines)


def logs_of(config: dict, plan: dict) -> Path:
    """A run's folder: `.work/ci/<sha8>`, or `<sha8>.only` for a `--only` run."""
    return core.out_dir(config) / (plan["sha"][:8] + (".only" if plan["mode"] == "only" else ""))
