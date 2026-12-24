#!/usr/bin/env python3
"""The local CI gate (`REFERENCE.md`): one call per sha, one status line. Stack-agnostic: `.kit/ci.json`
names the parts (test kinds), their commands, the paths that trigger each and where its JUnit report lands.

    kit gate plan [sha] [--base main] [--parts a b] [--no-remote]   what would run, and why
    kit gate run [sha] [same options] [--keep]       the gate: `.work/ci/<sha8>.json` + one line
    kit gate run [sha] --fresh                       no part reused (`gate_cache.py`); stores
    kit gate run [sha] --only unit tests/test_x.py   quiet (<= 15 lines), never shippable
    kit gate run [sha] ... --stack 2                 each locked part on its 2nd lock (a `lock` list)
    kit gate run [sha] --queue                       all gate slots taken: wait in the line, not HELD
    kit gate run [sha] --urgent --why "<reason>"     first in the line after a ship gate, one at a time
    kit gate status [sha]                            the last run's line again, the gate slots, the line
    kit gate wait [sha] [--only]                     silent while its gate lives, then its lines and exit
    kit gate cancel [sha]                            its live gate killed, its holds freed: CANCELLED
    kit gate ship <sha> [--dry-run]                  `main` published at the sha, its gate passed
    kit gate hosts                                   each host reached, or its refusal and its fix
    kit gate take-over                               this computer's older settings file to its new place

Verdicts: GREEN, KNOWN-RED (every red listed in known-reds.json, or green alone 2 of 2; 3 of 3 for a listed flake),
NEW-RED, BUSY (a heavy part skipped: the machine is busy), WAITED (a lock or a CPU slot stayed taken `wait_minutes`:
nothing ran), ERROR (the gate or a runner broke), STOPPED (a newer head of its branch gates now). Exit 0 only for the
first two. `run` while a gate of the same commit and mode lives: one RUNNING line, exit 4, its logs left whole. Every
gate slot taken (no `--queue`), or STOPPED: exit 3. The precheck refused: exit 6, nothing queued. Stdlib only;
Windows, macOS and Linux. Unknown arguments are an error (argparse), never guessed."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import json
import os
import re
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # `python3 -I` leaves it off
import gate_core as core  # noqa: E402
import gate_queue  # noqa: E402
import gate_slots  # noqa: E402
import gate_hold  # noqa: E402
import gate_part  # noqa: E402
import gate_reds  # noqa: E402
import gate_line  # noqa: E402
import gate_history  # noqa: E402
import gate_pick  # noqa: E402
import gate_cache  # noqa: E402
import gate_ship  # noqa: E402
import gate_cancel  # noqa: E402
import gate_end  # noqa: E402
import hosts  # noqa: E402
import shares  # noqa: E402
import skips  # noqa: E402
from lock import END_AT, SAY_LOG, STOP_AT, Stopped, hold_text, printable, say, since  # noqa: E402


def heirs(below: list[dict], sha: str, known: dict, config: dict) -> list[dict]:
    """The open reds of the commits below, each against its own part and against each part that `sha` names and the red
    commit did not, as the test may be in it now (renamed, split). The two commits' own files are compared: a part of
    this machine's file is not new. Its own part gone, and one of the files cannot be read or the red commit's never
    named it (this machine's file did): against every part."""
    def names(at: str) -> set:
        try:
            shown = core.run(["git", "show", f"{at}:.kit/ci.json"], cwd=config["main"])
            return {p["name"] for p in json.loads(shown.stdout)["parts"]}
        except (ValueError, KeyError, TypeError):
            return set()
    out, now = [], names(sha) if below else set()
    for e in below:
        if e["part"] and now and (then := names(e["sha"])) and e["part"] in then | known.keys():
            out += [e, *({**e, "part": n, "files": None} for n, p in known.items() if n in now - then and hosts.has(p, config))]
        else:
            out.append(e if e["part"] in known else {**e, "part": None, "files": None})
    return out


def build_plan(config: dict, sha: str, base: str, picked: list[str] | None, only: list[str] | None,
               stack: int | None = None) -> dict:
    """The parts the diff (or `--parts`, `--only`) runs. A locked part's `try_locks`: `--stack N` its Nth lock (a part
    with fewer keeps its first); else all of them, the first free taken (a full gate too: a free stack never idles
    while a gate waits for a busy one)."""
    parts, skipped, why = [], [], {}
    known = {p["name"]: p for p in config["parts"]}
    own = core.reds(core.out_dir(config) / f"{sha[:8]}.red")
    opened = [e for e in own if e["open"]]
    red = {n for e in opened for n in ([e["part"]] if e["part"] else known)}  # each runs, whole, until it passes
    if only:
        files: dict[str, list[str]] = {}
        for item in only:
            if item in known:
                files.setdefault(item, [])
                continue
            item = item.replace("\\", "/")
            bare = re.sub(r":\d+$", "", item)  # `tests/x.spec.ts:115` (one test by its line): match the file, pass as given
            owner = next((p for p in config["parts"] if p.get("files_cmd") and core.matches(bare, p.get("match", []))),
                         None)
            if not owner:
                raise SystemExit(f"--only: not a part and no part's `match` takes this file: {item} "
                                 f"(parts: {', '.join(known)})")
            files.setdefault(owner["name"], []).append(item)
        for name, fs in files.items():
            parts.append({**known[name], "files": fs})
            why[name] = "--only"
        mode, changed, since, below = "only", [], "", []
    else:
        since = core.merge_base(sha, base)
        changed = core.changed_files(sha, since)
        below = heirs(core.opened_below(config, sha, since), sha, known, config)
        under = {e["part"] for e in below}
        for p in config["parts"]:
            hit = [f for f in changed if core.matches(f, p.get("paths", ["*"]))]
            # its `paths` say off, but a commit below broke it by another path; one that runs anyway may still carry
            again = not hit and (p["name"] in under or None in under and hosts.has(p, config))
            red_below = {"open_red": True} if again else {"red_below": True} if {p["name"], None} & under else {}
            if p["name"] in picked if picked is not None else hit or again or p["name"] in red:
                parts.append({**p, **red_below})
                why[p["name"]] = ("--parts" if picked is not None else f"{len(hit)} file(s), e.g. {hit[0]}" if hit
                                  else core.UNTOUCHED)
            elif picked is None:
                skipped.append({"name": p["name"], "off": True, "reason": core.UNTOUCHED})
        if picked:
            unknown = sorted(set(picked) - set(known))
            if unknown:
                raise SystemExit(f"--parts: unknown part(s) {', '.join(unknown)} (parts: {', '.join(known)})")
        mode = "parts" if picked is not None else "auto"
    for p in parts:
        if p["name"] in red or p.get("open_red"):
            why[p["name"]] += (f"; a red of {'an earlier run of this commit' if p['name'] in red else 'a commit below'} is "
                               "open: never picked, carried or reused")
            p["open_red"] = True
        elif p.get("red_below"):
            why[p["name"]] += "; a red of a commit below is open: never picked, and what was red runs"
    for p in list(parts):
        if p.get("remote") and (config.get("no_remote") or not config.get("remote")):
            parts.remove(p)
            skipped.append({"name": p["name"], "off": True, "reason": "--no-remote" if config.get("no_remote") else "no remote in the config"})
    shares.split(parts, config, sha, why)  # a part's files cut among hosts: one part per host
    hosts.resolve(parts, config, skipped)
    for p in parts:
        if p.get("lock"):
            p["locks"] = [p["lock"]] if isinstance(p["lock"], str) else list(p["lock"])
            n = len(p["locks"])
            p["try_locks"] = [p["locks"][stack - 1]] if stack and n >= stack else p["locks"][:1] if stack else p["locks"]
    if stack and not any(len(p.get("locks", [])) >= stack for p in parts):
        raise SystemExit(f"--stack {stack}: no part of this run has a lock {stack} (a `lock` list in .kit/ci.json); "
                         "run without --stack")
    for p in parts:
        if mode == "auto" and p.get("pick") and not p.get("open_red") and not p.get("red_below"):
            gate_pick.pick_part(p, config, sha, changed)  # before the order: it sorts the picked files
        if mode == "only" or p.get("order") is not True:
            continue
        if not gate_history.ordered(p):
            p["ordered"] = "not ordered: `order` needs `files_cmd`, `match` and `junit`, and a part on this machine"
            continue
        try:
            gate_history.order_part(p, config, sha, changed)
        except (SystemExit, OSError, KeyError, TypeError, ValueError) as e:  # never fails the plan: runs whole
            p["ordered"] = f"not ordered: {str(e)[:120]}"
    plan = {"sha": sha, "base": base, "since": since, "own": own, "below": below, "mode": mode, "files": len(changed),
            "parts": parts, "why": why,
            "skipped": skipped, "blocked": blocked(opened, red, parts, known, skipped, only, picked),
            "options": {"no_remote": bool(config.get("no_remote")), **({"stack": stack} if stack else {})}}
    gate_cache.carry(plan, config)
    return plan


LEFT_OUT = {"--no-remote": "run it without --no-remote",
            "no remote in the config": "name its `remote` in " + core.PLACE}  # a `skipped` reason: the way back


def blocked(opened: list[dict], red: set, parts: list[dict], known: dict, skipped: list[dict], only, picked) -> str:
    """Why this gate could not end the commit's open reds even if all it runs passes: a part of one is gone from the
    config, or left out here. "" when it can, and for a run of parts picked by hand."""
    if only or set(picked or known) != set(known):
        return ""
    names = red - {p.get("of") or p["name"] for p in parts}
    if opened and not known:
        names = names or {"a line that cannot be read"}
    if not names:
        return ""
    left = {s["name"]: s["reason"] for s in skipped}
    fixes = dict.fromkeys(LEFT_OUT.get(left.get(n), f"name the part again in .kit/ci.json or {core.PLACE}")
                          for n in sorted(names))
    return (f"an earlier run of this commit was red in {', '.join(sorted(names))}, and that red is open, but this gate has no "
            f"such part to run; {' and '.join(fixes)}, or make a new commit")


def describe(plan: dict) -> str:
    lines = [f"PLAN {plan['sha'][:8]} ({plan['mode']}, {plan['files']} files since {(plan.get('since') or '-')[:8]} ({plan['base'] or '-'}))"]
    for p in plan["parts"]:
        where = p.get("host") or ("remote" if p.get("remote") else "docker" if p.get("docker") else "host")
        extra = f" files={' '.join(p['files'])}" if p.get("files") else ""
        extra += f" lock={' or '.join(p['try_locks'])}" if p.get("try_locks") else ""
        extra += f" stop={p['stop']}" if p.get("stop") else ""
        runs = f"; {' then '.join(str(len(r)) for r in p['runs'])} files" if p.get("runs") else ""
        extra += f" order=({p['ordered']}{runs})" if p.get("ordered") else ""
        extra = gate_pick.pick_text(p) + extra + gate_cache.carry_text(p)
        lines.append(f"  run  {p['name']} [{where}]{extra}: {plan['why'].get(p['name'], '')}")
    for s in plan["skipped"]:
        lines.append(f"  skip {s['name']}: {s['reason']}")
    return "\n".join(lines)


def do_run(config: dict, plan: dict, keep: bool, queue: bool = False, name: str = "") -> dict:
    """The run itself, its folder's mark already taken (`take`): the older gates of branch `name` stopped
    (`stop_older`), a gate slot (`gate_turn`) and the ship gate's hold (`gate_hold.hold`; `Held` raised from
    either), then the parts in their machines' lines, each judged alone right after its pass (`gate_line.run`),
    then the base check. A `stop` read in any wait or
    before a part ends it STOPPED, the parts run so far kept."""
    sha, started = plan["sha"], time.monotonic()
    logs = gate_reds.logs_of(config, plan)
    folder, named = logs.name, core.RUN.search(hold_text(logs / "gate.pid"))
    before = plan.get("own") or []  # what the plan knew: a red noted since is news, an old one too
    if plan["mode"] == "only":
        for p in plan["parts"]:
            p["run"] = ".only"  # its folder on another machine, as `folder` is its own here
    logs.mkdir(parents=True, exist_ok=True)
    gate_ship.clear(logs)
    known = gate_reds.load_known()
    gate_reds.mark_stop(plan, config, name, known)
    (logs / "plan.txt").write_text(describe(plan) + "\n", encoding="utf-8")
    SAY_LOG[:], STOP_AT[:] = [logs / "gate.log"], [logs / "stop"]
    if older := gate_slots.stop_older(config, logs, sha, name):
        say(f"stopped the older gate(s) of {name}: {', '.join(older)}")
    parts, stopped, base_run, setup_s = [], "", {}, 0.0
    cache = gate_cache.Cache(config, plan)
    if cache.hits:
        reused = (f"{n} ({p['reused']})" for n, p in cache.hits.items())
        say(f"reused: {', '.join(reused)}")
    with gate_queue.gate_turn(config, sha, gate_queue.needs_slot(plan), queue, gate_hold.ships(plan, config)), \
            gate_hold.hold(config, plan, queue, skip=cache.hits):
        queued = round(time.monotonic() - started)  # the gate line and the ship gate's hold (`gate_flow.py`)
        todo = [p for p in plan["parts"] if p["name"] not in cache.hits]
        tree = gate_slots.export(sha, config, folder) if todo else None
        try:
            if config.get("setup") and todo:
                began = time.monotonic()
                done = core.run(config["setup"], cwd=str(tree), shell=True, timeout=config.get("setup_timeout", 20) * 60,
                                log=logs / "setup.log")
                setup_s = time.monotonic() - began
                if done.returncode != 0:
                    parts.append({"name": "setup", "machine": config["name"], "where": "host", "rc": done.returncode,
                                  "error": f"setup exit {done.returncode}: {core.tail(logs / 'setup.log', 1)}",
                                  "log": str((logs / 'setup.log').relative_to(core.home(config))).replace("\\", "/")})
            if not parts:
                gate_line.run(plan, config, tree, logs, known, cache.hits, parts)
                base_run = gate_reds.judged(parts, plan["parts"], config, tree, logs, sha, known,
                                            lambda: (time.monotonic() - started) / 60, setup_s)
                if tree and (lost := gate_slots.missing(tree, sha)):  # a lint over no files says ok
                    parts.append({"name": "checkout", "machine": config["name"], "where": "host", "error":
                                  f"at the end files of the commit are gone ({lost}), so a part may have passed without "
                                  "them; run it again, and if a command of a part deletes them, correct that command",
                                  "log": str((logs / "gate.log").relative_to(core.home(config))).replace("\\", "/")})
                gate_history.mark_seen(config, sha, parts)
                cache.mark(parts)
                cache.keep([] if parts and parts[-1]["name"] == "checkout" and parts[-1].get("error") else parts)
        except Stopped as e:
            stopped = str(e)
        finally:
            core.end_left()
            if not keep and tree:
                gate_slots.remove(tree)
    why = gate_part.untested(parts, plan, config, lambda: changed_of(plan)) if not stopped and gate_reds.verdict(parts) in core.SHIPPABLE else ""
    if why:
        parts.append({"name": "no-test", "machine": config["name"], "where": "host", "error": why, "unsent": True,
                      "log": str((logs / "plan.txt").relative_to(core.home(config))).replace("\\", "/")})
    flaky = [{"part": p["name"], "id": i} for p in parts for i in p.get("new_flaky", [])]
    now_ns = time.time_ns()  # `at_ns`: two gates of one second never tie (`gate_history.gates`)
    result = {"sha": sha, "at": round(now_ns / 1e9, 3), "at_ns": now_ns, "verdict": "STOPPED" if stopped else gate_reds.verdict(parts),
              "seconds": round(time.monotonic() - started), "queued_s": queued, "mode": plan["mode"],
              "base": plan["base"], "since": plan.get("since"), "options": plan["options"], "parts": parts,
              "skipped": plan["skipped"], **({"run": named[1]} if named else {}),
              "new_flaky": flaky, "reds_before": len(before), "shipped": {},
              "below": [[e["sha"][:8], e["line"]] for e in plan.get("below") or []],  # what `gate_ship.late_red` compares
              "logs": str(logs.relative_to(core.home(config))).replace("\\", "/") + "/",
              **({"stopped": stopped} if stopped else {}), **({"base_run": base_run} if base_run else {}),
              **({"old_base": base_run["base"]} if base_run.get("old") else {})}
    if not stopped and (found := skips.blind(parts, config["parts"], skips.listed(), lambda: changed_of(plan))):
        result["blind"], result["verdict"] = found, skips.judged(result["verdict"], found)
    result["line"] = gate_reds.status_line(result)
    result["reds_before"] += gate_cache.note(config, result, plan["parts"], before)  # before the result, which the next run writes over
    core.write(logs / "result.json", result)
    core.write(core.out_dir(config) / f"{folder}.json", result)
    gate_history.history(config, result)
    return result


def changed_of(plan: dict) -> list[str]:
    """The diff's files (`skips.blind`: a blind test of this diff's file is NEW-RED); none with no merge base."""
    return core.changed_files(plan["sha"], plan["since"]) if plan.get("since") else []


# ---------------------------------------------------------------- main

def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="kit gate", description=__doc__.splitlines()[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--of", choices=("vibecode",), help="a commit of the hidden folder, tested by the kit's own parts")
    ap.add_argument("--config", help="this machine's config (default: <main tree>/.git/vibecode/machine.json)")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("plan", "run"):
        p = sub.add_parser(name)
        p.add_argument("sha", nargs="?", default="HEAD")
        p.add_argument("--base", help="what the diff is measured against (default: ci.json's base, else local main, else origin/main)")
        group = p.add_mutually_exclusive_group()
        group.add_argument("--parts", nargs="+", help="these parts only, whatever the diff")
        group.add_argument("--all", action="store_true", help="every part")
        group.add_argument("--only", nargs="+", help="quiet: part names or test files (a part's `match`); never shippable")
        p.add_argument("--no-remote", action="store_true", help="this machine only: no part on the remote machine")
        p.add_argument("--stack", type=int, help="each locked part on the Nth lock of its `lock` list, never moved "
                                                  "(without it a --only run takes a free one by itself)")
        if name == "run":
            p.add_argument("--keep", action="store_true", help="keep the export (.work/ci/src/<sha8>)")
            p.add_argument("--queue", action="store_true", help="all gate slots taken: wait in the gate line "
                                                                 "(gate_wait_minutes), not HELD")
            p.add_argument("--urgent", action="store_true",
                           help="first in the gate line after a ship gate, one at a time; needs --why, implies "
                                "--queue (gate_queue.urgent)")
            p.add_argument("--why", help="--urgent's reason, in .work/ci/urgent.log")
            p.add_argument("--fresh", action="store_true", help="reuse no part (`gate_cache.py`); what runs is stored")
        else:
            p.add_argument("--json", action="store_true")
    for name in ("status", "cancel"):
        sub.add_parser(name).add_argument("sha", nargs="?", default="HEAD")
    p = sub.add_parser("wait")
    p.add_argument("sha", nargs="?", default="HEAD")
    p.add_argument("--only", action="store_true", help="the --only run's result (default: the later of the two)")
    sub.add_parser("hosts")
    p = sub.add_parser("ship")
    p.add_argument("sha")
    for name in ("--batch", "--what"):
        p.add_argument(name, help="taken and not used: a project's own gate behind `kit gate` may need it")
    p.add_argument("--no-roadmap", action="store_true", help="taken and not used, as --batch")
    p.add_argument("--dry-run", action="store_true", help="print the steps, change nothing")
    return ap


def _stand(config: dict) -> None:
    """git is asked in the current folder: a chat and the tick stand in the hidden one, whose commits are not the project's."""
    if core.kit.HOME:
        try:
            here = core.kit.main_tree(os.getcwd())
        except core.kit.Refused:
            here = None
        if here != core.kit.main_tree(config["main"]):
            os.chdir(config["main"])


def main(argv=None, heard=False) -> int:
    a = parser().parse_args(argv)
    if getattr(a, "urgent", False) and not (a.why or "").strip():
        parser().error('--urgent needs --why "<reason>" (logged in .work/ci/urgent.log)')
    os.environ["GIT_NO_REPLACE_OBJECTS"] = "1"  # the commits themselves, as a push sends them, not `git replace`'s
    core.kit.OF = a.of
    config = core.load(a.config)
    _stand(config)
    if a.cmd == "hosts":
        lines, code = hosts.check(config)
        print(printable("\n".join(lines)))
        return code
    sha = core.git("rev-parse", f"{a.sha}^{{commit}}", cwd=core.caller())  # HEAD: the caller's tree's
    if a.cmd == "ship":
        if not heard:  # past `kit gate ship`, which asks for the owner's words: this file by its path, or an option before the word
            import cli
            cli.his_word(["ship"])
        line = gate_ship.ship(sha, a, config)
        print(printable(line))
        return gate_ship.exit_of_ship(line)
    if verb := {"status": gate_ship.status, "cancel": gate_cancel.cancel}.get(a.cmd):
        text, code = verb(config, sha)
        print(printable(text))
        return code
    if a.cmd == "wait":
        line, code = gate_ship.wait(core.out_dir(config), sha, a.only)
        print(printable(line))
        return code
    try:
        config = core.of_commit(config, sha, a.config)
    except ValueError as e:
        print(printable(f"GATE {sha[:8]} PRECHECK - .kit/ci.json: {e}"))
        return gate_slots.EXIT_PRECHECK
    if a.no_remote:
        config = {**config, "no_remote": True}
    if getattr(a, "fresh", False) and config.get("cache") is not False:
        config = {**config, "cache": "fresh"}
    picked = [p["name"] for p in config["parts"]] if a.all else a.parts
    if a.stack is not None and a.stack < 1:
        raise SystemExit("--stack: 1 or more")
    plan = build_plan(config, sha, a.base or config["base"] or core.default_base(), picked, getattr(a, "only", None),
                      a.stack)
    if a.all:  # every part: merge_gate.py counts it beside auto
        plan["mode"] = "all"
    if not config["parts"] and (new := core.strays(changed_of(plan), config, [])):
        print(printable(f"GATE {sha[:8]} PRECHECK - .kit/ci.json: {new[0]} changed, but {core.NO_PARTS}"))
        return gate_slots.EXIT_PRECHECK
    if plan.get("blocked"):
        print(printable(f"GATE {sha[:8]} PRECHECK - {plan['blocked']}"))
        return gate_slots.EXIT_PRECHECK
    if a.cmd == "plan":
        print(json.dumps(plan, indent=1) if a.json else printable(describe(plan)))
        return 0
    gate_end.tie()
    refuse, said_lines = gate_slots.PRECHECK(config, sha, a.base or config["base"], plan["mode"] == "only")
    if said_lines:
        print(printable(said_lines))
    if refuse:
        return gate_slots.EXIT_PRECHECK
    logs, name = gate_reds.logs_of(config, plan), gate_slots.branch(sha)
    mark = f"sha {sha}\n" + (f"branch {name}\n" if name else "")
    if not gate_ship.take(logs, mark):                    # a second run would wipe the live one's logs and its mark
        print(printable(gate_slots.refused(logs, sha)))
        return core.EXIT_LIVE
    END_AT[:] = [time.time() + core.GATE_S]
    try:
        with gate_queue.urgent(config, sha, a.why if a.urgent else None):
            result = do_run(config, plan, a.keep, a.queue or a.urgent, name)
    except gate_queue.Held as e:
        print(printable(f"GATE {sha[:8]} HELD - {e}; nothing ran"))
        return gate_queue.EXIT_HELD
    except Stopped as e:  # in the gate line, before any part
        print(printable(f"GATE {sha[:8]} STOPPED - {e}; nothing ran"))
        return gate_queue.EXIT_HELD
    except KeyboardInterrupt:
        print(f"GATE {sha[:8]} STOPPED - by Ctrl+C or a stop signal; what it started is ended, no result")
        return gate_queue.EXIT_HELD
    over = "" if plan["mode"] == "only" else gate_ship.over(core.out_dir(config), sha, result)
    print(printable(gate_reds.show(result, quiet=plan["mode"] == "only", note=over)))
    return 1 if over else gate_ship.exit_of(result)


if __name__ == "__main__":
    sys.exit(main())
