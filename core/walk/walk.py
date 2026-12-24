"""The Try steps are walked in a real browser, on a second copy of the app, before the owner gets them. The project says in its
settings file how: `second` starts the copy, `walk` runs one file of steps, `walks` is their folder. It imports nothing of the kit.

  walk.py run  --top <checkout to walk> --settings <app.json> --out <folder> --name <job, or main> [--own <this machine's settings>]
               [--turns <folder>] [--main] [--sha <commit>] [--only <file> ...]
  walk.py show --out <folder>

run   exit 0: every step went well, or there was nothing to walk; 1: no pass: a step is broken or was not walked, or nobody could
      judge it; 2: wrong arguments; 3: not now, run it again
show  the last walk of that folder, with the same exit codes

In `--out`: walk.json (the last walk), walk-<n>.json (earlier ones), walk-dirty.json (with changes that are in no commit: never the
commit's), walk-only.json (only some files), walk/<time>/ (what the copy and the steps printed, and the pictures)."""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections import namedtuple
from pathlib import Path

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parent))  # `python -I` leaves it off
import walk_copy  # noqa: E402
import walk_door  # noqa: E402
import walk_report  # noqa: E402
import walk_turn  # noqa: E402
from walk_copy import Late, NotNow, Wrong  # noqa: E402

STEP_S = 5 * 60  # one file of steps. No limit for all together: under load many good ones may take long
AGAIN_S, GIVE_UP_S = 30, 60 * 60  # a copy that says "not now" is asked again, for so long
WALKED = ("PASS", "PARTLY", "FAIL", "SKIP")  # YIELDED (not now), CUT (a time limit) and UNJUDGED say nothing about the commit
EXITS = {"PASS": 0, "SKIP": 0, "PARTLY": 1, "FAIL": 1, "CUT": 1, "UNJUDGED": 1, "YIELDED": 3}
IDLE = ("docs/", "*.md", "tests/", "test/", ".kit/", "tools/kit/", ".opencode/")  # as in the format: files that never change the app
RUNS, KEPT = 10, 200  # folders of walks, and earlier walk-<n>.json
STEPS = re.compile(r"\.(?:try|spec|test)\.")
Place = namedtuple("Place", "top settings own out turns name main", defaults=(False,))


def turns_folder():
    """One for the machine and this account, whatever the project: two browsers at once slow each other down."""
    return walk_copy.folder().parent


def settings(place):
    """What the project says about the copy and the walk. None: nothing is to be walked here."""
    out, text = walk_copy.said(place.settings, place.own), walk_copy.text
    if "walk" not in out:
        return None
    walk_copy.need(place.settings, text(out["walk"]) and "{spec}" in out["walk"], "walk", "a command with {spec} in it")
    walk_copy.need(place.settings, text(out.get("walks")) and ".." not in Path(out["walks"]).parts and not Path(out["walks"]).is_absolute(), "walks", "a folder, from the project's top")
    walk_copy.need(place.settings, text(out.get("url")), "url", "the address of the owner's app, so that the walk keeps away from it")
    return walk_copy.settings(place.settings, place.own)


def files_of(top, walks):
    """The files of steps, sorted. A helper beside them has no `.try.`, `.spec.` or `.test.` in its name; where none has, all count."""
    all_ = sorted(p for p in (top / walks).glob("*") if p.is_file() and p.name[0] not in "._")
    named = [p for p in all_ if STEPS.search(p.name)]
    return [p.relative_to(top).as_posix() for p in named or all_]


def _below(top, walks):
    """Files of steps in folders below, which nobody walks: the runner gets the ones of the folder itself."""
    return [p.relative_to(top).as_posix() for p in sorted((top / walks).glob("*/**/*")) if p.is_file() and STEPS.search(p.name) and p.suffix.lower() not in walk_report.PICTURES and "node_modules" not in p.parts]


