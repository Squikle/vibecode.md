"""The owner's app follows `main`: after a merge it restarts by itself, in the background, one restart at a time.
It imports nothing of the kit, so it runs beside any: the project, its settings file and a folder of its own are arguments.

  follow.py kick|run|status --top <checkout with main> --settings <app.json> --out <folder> [--then <a command as a JSON list>]

kick    asks for a restart and returns at once; a run in the background does it. Nothing when this version is up or on its way
run     restarts it now in any case, and waits for it; also where "follows" is false
status  one line: which version runs, whether `main` is newer, a restart that works. Exit 1: the last one failed, or the app is down; 3: not sure

In `--out`: state.json (the last restart), app.log (all of them), up.log (what its `up` printed), here.json
(this machine's own settings, the owner's). `--then` is started after each restart that worked, and not waited for."""
import argparse
import contextlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

HERE = str(Path(__file__).resolve().parent)
if HERE not in sys.path:
    sys.path.append(HERE)  # it runs by itself too; last, as others have files of these names
from commands import WIN, Wrong, awake, born, hide, side, start, stop, tail, until  # noqa: E402
from keeper import add  # noqa: E402
from place import IDLE, LIMIT_S, Place, git, idle, patient, read, settings, stamp, state, walk_holds, write  # noqa: E402, F401
from running import ALONE, arrived, due, look, newer, same, says, taken  # noqa: E402, F401

ANSWER_S = 60  # from the end of `up` to the first answer; and from that to the right version
SIDE_S = 5 * 60  # `down` and `after`
ROOM_S = 15  # the old app lets go of its port
STAYS_S = 10  # an `up` with no address to ask; and how long a publish looks on after the first answer
SURE_S = 5  # a busy machine may miss one answer: an app that runs is not restarted for that
LOOK_S = 2  # the same, for somebody who waits for the word
FREE_S = 1.5  # an address counts as free when nobody answered there for so long
SOON_S = 2  # a look at the lock takes it for a moment
HOWS = ("kick", "publish", "run")  # who asked, the stronger one last


# ---- one restart

def restart(place, conf, head, was, note):
    """(why it failed or "", its last lines, why it is not sure what runs now, the commit that runs).
    `was`: the state before. `note(pid=, born=, up=)`: the app is a process of ours from here on, or no longer."""
    why, free = _room(place, conf, was)
    before = was.get("doubt") or (ALONE if was.get("pid") else "a restart was cut off" if was.get("running") else "")
    if why:
        return why, tail(place.out / "down.log"), before, None
    fresh = free or conf["version"] and says(place, conf)[0] != head  # then what answers as `head` from here on is this one
    quiet, stage, since = free, "", None  # quiet: nothing answered there for a moment, so what answers afterwards is new

    def fail(why):
        return why, tail(place.log), "a start that failed may have left a part of the new version there" if quiet else before, None

    name, spent = uuid.uuid4().hex, awake()
    patient(lambda: place.ended.unlink(missing_ok=True))
    up = start([sys.executable, "-I", "-X", "utf8", os.path.join(HERE, "keeper.py"), name, str(place.log), str(place.ended), conf["up"]], place.top, None, APP_COMMIT=head)
    note(pid=up.pid, born=(when := born(up.pid)), up=name)
    gone = lambda: note(pid=None, born=None, up=None)
    while True:
        code = _ended(place, name, up)
        if code is not None and stage != "ended":
            gone()
        if code:
            return fail(f"`up` ended with {code}")
        if conf["url"]:
            what, commit, why = arrived(place, conf, head)
            quiet = quiet or what == "away" and not taken(conf)  # two looks in a row, as a busy machine may miss one
        else:
            what, commit, why = "new" if code == 0 or spent() > STAYS_S else "away", head, ""
        if what == "new" and (code == 0 or fresh):
            return "", [], "" if quiet or conf["version"] else f"something answered at {conf['url']} all the time while `up` worked, so it may still be the old version", commit
        now = "ended" if code == 0 else "answers" if free and what != "away" else ""  # it answers, but not as `head`: no more time helps that
        if now != stage:
            stage, since = now, awake()
        over = since() > ANSWER_S if stage else spent() > LIMIT_S
        if over and conf["version"] and same(place, conf, commit, head)[0]:  # it names the state before, and only `idle` files are newer: no fault
            return "", [], "", commit
        if over and stage:
            if what == "unsure":
                return "", [], why, head
            return fail(f"`up` {'ended well' if code == 0 else 'stays'}, but in {ANSWER_S} s {why}")  # one that stays is not ended: it answers
        if over:
            stop(up.pid, when), gone()
            return fail(f"`up` did not end in {LIMIT_S / 60:g} min, and " + (why if fresh else f"something answered at {conf['url']} before it already: the old version, or a program of yours. "
                                                                             "If it is one, close it; if `up` stays, name the command that stops the old version as \"down\""))
        time.sleep(0.3)


