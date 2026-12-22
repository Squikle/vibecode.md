"""What earlier gates say (`gate.py`): the history log, the red history on each NEW line and the
fail-first order."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import datetime
import json
import re
from pathlib import Path

import gate_core as core
import gate_part
from lock import say, stamp


HISTORY = ("# Gate runs\n\nAppended by `core/gate/gate.py`: one line per run, one per new red and new flaky test. Never "
           "read by an agent.\n\n")


def history_lines(r: dict, stamp: str) -> list[str]:
    """The gate's history, a line each: `- date time TYPE key=value ...`."""
    q = lambda s: " ".join(str(s).replace('"', "'").split())[:160]
    parts = ", ".join(f"{p['name']} {p.get('passed', 0)}/{p.get('failed', 0)}" for p in r["parts"])
    new = sum(gate_part.count(p.get("new", [])) for p in r["parts"])
    lines = [f'- {stamp} GATE verdict={r["verdict"]} sha={r["sha"][:8]} mode={r["mode"]} seconds={r["seconds"]} '
             f'new={new} flaky={len(r.get("new_flaky", []))} parts="{q(parts)}"']
    for p in r["parts"]:
        flaky = set(p.get("new_flaky", []))
        for kind, items in (("RED", p.get("new", [])), ("FLAKY", [i for i in p.get("reds", []) if i.get("id") in flaky])):
            for item in items:
                lines.append(f'- {stamp} {kind} test="{q(item.get("name") or item.get("id", "?"))}" part={p["name"]} '
                             f'machine={p.get("machine", "?")} sha={r["sha"][:8]}'
                             + (f' file="{q(item["file"])}"' if item.get("file") else ""))
    return lines


def history(config: dict, r: dict) -> None:
    """Append the run to `<main>/.work/log/gate.md` (red history by test and machine, gate times). Never fails the gate."""
    try:
        path = Path(config["main"]) / ".work" / "log" / "gate.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        text = "\n".join(history_lines(r, datetime.datetime.now().strftime("%Y-%m-%d %H:%M"))) + "\n"
        with path.open("a", encoding="utf-8", newline="\n") as f:
            f.write((HISTORY if f.tell() == 0 else "") + text)
    except (OSError, KeyError, TypeError) as e:
        say(f"gate history not written: {e}")


# ---------------------------------------------------------------- the red history
# Per (part, test id): the gates it was red in and NEW in, the first sha it was NEW at, derived from the per-sha
# results `.work/ci/<sha8>.json` the gate already writes: no file of its own, none rewritten by many gates. A NEW
# line says `NEW in 5 gates since 3c5a6ad0`, so a red found again at every retry reads apart from a fresh one. Why
# (the source project): 65 of 83 NEW reds of three parts were NEW in an earlier gate too, and nothing said so. A sha
# counts once (a rerun overwrites its file); gates are ordered by the result's `at` (its end), never the file's
# time, which `ship` moves when it writes `shipped`. A reader: it judges nothing.

GATE_JSON = re.compile(r"^[0-9a-f]{8}\.json$")  # `<sha8>.json`: never `.only`, `machine.json` or the rest


def gates(folder: Path) -> list[dict]:
    """The gates' results in `folder`, oldest first by `at_ns` (an older result's `at` in seconds, the file's time for
    one with neither), a tie by the order the files were written; a file not read or not a gate's (no `sha` or
    `parts`) is left out, and so is one that is not its sha's newest run (`core.named`): no later gate builds on it."""
    out = []
    for path in Path(folder).glob("*.json"):
        if not GATE_JSON.match(path.name) or not core.named(path.with_suffix(""), path):
            continue
        try:
            data, written = json.loads(path.read_text(encoding="utf-8")), path.stat().st_mtime_ns
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("sha") and isinstance(data.get("parts"), list):
            at = data.get("at")
            at = at if isinstance(at, (int, float)) and not isinstance(at, bool) else written / 1e9
            g = {**data, "at": at}
            out.append((at_ns(g), written, data["sha"], g))
    # a tie in `at_ns` (an older result's `at` to the second: a red and its fix gate ending in one second) goes by the
    # order the files were written, never by sha: the carry took the red gate as the newest (kit-trial-fixes-6 review)
    return [g for *_, g in sorted(out, key=lambda t: t[:3])]


def at_ns(result: dict) -> int:
    """A gate's end in nanoseconds: its `at_ns`, else its `at` (seconds, an older result's)."""
    ns = result.get("at_ns")
    return ns if isinstance(ns, int) and not isinstance(ns, bool) else int(float(result["at"]) * 1_000_000_000)


def red_history(results: list[dict], skip: str = "") -> dict[tuple[str, str], dict]:
    """Per `(part, id)`: `red` (the gates it was red in, known or not), `new` (those it was NEW in), `first` (the sha8
    of its first NEW gate, "" if never), `last`, `shas` (its red gates' sha8s, oldest first). `skip`: a sha (8
    characters at least) left out, the gate judged now."""
    if skip and len(skip) < 8:  # a shorter prefix would skip many gates
        raise ValueError(f"skip {skip!r}: give at least 8 characters of the sha")
    out: dict[tuple[str, str], dict] = {}
    for result in results:
        sha = result["sha"][:8]
        if skip and result["sha"].startswith(skip[:8]):
            continue
        for part in result["parts"]:
            new, old = ({i["id"] for i in part.get(k, []) if isinstance(i, dict) and i.get("id")} for k in ("new", "old"))
            items = {i["id"]: i for i in [*part.get("reds", []), *part.get("new", []), *part.get("old", [])]
                     if isinstance(i, dict) and i.get("id")}
            for test in sorted(items):
                h = out.setdefault((part["name"], test), {"part": part["name"], "id": test, "red": 0, "new": 0,
                                                          "old": 0, "first": "", "last": "", "shas": [],
                                                          "file": items[test].get("file", ""),
                                                          "classname": items[test].get("classname", "")})
                h.update(red=h["red"] + 1, last=sha, shas=[*h["shas"], sha])
                if test in new:
                    h.update(new=h["new"] + 1, first=h["first"] or sha)
                if test in old:
                    h["old"] += 1
    return out