def git(top, *args):
    env = {k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}
    done = subprocess.run(["git", "-c", "core.quotepath=off", *args], cwd=top, env=env, stdin=subprocess.DEVNULL, capture_output=True,
                          creationflags=0x08000000 if walk_copy.WIN else 0)
    if done.returncode:
        raise Wrong(f"git {args[0]} in {top}: {done.stderr.decode('utf-8', 'replace').strip()[:300]}", "see git's message")
    return done.stdout.decode("utf-8", "replace").strip()


# ---- the records

def walks_in(out):
    """Every walk of a commit in this folder that came to an end, the newest first."""
    found = [walk_copy.read(p) for p in out.glob("walk*.json") if re.fullmatch(r"walk(-\d+)?\.json", p.name)]
    return sorted((v for v in found if v and v.get("verdict") in WALKED), key=lambda v: v.get("at", ""), reverse=True)


def covering(out, sha):
    """The newest walk that holds this commit (whole or its first 7 signs or more), or None: nobody walked it yet."""
    short = sha.strip().lower()[:8]
    return next((v for v in walks_in(out) if len(short) >= 7 and any(c.startswith(short) for c in v.get("covers", []))), None)


def _covers(top, last, sha):
    """The commits since the last walk: what a walk of `main` speaks for."""
    if last:
        try:
            return [c[:8] for c in git(top, "rev-list", f"{last}..{sha}").split()] or [sha[:8]]
        except Wrong:  # git does not know the last one any more
            pass
    return [sha[:8]]


def save(place, v, kind=""):
    """An earlier walk is kept as `walk-<n>.json`; one that did not come to its end never takes the place of one that did."""
    path = place.out / f"walk{kind}.json"
    old = walk_copy.read(path)
    if old and v["verdict"] not in WALKED and old.get("head") == v["head"] and old.get("verdict") in WALKED:
        return
    if path.exists():
        number = lambda p: int(p.stem.rsplit("-", 1)[1])
        kept = sorted((p for p in place.out.glob(f"walk{kind}-*.json") if re.fullmatch(rf"walk{kind}-\d+\.json", p.name)), key=number)
        path.replace(path.with_name(f"walk{kind}-{number(kept[-1]) + 1 if kept else 1}.json"))
        for gone in kept[:max(0, len(kept) + 1 - KEPT)]:
            gone.unlink(missing_ok=True)
    walk_copy.write(path, v)


def _new_run(out):
    """A folder for this walk. The newest ones stay, and the one that walk.json speaks of."""
    name = f"{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    folder = next(p for n in range(1000) if not (p := out / "walk" / (name + f"-{n}" * bool(n))).exists())  # never an earlier walk's reports
    folder.mkdir(parents=True)
    now = Path((walk_copy.read(out / "walk.json") or {}).get("log") or "none").name
    for old in sorted(p for p in folder.parent.iterdir() if p.is_dir())[:-RUNS]:
        if old.name not in (now, folder.name):
            shutil.rmtree(old, ignore_errors=True)
    return folder


# ---- one walk

def _say(line):
    print(f"walk: {line}", file=sys.stderr, flush=True)  # a walk that writes to a file shows at once how far it is


def _elsewhere(door, went):
    """The row for what did not go to the copy, or None. `went`: [what was asked, the port or None]."""
    if not went:
        return None
    if any(port == door.own for _, port in went):
        what = f"it went to the owner's own app at port {door.own}"
    else:
        ports = sorted({port for _, port in went if port})
        what = f"it went to port {' and '.join(map(str, ports))} on this machine, which is not the copy's" if ports else "it went to a server on this machine that is not the copy"
    return {"ok": False, "error": f"{what}, and was stopped there: take the address from WALK_URL, or let the copy make its own from {{port}} and {{port2}}",
            "lines": list(dict.fromkeys(asked for asked, _ in went))[:walk_report.LINES]}


