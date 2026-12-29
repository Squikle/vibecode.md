"""One part of a gate (`gate.py`): its run under its locks and slot, its JUnit report read into reds."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import glob
import re
import secrets
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import gate_core as core
import gate_slots
import gate_hold
import hosts
from lock import Lock, say




def fold(reds: list[dict], item: dict) -> None:
    """`item` appended to `reds`, or, when a red of its id is there, counted into it (`tests`): one id failing twice
    (two projects or browsers, a loop) is one red, judged and rerun once, its failed tests all counted."""
    for red in reds:
        if red["id"] == item["id"]:
            red["tests"] = tests(red) + 1
            return
    reds.append(item)


def tests(item: dict) -> int:
    """The failed tests one red stands for."""
    return item.get("tests", 1)


def count(items: list[dict]) -> int:
    """The failed tests of a class of reds: the status line's `known + alone + waited + new` is the part's `failed`."""
    return sum(tests(i) for i in items)


AT = re.compile(r"([\w.\\/-]+\.\w+):(\d+)")  # a `<path>:<line>` in a failure's text


def at_of(text: str, file: str, classname: str) -> str:
    """A red's `at`, `<basename>:<line>`: the last `<path>:<line>` of its failure text in the test's own file (the
    report's `file`, else the classname as a path or a dotted module: `tests.test_x.C` is `test_x.py`); "" when none.
    The base check compares it (`classify`); a known red with `at` matches only there (`listed`)."""
    own = ({re.split(r"[\\/]", file)[-1]} if file else
           {re.split(r"[\\/]", classname)[-1]} | {s + ".py" for s in classname.split(".") if s})
    hits = [f"{name}:{line}" for path, line in AT.findall(text) if (name := re.split(r"[\\/]", path)[-1]) in own]
    return hits[-1] if hits else ""


def parse_junit(paths: list[Path]) -> dict:
    """Passed / failed / skipped and each red (`id` = `<classname>::<name>`, `file` when the report has one, `at`:
    `at_of`); a second failed test of one id folds into its red (`fold`)."""
    out = {"passed": 0, "failed": 0, "skipped": 0, "reds": [], "skipped_ids": [], "passed_ids": []}
    for path in paths:
        try:
            root = ET.parse(path).getroot()
        except (ET.ParseError, OSError) as e:
            out.setdefault("errors", []).append(f"{path.name}: {e}")
            continue
        for case in root.iter("testcase"):
            bad = case.find("failure") if case.find("failure") is not None else case.find("error")
            if bad is not None:
                text = core.hide(bad.get("message") or bad.text or "").strip().splitlines()
                out["failed"] += 1
                red = {"id": f"{case.get('classname', '')}::{case.get('name', '')}", "name": case.get("name", ""),
                       "classname": case.get("classname", ""), "file": case.get("file", ""),
                       "error": (text[0] if text else "failed")[:200]}
                if at := at_of(f"{bad.get('message') or ''}\n{bad.text or ''}", red["file"], red["classname"]):
                    red["at"] = at
                fold(out["reds"], red)
            elif (skip := case.find("skipped")) is not None:
                out["skipped"] += 1  # by id too: a part with a `suite` keeps them (`skips.py`)
                out["skipped_ids"].append({"id": f"{case.get('classname', '')}::{case.get('name', '')}",
                                           "classname": case.get("classname", ""), "file": case.get("file", ""),
                                           "reason": (skip.get("message") or skip.text or "").strip()[:200]})
            else:
                out["passed"] += 1
                out["passed_ids"].append(f"{case.get('classname', '')}::{case.get('name', '')}")
    return out


def reports(at: Path, part: dict) -> list[Path]:
    return [Path(p) for p in sorted(glob.glob(str(at / part["junit"])))]


def shows_pass(tree: Path, part: dict, test: str) -> bool:
    """Whether the reports in `tree` show this very test passed, and red nowhere: a runner given a name that matches no
    test ends with 0 too."""
    got = parse_junit(reports(tree, part))
    return not got.get("errors") and test in got["passed_ids"] and all(r["id"] != test for r in got["reds"])


def add_run(got: dict, one: dict) -> None:
    """One run's report (`parse_junit`) added to the part's: an ordered part's runs make one count and one red list."""
    for key in ("passed", "failed", "skipped"):
        got[key] = got.get(key, 0) + one[key]
    reds = got.setdefault("reds", [])
    for item in one["reds"]:
        before = next((r for r in reds if r["id"] == item["id"]), None)
        if before:
            before["tests"] = tests(before) + tests(item)
        else:
            reds.append(item)
    got.setdefault("skipped_ids", []).extend(one.get("skipped_ids", []))
    if one.get("errors"):
        got.setdefault("errors", []).extend(one["errors"])


def run_cmds(part: dict, config: dict, tree: Path, logs: Path, got: dict, cmds: list[str]):
    """`run_part`'s runs, each read into `got`; the last run's result."""
    name = part["name"]
    end_by = time.monotonic() + part.get("timeout", 30) * 60  # the part's `timeout` is for all its runs
    at = hosts.landed(tree, config["_sha"], part) if part.get("host") else tree  # where its JUnit is read
    for k, one in enumerate(cmds):
        if part.get("stop"):  # a lane's first pass (`mark_stop`): the cap left after the runs before
            one = f"{one} {part['stop_flag'].replace('{n}', str(part['stop'] - got.get('failed', 0)))}"
        if part.get("junit"):
            for old in reports(at, part):
                old.unlink(missing_ok=True)  # a report from an earlier run is not this run's
            folder = Path(part["junit"]).parent  # made here, so a runner that writes but never makes it reports
            if not part.get("host") and not glob.has_magic(str(folder)):
                (at / folder).mkdir(parents=True, exist_ok=True)
        log = logs / (f"{name}.log" if k == 0 else f"{name}.run{k + 1}.log")
        args, shell, cwd = core.command(part, config, tree, core.fill(one, got))
        done = core.run(args, cwd=cwd, shell=shell, env=core.held_env(got),
                        timeout=max(1.0, end_by - time.monotonic()), log=log)
        got["rc"] = done.returncode if not got.get("rc") else got["rc"]  # the first run that failed says it
        where = f" (run {k + 1} of {len(cmds)}, log {log.name})" if len(cmds) > 1 else ""
        if done.returncode == -9:
            got["error"] = f"timed out after {part.get('timeout', 30)} min{where}"
            break
        if part.get("host") and (why := hosts.after(hosts.named(config, part["host"]), config["_sha"], part, tree,
                                                     done.returncode)):
            got["error"] = f"{why}{where}"  # unreachable, or its JUnit did not come back
            break
        if not reported(part):
            break  # one run (ordered parts have a report): judged below
        found = reports(at, part)
        one_run = parse_junit(found)
        add_run(got, one_run)
        if not found:
            got["error"] = f"exit {done.returncode} and no JUnit report at {part['junit']}{where}"
            break
        if done.returncode != 0 and not one_run["reds"]:
            got["error"] = f"exit {done.returncode} with no red test{where}"
            break
        if part.get("stop") and got["failed"] >= part["stop"]:
            got["stopped"] = part["stop"]  # the runner may have left tests unrun: `uncapped` judges that
            break
    return done


def reported(part: dict) -> bool:
    """Whether the part's JUnit is read: a local part's, a host's (`hosts.fetch` brings it); never the old remote's."""
    return bool(part.get("junit")) and (bool(part.get("host")) or not part.get("remote"))


def untested(parts: list[dict], plan: dict, config: dict, changed) -> str:
    """Why a run with no red shows nothing: no test
    ran in it or in the run it reuses, though a part was left out by a word or for want of a machine, or a file changed that
    is no part's. "" when one ran, and when the diff needs none. A part that says `no_tests` and brings no report ran no
    test, however it ended; a reused one brings the count of the run it is of."""
    none = {p["name"] for p in config["parts"] if p.get("no_tests")}
    if any(p.get("carried") or p.get("passed", 0) + p.get("failed", 0) and not (p.get("single") and (p.get("of") or p["name"]) in none)
           for p in parts):
        return ""
    if off := [s for s in plan["skipped"] if s.get("reason") != core.UNTOUCHED]:
        return "no test ran: " + ", ".join(f"{s['name']} was left out ({s.get('reason')})" for s in off)
    files = changed()
    stray = core.strays(files, config, [p.get("paths", ["*"]) for p in config["parts"]])
    if not stray:
        return ""
    every = plan["mode"] != "all" and any(not p.get("no_tests") for p in config["parts"])  # else `--all` ends here again
    return (f"no test ran: {stray[0]} is in no part's `paths` in .kit/ci.json, and no document: `docs_only` counts once it is in main's "
            f".kit/ci.json too; fix: {'gate every part once: kit gate run --all, or ' if every else ''}add it to the `paths` of a part: the coordinator does that, by `kit own`")


def ran(part: dict, cmd: str) -> tuple[str, str]:
    """For a part of another machine that brings no report: its command with a sum behind it, and the line which only a
    shell that ran it writes. An exit 0 alone may come from a machine that did nothing."""
    a, b = (secrets.randbelow(10 ** 8) for _ in "ab")
    return f"( {cmd}\n) && echo kit-gate-ran-$(({a}+{b}))", f"kit-gate-ran-{a + b}"


def run_part(part: dict, config: dict, tree: Path, logs: Path, sha: str) -> dict:
    config["_sha"] = sha
    name, started = part["name"], time.monotonic()
    got = {"name": name, "machine": part.get("host") or (config["remote"]["name"] if part.get("remote") else
                                                         config["name"]),
           "where": "remote" if part.get("remote") else "docker" if part.get("docker") else "host",
           "log": str((logs / f"{name}.log").relative_to(core.home(config))).replace("\\", "/")}
    got["renderer"] = part.get("renderer", "any")
    if part.get("of"):  # a share of a split part (`shares.py`): its known reds and suite are that part's
        got["of"] = part["of"]
    if part.get("heavy") and (why := gate_slots.busy(config)):
        return {**got, "busy": True, "reason": why}
    cmd = part.get("cmd", "").strip()
    if not cmd:
        return {**got, "error": f"no cmd in .kit/ci.json: set this part's `cmd` to the project's "
                       f"{'test' if part['name'] == 'unit' else 'lint, type or build'} command (the set-up's "
                       f"GATE_{part['name'].upper()}, else the first batch of the backlog sets it)"}
    far = part.get("host") or part.get("remote")
    if far and not reported(part) and not part.get("no_tests"):
        return {**got, "unsent": True, "error": "it runs on another machine and names no `junit`, so nothing would show that a "
                "test ran there; fix: its `junit` and its `host`" + (" (a `remote` part sends no report back)" if part.get("remote")
                and not part.get("host") else "") + ', or, for a part that has none, `"no_tests": true` in .kit/ci.json'}
    who, slots = f"gate-{sha[:8]}", []
    end = time.monotonic() + config["wait_minutes"] * 60  # one wait clock: ship gate, software slot, lock, CPU slot
    if part.get("heavy") and not part.get("remote") and (waited := gate_hold.pause(config, end, name)):
        return {**got, "waited": waited}
    lock = Lock(config, part["try_locks"], who, tag=name) if part.get("try_locks") else None
    try:
        # nothing ran on a WAITED: no red, and no time off the part's own `timeout`
        if gate_slots.software(part) and config["software_slots"] > 0:
            slots.append(gate_slots.Slot(config, "software", config["software_slots"], who, name))
            if waited := slots[-1].take(end):
                return {**got, "waited": waited}
        if lock:
            if waited := lock.take(end):
                return {**got, "waited": waited}
            got.update(lock=lock.name, stack=part["locks"].index(lock.name) + 1, **({"moved": lock.moved} if lock.moved else {}))
        if gate_slots.loads(part) and config["cpu_slots"] > 0:
            slots.append(gate_slots.Slot(config, "cpu", config["cpu_slots"], who, name, top=float(config["cpu_max"])))
            if waited := slots[-1].take(end):
                return {**got, "waited": waited}
        started = time.monotonic()
        say(f"$ {name}", console=False)  # its wait is over (it started)
        if part.get("files"):
            cmd = part["files_cmd"].replace("{files}", " ".join(part["files"]))
        if part.get("host"):  # the sha's tree goes to the host (`hosts.py`); never run here instead
            if why := hosts.send(hosts.named(config, part["host"]), sha, part, config["main"]):
                return {**got, "error": why, "unsent": True}
        elif part.get("remote"):  # the remote cannot fetch the lane's commit: push it there first
            r = config["remote"]
            pushed = core.run([*core.PUSH, "-f", r["git"], f"{sha}:refs/heads/ci/{sha[:8]}"],
                              cwd=config["main"], env=core.git_env(), timeout=core.GIT_NET_S)
            if pushed.returncode != 0:
                return {**got, "error": f"push to the remote failed: {core.hide(pushed.stderr or '').strip()[:150]}", "rc": pushed.returncode,
                        "unsent": True}
        # an ordered part (`order_part`): one run per group of files, the likeliest red first; else the one `cmd`
        cmds = ([part["files_cmd"].replace("{files}", " ".join(fs)) for fs in part["runs"]]
                if part.get("runs") and not part.get("files") else [cmd])
        proof = ""
        if far and not reported(part):
            cmds, proof = ([(told := ran(part, cmd))[0]], told[1])
        if len(cmds) > 1:
            got["ordered"] = part["ordered"]
        done = run_cmds(part, config, tree, logs, got, cmds)
        if part.get("host"):
            hosts.clean(hosts.named(config, part["host"]), sha, part)
        if proof and done.returncode == 0 and proof not in (logs / f"{name}.log").read_text(encoding="utf-8", errors="replace"):
            got["error"] = f"{got['machine']} answered 0 but did not run the command: its log lacks the line that shows it"
        if not got.get("error") and not reported(part):  # no per-test report: one test
            ok = done.returncode == 0
            got.update({"single": True, "passed": int(ok), "failed": int(not ok), "skipped": 0,
                        "reds": [] if ok else [{"id": name, "name": name, "classname": "", "file": "",
                                                "error": core.tail(logs / f"{name}.log", 1)}]})
        if got.get("errors") and not got.get("error"):
            got["error"] = got["errors"][0]
        # carried files (`gate_cache`) were tested in the gate they come from
        if (reported(part) and not got.get("error") and not got["passed"] + got["failed"]
                and not part.get("no_tests") and not part.get("carried")):
            got["error"] = (f"ran no test ({got['skipped']} skipped), so it shows nothing; a part that has none: "
                            '`"no_tests": true` in its .kit/ci.json entry')
    finally:
        for slot in slots:
            slot.release()
        if lock:
            lock.release()
    got["seconds"] = round(time.monotonic() - started)
    if not part.get("suite"):
        got.pop("skipped_ids", None)
    return got