def seen(hist: dict, part: str, test: str) -> str:
    """A NEW red's words: `NEW in 5 gates since 3c5a6ad0`, `old in 5 gates` (red at the base each time), `red in 2
    gates, never NEW` (known there, `, old in 1` when the base check judged it old in some), or "" for a red no earlier
    gate had."""
    h = hist.get((part, test))
    if not h:
        return ""
    if h["new"]:
        return f"NEW in {h['new']} gate{'s' if h['new'] > 1 else ''} since {h['first']}"
    if h.get("old", 0) == h["red"]:
        return f"old in {h['red']} gate{'s' if h['red'] > 1 else ''}"
    return f"red in {h['red']} gate{'s' if h['red'] > 1 else ''}, never NEW" + (f", old in {h['old']}" if h.get("old") else "")


def hot(hist: dict, part: str | None = None, least: int = 1, within: set[str] | None = None) -> list[str]:
    """The ids red in at least `least` gates (of `part`, or any), most gates first; `within`: only those red in one of
    these sha8s (`recent`)."""
    rows = [h for h in hist.values() if (part is None or h["part"] == part) and h["red"] >= least
            and (within is None or within & set(h["shas"]))]
    return [h["id"] for h in sorted(rows, key=lambda h: (-h["red"], -h["new"], h["id"]))]


def recent(results: list[dict], last: int) -> set[str]:
    """The sha8s of the last `last` gates (`gates` order: oldest first)."""
    return {g["sha"][:8] for g in results[-last:]} if last > 0 else set()


# ---------------------------------------------------------------- the fail-first order
# A part with `"order": true` (and `files_cmd`, `match`, `junit`) runs its test files the likeliest red first, so a
# real red shows in its log in minutes, not at the end of an hour: first the files of its tests red in the last
# `ORDER_GATES` gates (most gates first), then the files the diff changed, then the rest. Two runs of `files_cmd`, the
# first two groups, then the rest: a runner may sort the files it is given (Playwright walks its test folder by name and
# only filters by them), so only a run of their own keeps them first. Order only, no early stop: every file still
# runs, and the verdict is the same in any order (a stop with its one red green alone would say KNOWN-RED with the
# rest unrun). No red before and no changed file: the part runs its `cmd` whole, as without `order`.

ORDER_GATES = 20


def tracked(sha: str, root) -> list[str]:
    return core.paths(core.git("ls-tree", "-r", "--name-only", "-z", sha, cwd=root))


def file_of(red: dict, files: list[str]) -> str:
    """The test file of a red (its history entry): the report's `file`, else the file its classname names
    (`tests.test_x.TestY` is `tests/test_x.py`; Playwright's `login.spec.ts`); "" when none of `files` fits."""
    want, cls = (red.get("file") or "").replace("\\", "/"), red.get("classname") or red.get("id", "").split("::")[0]
    for f in files:
        dotted = f.rsplit(".", 1)[0].replace("/", ".")
        if want and (f == want or f.endswith("/" + want)):
            return f
        if not want and cls and (cls in (f, dotted) or f.endswith("/" + cls) or cls.startswith(dotted + ".")):
            return f
    return ""


def fail_first(files: list[str], red: list[str], changed: list[str]) -> list[list[str]]:
    """`files` as the runs that keep the order: those of `red` (most gates first) and `changed`, then the rest; the
    same files, each once. None when nothing goes first."""
    given = list(dict.fromkeys(files))
    have = set(given)
    first = [f for f in dict.fromkeys([*red, *changed]) if f in have]
    return [run for run in (first, [f for f in given if f not in first]) if run] if first else []


def order_part(part: dict, config: dict, sha: str, changed: list[str]) -> None:
    """`runs` (`fail_first`) and the plan's words on an ordered part."""
    files = part.get("picked") or [f for f in tracked(sha, config["main"]) if core.matches(f, part.get("match", []))]
    results = gates(core.out_dir(config))
    hist = red_history(results, skip=sha)
    ids = hot(hist, part["name"], within=recent(results, ORDER_GATES))
    red = [f for f in (file_of(hist[(part["name"], i)], files) for i in ids) if f]
    mine = [f for f in changed if f in set(files)]
    if runs := fail_first(files, red, mine):
        first = runs[0]
        part["runs"] = runs
        part["ordered"] = (f"{len(set(red) & set(first))} red before, {len(set(first) - set(red))} changed first "
                           f"of {len(files)} files")
    else:
        part["ordered"] = "nothing red before or changed: one run"


def ordered(part: dict) -> bool:
    """A part `order` applies to: `"order": true` with `files_cmd`, `match` and `junit`, on this machine."""
    return (part.get("order") is True and bool(part.get("files_cmd")) and bool(part.get("match"))
            and bool(part.get("junit")) and not part.get("remote"))


def mark_seen(config: dict, sha: str, parts: list[dict]) -> None:
    """Each NEW red's `seen` words from the earlier gates (this sha's own result left out). Never fails the gate."""
    if not any(p.get("new") for p in parts):
        return
    try:
        hist = red_history(gates(core.out_dir(config)), skip=sha)
    except (OSError, KeyError, TypeError, ValueError) as e:
        say(f"red history not read: {e}")
        return
    for p in parts:
        for item in p.get("new", []):
            if words := seen(hist, p["name"], item["id"]):
                item["seen"] = words