def _file(copy, conf, file, n, run, door):
    """Walks one file: its rows. It counts by where its browser really went, whatever names an address."""
    out = run / f"{n:02d}"
    log, report, loose, checks = (run / f"{n:02d}.{x}" for x in ("log", "json", "loose", "checks"))
    temp = copy.work.parent / "temp"  # Windows only: a killed runner clears nothing up there, so its browser's profile has to go with the copy
    temp.mkdir(exist_ok=True)
    walk_copy.remove(out), out.mkdir()  # an earlier attempt that said "not now" left something: none of it counts for this one
    for old in (log, report, loose, checks):
        old.unlink(missing_ok=True)
    before, came = len(door.went), len(door.came)
    code = copy.run(walk_copy.fill(conf["walk"], {"url": copy.url, "spec": file, "out": out}), log, STEP_S, WALK_URL=copy.url, WALK_OUT=str(out), WALK_WORK=str(copy.work),
                    PLAYWRIGHT_JSON_OUTPUT_NAME=str(report), PLAYWRIGHT_JSON_OUTPUT_FILE=str(report),
                    PW_TEST_REPORTER=str(Path(__file__).resolve().parent / "walk_steps.cjs"), WALK_CHECKS=str(checks), **({"TEMP": str(temp), "TMP": str(temp)} if walk_copy.WIN else {}), **door.env(loose, copy.url, copy.port2))
    went = _elsewhere(door, door.went[before:])
    if code == walk_copy.NOT_NOW and not went:
        raise NotNow(f"the steps cannot run now{walk_copy.last_words(log)}")
    rows = walk_report.rows(file, copy.top.resolve(), walk_report.Did(walk_copy.read(report), [json.loads(x) for x in checks.read_text(encoding="utf-8").splitlines()] if checks.exists() else [],
                                                                       code, log.read_text(encoding="utf-8", errors="replace"), out, door.came[came:]))
    if loose.exists():
        why = "it started a browser that nobody can watch, Firefox or WebKit; walk with Chromium"
        rows = [{**r, "ok": None, "unsure": True, "error": why} if r["ok"] or r.get("error") == walk_report.NOT_THERE else r for r in rows]
    return [{"file": file, "step": Path(file).name, "where": file, **went}, *rows] if went else rows


def _walk(place, conf, v, files, run, door):
    """Fills `v`. The copy is gone when it returns, whatever happened."""
    copy = None

    def tell(left):
        if left not in v["notes"]:
            v["notes"].append(left)
            _say(f"{place.name}: {left}")
    try:
        with walk_copy.up(place.top, conf, run / "copy.log", at=place.turns / "copies", tell=tell) as copy:
            _say(f"{place.name}: the copy answers at {copy.url}")
            for n, file in enumerate(files, 1):
                _say(f"{place.name}: {n} of {len(files)}: {file}")
                began = time.monotonic()
                try:
                    rows = _file(copy, conf, file, n, run, door)
                except Late as e:
                    v["steps"].append({"file": file, "step": Path(file).name, "ok": None, "error": str(e)})
                    raise Late(f"{file}: {e}") from None
                v["steps"] += rows
                _say(f"{place.name}: {file}: {walk_report.verdict(rows)}, {time.monotonic() - began:.0f} s")
                if not walk_copy.until(copy.answers, 10):  # after the last one too: who knows then what the steps saw
                    raise Wrong(f"the copy stopped answering in {file}{walk_copy.last_words(copy.log)}", f"see {copy.log}")
        v["verdict"] = walk_report.verdict(v["steps"])
        v["why"] = walk_report.why(v["steps"])
    except BaseException as e:
        v["left"] = getattr(e, "left", "")  # of a start that went wrong
        raise
    finally:
        if left := v.pop("left", "") or copy is not None and copy.left:
            _say(f"{place.name}: the copy did not go: {left}")
            v["left"] = left