def _room(place, conf, was):
    """The old app goes: (why it did not or "", whether nobody answers at its address now)."""
    said = ""
    if conf.get("down"):
        (place.out / "down.log").write_bytes(b"")
        if said := side(conf["down"], place.top, place.out / "down.log", SIDE_S):
            _log(place, [f"  down: {said}"])  # it may just not have run
    stop(was.get("pid"), was.get("born"))
    if not conf["url"]:
        return "", True
    if conf.get("down") or was.get("pid"):
        until(lambda: not taken(conf), ROOM_S)
    free = not until(lambda: taken(conf), FREE_S)
    return f"`down` {said or 'ended well'}, but something still answers at {conf['url']}, so `up` was not started" if conf.get("down") and not free else "", free


def _ended(place, name, keeper):
    """What `up` ended with; None: it still works."""
    code, said = keeper.poll(), read(place.ended)
    return said["code"] if said.get("id") == name else None if code is None else code or 1


def once(place, then, how):
    """Restarts the app unless it runs this state already, or nothing of it changed. Its word goes to state.json and app.log."""
    t0, was, tail_ = time.time(), state(place), []
    code, head = git(place, "rev-parse", "HEAD")
    on, good = git(place, "symbolic-ref", "-q", "--short", "HEAD")[1] or "no branch", was.get("runs")
    save = lambda **more: write(place, {**state(place), **more})
    save(running={"head": head, "at": _now()})
    word, conf, more, form = "skip", None, {}, stamp(place)
    try:
        conf = settings(place)
        if conf is None:
            why = "no `up` in .kit/app.json"
        elif code:
            raise Wrong(f"git cannot read {place.top}", "see `git status` there")
        elif on != "main":
            why = f"the folder is on {on}, not on main"
        else:
            yes, why, runs = due(place, conf, was, head, how, SURE_S)
            if yes:
                why, tail_, doubt, runs = restart(place, conf, head, was, save)
                word, more = "fail" if why else "ok", {"failed": head if why else None, "doubt": doubt, "settings": form}
            elif not runs:
                return save(running=None)
            else:
                more = {"failed": was.get("failed"), "settings": form}
            good = runs or good
    except Exception as e:  # noqa: BLE001 - nobody watches a run in the background: its word has to say it
        word, why = "fail", str(e) if isinstance(e, Wrong) else f"{type(e).__name__}: {e}"
        more = {"failed": head, "doubt": was.get("doubt") or "a restart broke off", "settings": form}
    why = hide(why)
    save(word=word, head=head, runs=good, at=_now(), took=round(time.time() - t0), why=why, tail=tail_, running=None, **more)
    _log(place, [f"{_now()} {head[:8]} {word} {round(time.time() - t0)}s {why}".rstrip(), *(f"  {x}" for x in [*tail_, *([f"not sure which version runs: {more['doubt']}"] if more.get("doubt") else [])])])
    if word == "ok" and then:
        start(then, place.top, None)
    if conf and conf.get("after") and word != "fail" and on == "main":
        _after(place, conf["after"])


def _after(place, command):
    log = place.out / "after.log"
    log.write_bytes(b"")
    try:
        why = side(command, place.top, log, SIDE_S)
    except Exception as e:  # noqa: BLE001 - the app is up either way
        why = f"{type(e).__name__}: {e}"
    said = " / ".join(tail(log))
    if why or said:
        _log(place, [f"  after: {': '.join(x for x in (why, said) if x)}"])


# ---- one at a time

@contextlib.contextmanager
def _locked(place, seconds):
    """True: this run has it. The system frees it when its holder dies."""
    place.out.mkdir(parents=True, exist_ok=True)
    with open(place.lock, "ab") as file:
        def grab(take=True):
            file.seek(0)  # Windows locks from the current position on
            try:
                if WIN:
                    import msvcrt
                    msvcrt.locking(file.fileno(), msvcrt.LK_NBLCK if take else msvcrt.LK_UNLCK, 1)
                else:
                    import fcntl
                    fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB if take else fcntl.LOCK_UN)
                return True
            except OSError:
                return False
        got = until(grab, seconds)
        try:
            yield got
        finally:
            if got:
                grab(False)


def held(place, seconds=0):
    """A run works. `seconds`: not only for the moment in which somebody else looks here."""
    if not place.lock.exists():
        return False
    with _locked(place, seconds) as got:
        return not got


def mark(place, how="kick"):
    """Asks for a restart. "kick": a merge did; "publish": a publish, which tries a failed version again; "run": he did, so there is one in any case."""
    place.out.mkdir(parents=True, exist_ok=True)
    if HOWS.index(how) >= HOWS.index(_asked(place)):
        place.pending.write_text(how, encoding="utf-8")


def _asked(place):
    with contextlib.suppress(OSError):
        if (how := place.pending.read_text(encoding="utf-8")) in HOWS:
            return how
    return HOWS[0]


def run(place, then=None, wait=False):
    """Restarts while one is asked for. Another run works: it sees the mark when it is done, so this one ends."""
    look_once = wait  # another run may have taken the mark just now: then its end is waited for
    while look_once or place.pending.exists():
        look_once = False
        with _locked(place, LIMIT_S * 2 if wait else SOON_S) as got:
            if not got:
                return 3 if wait else 0
            while place.pending.exists():
                how = _asked(place)
                place.pending.unlink(missing_ok=True)
                once(place, then, how)
    return 1 if state(place).get("word") == "fail" else 0


def _known(place, conf):
    """What to say when `main` as it is now is on its way, or was dealt with and nothing is due; "" else: then a run looks."""
    head = git(place, "rev-parse", "HEAD")[1][:64]
    if head and held(place, 0.5):  # a mark is taken away before `main` is read, so one that is still there means this state too
        if place.pending.exists() or (state(place).get("running") or {}).get("head") == head:
            return f"app: {head[:8]} is on its way up already, so nothing more is started"
        return ""
    s = state(place)
    if not head or place.pending.exists():
        return ""
    yes, why, _ = due(place, conf, s, head, "kick", 1)
    return "" if yes or head not in (s.get("head"), s.get("failed")) else f"app: nothing restarts for {head[:8]}: {why}"


def kick(place, then=None):
    if (conf := settings(place)) is None:
        return "app: no `up` in .kit/app.json, so nothing restarts"
    if not conf["follows"]:
        return 'app: it does not follow main here ("follows" is false), so nothing restarts'
    if known := _known(place, conf):
        return known
    mark(place)
    start([sys.executable, "-I", "-X", "utf8", str(Path(__file__).resolve()), "marked", *_args(place, then)], place.top, None)
    return "app: restarts in the background"


def publish(place, sha, then=None):
    """For a publish of `sha`: the app runs it, or a later state of `main`. (0, "" or that nobody saw it), (1, why it does not) or
    (3, why it is not sure), as `status` ends. A merge just before asked too: then this waits for that one restart, and finds nothing left to do."""
    mark(place, "publish")
    if run(place, then, wait=True) == 3:
        return 3, "another restart of the app still works on it: `kit app status`"
    now = state(place)
    if now.get("pid"):  # an `up` like `docker compose up --wait` may still find that the start failed
        until(lambda: born(now["pid"]) != now["born"], STAYS_S)
        now = state(place)
    conf = settings(place)
    what, runs, doubt = look(place, conf, now, LOOK_S)
    doubt = hide(doubt)
    if now["word"] == "fail":
        return 1, ": ".join([now["why"], *now["tail"][-1:]])
    if what == "unsure":
        return 3, f"not sure which version runs: {doubt}. `kit app run` restarts it"
    if what == "down" or not runs or git(place, "merge-base", "--is-ancestor", sha, runs)[0] and not same(place, conf, runs, sha)[0]:  # only `idle` files newer: no restart was due
        return 1, f"the app runs {(runs if runs and what == 'up' else 'nothing')[:8]}, which does not hold {sha[:8]}: {now['why']}"
    return 0, doubt


def walk(conf, kit):
    """For `then`: the command that walks the Try steps on `main`, where the project has some and `kit` has the part."""
    if (conf or {}).get("walk") and (kit.parent / "walk" / "cli.py").is_file():
        return [sys.executable, "-I", "-X", "utf8", str(kit), "walk", "main"]