def _until_now(place, conf, v, files, run):
    """`_walk`, begun again for a while when the project says "not now" before the first step."""
    end = time.monotonic() + GIVE_UP_S
    with walk_door.Door(conf["own_port"], walk_copy.urllib.parse.urlsplit(conf["url"]).hostname) as door:
        while True:
            try:
                return _walk(place, conf, v, files, run, door)
            except NotNow as e:
                if v["steps"] or time.monotonic() > end:
                    raise
                _say(f"{place.name}: {e}; again in {AGAIN_S} s")
                time.sleep(AGAIN_S)


def _stands(place, conf):
    """What a walk stands on: the commit, the tracked files that are not as in it, each file of steps. To see whether it moved."""
    files = {p: (p.stat().st_size, p.stat().st_mtime_ns) for p in (place.top / conf["walks"]).rglob("*") if p.is_file()}
    return git(place.top, "rev-parse", "HEAD"), set(_changed(place, conf)), files


def _changed(place, conf):
    """In the folder with `main` lie the owner's notes and texts too: what never changes the app does not count there."""
    steps = lambda x: x.startswith(conf["walks"].strip("/") + "/")
    idle = lambda x: any(x.startswith(i) if i.endswith("/") else re.fullmatch(".*".join(map(re.escape, i.split("*"))), x) for i in conf.get("idle", IDLE))
    return [x for x in git(place.top, "diff", "--name-only", "HEAD").splitlines() if not place.main or steps(x) or not idle(x)]


def _moved(top, before, after):
    """In words, or ""."""
    if before[0] != after[0]:
        return f"the folder went on to {after[0][:8]}"
    files = sorted((after[1] ^ before[1]) | {p.relative_to(top).as_posix() for p, was in before[2].items() if after[2].get(p) != was})
    return f"changed meanwhile: {', '.join(files[:5])}" if files else ""


def _blank(place):
    head, last = git(place.top, "rev-parse", "HEAD"), next(iter(walks_in(place.out)), {}).get("head")
    return {"job": place.name, "head": head, "dirty": bool(git(place.top, "status", "--porcelain")), "at": time.strftime("%Y-%m-%d %H:%M:%S"), "verdict": "FAIL",
            "why": "the walk stopped before its end", "covers": _covers(place.top, last, head), "steps": [], "notes": []}


def walk(place, conf, sha=None, only=()):
    """Walks what is in `place.top` now, and answers what it wrote to walk.json. Only for whoever has the turn."""
    v = _blank(place)
    head = v["head"]
    if sha and git(place.top, "rev-parse", "--verify", f"{sha}^{{commit}}") != head:  # its files are what runs: another commit's walk would be a lie
        raise Wrong(f"{place.top} is at {head[:8]}, not at {sha[:8]}", "walk it without a commit, or once that one is checked out")
    kind = "-only" if only else "-dirty" if v["dirty"] and not place.main else ""  # the folder with `main` often holds the owner's loose files
    if "{work}" not in conf["second"]["up"]:
        v["notes"].append("`up` of the copy does not use {work}, so what the copy writes may land in the owner's own data")
    if below := _below(place.top, conf["walks"]):
        v["notes"].append(f"not walked, for they lie in a folder below {conf['walks']}: {', '.join(below[:5])}" + f" and {len(below) - 5} more" * (len(below) > 5))
    try:
        before = _stands(place, conf)
        loose = [*sorted(before[1]), *git(place.top, "ls-files", "-o", "--exclude-standard", "--", conf["walks"]).splitlines()] if place.main and not only else []
        run = _new_run(place.out)
        v["log"] = str(run)
        files = [f for f in files_of(place.top, conf["walks"]) if not only or f in only or Path(f).name in only]
        if files:
            _until_now(place, conf, v, files, run)
        else:
            v.update(verdict="SKIP", why=f"no file of steps in {conf['walks']}")
        if moved := _moved(place.top, before, _stands(place, conf)):  # somebody worked on in it, so it is no commit's walk
            kind, v["moved"] = kind or "-dirty" * (not place.main), moved
        if v["verdict"] in ("PASS", "PARTLY", "FAIL") and (moved or loose):
            v.update(verdict="UNJUDGED", why="; ".join(x for x in (moved or f"it walked changes in no commit: {', '.join(loose[:5])}", v["why"]) if x))
    except NotNow as e:
        v.update(verdict="YIELDED", why=str(e))
    except Late as e:
        v.update(verdict="CUT", why=str(e))
    except Wrong as e:
        v.update(verdict="FAIL", why=f"{e.why}; fix: {e.fix}")
    except Exception as e:  # noqa: BLE001 - nobody watches the walk after a merge: its record has to say it
        v.update(verdict="FAIL", why=f"{type(e).__name__}: {e}")
        raise
    finally:
        if v.get("left") and v["verdict"] in (*WALKED, "UNJUDGED"):
            v.update(verdict="FAIL", why="; ".join(x for x in (v["why"], f"the copy did not go: {v['left']}") if x))
        save(place, v, kind)
    return v


def do(place, sha=None, only=()):
    """`kit walk`: waits for its turn, walks, says what it saw. The exit code."""
    try:
        conf = settings(place)
    except Wrong as e:
        if place.main:  # it runs after a merge, and nobody reads what it prints
            save(place, {**_blank(place), "why": f"{e.why}; fix: {e.fix}"})
        raise
    if conf is None:
        print(f"walk: {place.settings} has no \"walk\", so nothing is walked")
        return 0
    have = files_of(place.top, conf["walks"])
    if unknown := [x for x in only if x not in have and x not in {Path(f).name for f in have}]:
        print(f"gate: no file of steps {' '.join(unknown)}; fix: one of {' '.join(have) or 'none'}", file=sys.stderr)
        return 2
    with walk_turn.turn(place.turns, place.name, f"main {place.top}" if place.main else None, _say) as (end, why):
        if end:
            print(f"walk: {place.name} not walked: {why}")
            return 0 if end == "covered" else 3
        v = walk(place, conf, sha, only)
    say(v)
    return EXITS[v["verdict"]]


def line(v):
    count = {ok: sum(r["ok"] is ok for r in v["steps"]) for ok in (True, False, None)}
    words = {"PASS": "all steps ok", "PARTLY": "no pass", "FAIL": "BROKEN" if count[False] else "did not get to its end", "SKIP": "nothing walked", "CUT": "not finished",
             "UNJUDGED": "nobody could judge it", "YIELDED": "not now, run it again"}
    return (f"walk: {v['job']} at {v['head'][:8]}, {v['at'][:16]}: {words[v['verdict']]} ({count[True]} ok, {count[False]} broken, {count[None]} not walked)"
            + (f": {v['why']}" if v["why"] else ""))


def say(v):
    print(line(v))
    print("\n".join([*walk_report.text(v), *([f"  note: {x}" for x in v.get("notes", [])]), *([f"  all it printed: {v['log']}"] if v.get("log") else [])]))


def show(out):
    v = walk_copy.read(out / "walk.json")
    if not v:
        print(f"walk: nothing walked in {out} yet")
        return 0
    say(v)
    return EXITS[v["verdict"]]


def main(argv=None):
    ask = argparse.ArgumentParser(prog="walk.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("what", choices=("run", "show"))
    path = lambda x: Path(x).resolve()
    ask.add_argument("--out", required=True, type=path)
    for name in ("--top", "--settings", "--own", "--turns"):
        ask.add_argument(name, type=path)
    ask.add_argument("--name", default="main"), ask.add_argument("--sha"), ask.add_argument("--main", action="store_true")
    ask.add_argument("--only", nargs="+", default=[])
    got = ask.parse_args(argv)
    if got.what == "show":
        return show(got.out)
    if not (got.top and got.settings):
        ask.error("run needs --top and --settings")
    try:
        return do(Place(got.top, got.settings, got.own, got.out, got.turns or turns_folder(), got.name, got.main), got.sha, got.only)
    except Wrong as e:
        print(e, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