def _args(place, then):
    return ["--top", str(place.top), "--settings", str(place.settings), "--out", str(place.out), *(["--then", json.dumps(then)] if then else [])]


# ---- what it leaves and says

def _log(place, lines):
    with open(place.out / "app.log", "a+b") as out:
        add(out, "".join(f"{x}\n" for x in lines).encode())


def _now():
    return time.strftime("%Y-%m-%d %H:%M:%S")


def status(place):
    """(one line, its exit code: 0 sure and well, 1 the last start failed or the app is down, 3 not sure which version runs)."""
    if (conf := settings(place)) is None:
        return "app: no `up` in .kit/app.json, so the kit leaves the app alone", 0
    also = "" if conf["follows"] else " | it does not follow main here"
    busy, s = held(place, 0.5), state(place)
    if busy:
        now, runs = s.get("running") or {"at": _now(), "head": ""}, s.get("runs")
        return (f"app: a restart is running since {now['at'][11:16]}" + f", to {now['head'][:8]}" * bool(now["head"]) + ", and one more after it" * place.pending.exists()
                + f" | before it: {(runs or '')[:8]}" * bool(runs) + also), 0
    what, runs, doubt = look(place, conf, s, LOOK_S)
    doubt = hide(doubt)  # each piece by itself: behind a password the rest of its line goes too
    main, name = git(place, "rev-parse", "--verify", "-q", "refs/heads/main")[1], (runs or "")[:8]
    gone = hide(f"{conf['url']}{conf['answers']} does not answer 200 now") if conf["url"] else "it does not run now"
    unsure, more, code = f"not sure which version runs: {doubt}", newer(place, conf, runs, main), 0
    if s.get("word") == "fail":
        code, more = 1, "" if s["head"] == main else more
        line = f"app: FAILED {(s['head'] or '')[:8]} {s['at'][11:16]} {s['took']}s {s['why']}" + (f": {s['tail'][-1][:160]}" if s.get("tail") else "") + "; "
        if what == "unsure":
            line += unsure
        elif conf["version"] and what == "up":
            line += f"the app says that it runs {name}"
        else:
            line += f"before it: {name}, " * bool(runs and runs != s["head"]) + ("it still answers" if what == "up" else gone)
    elif what == "unsure":
        line, code = f"app: {unsure}", 3
        more = f"main is at {main[:8]}" * bool(main)
    elif not s.get("word") and what == "down":
        line, more = "app: not started by the kit yet", ""
    elif what == "down":
        line, code = f"app: DOWN {name} | {gone} | {s['at'][11:16]} {s['word']} {s['why']}".rstrip(), 1
    else:
        line = f"app: {s.get('word') or 'ok'} {name}" + (f" {s['at'][11:16]} {s['took']}s {s['why']}".rstrip() if s.get("word") else "") + f" | {doubt}" * bool(doubt)
    if place.pending.exists() and time.time() - place.pending.stat().st_mtime > ANSWER_S:
        more = " | ".join(x for x in (more, "asked for, and nobody works on it: `kit app run` does it") if x)
    return line + f" | {more}" * bool(more) + also, code


def do(what, place, then=None):
    if what == "kick":
        print(kick(place, then))
        return 0
    if what != "status":
        if what == "run" and settings(place) is not None:  # broken settings are said here, not only in the state
            mark(place, "run")
        try:
            code = run(place, then, wait=what == "run")
        except Exception as e:  # noqa: BLE001 - nobody watches the one in the background
            _log(place, [f"{_now()} broke off: {type(e).__name__}: {e}"])
            raise
        if what == "marked":
            return code
        if code == 3:
            print("app: another run still works on it")
            return code
    line, code = status(place)
    print(line)
    return code


def main(argv=None):
    ask = argparse.ArgumentParser(prog="follow.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ask.add_argument("what", choices=("kick", "run", "marked", "status"))
    for name in ("--top", "--settings", "--out"):
        ask.add_argument(name, required=True, type=lambda x: Path(x).resolve())
    ask.add_argument("--then", type=json.loads)
    got = ask.parse_args(argv)
    try:
        return do(got.what, Place(got.top, got.settings, got.out), got.then)
    except Wrong as e:
        print(hide(str(e)), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
