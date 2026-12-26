"""Work that is not merged yet, opened in the browser: all open jobs together or one alone, on a second copy of the app. It imports nothing
of the kit; the copy itself comes from `walk/walk_copy.py`, the one starter.

  press(place, job)  open it, or take in what is newer; it answers at once, with the state
  status(place)      the state
  off(place)         ends it, and returns when it is gone
  keep(place)        the keeper: the one program behind an open preview. `place.keeper()` starts it

The keeper makes a checkout of its own (a clone that shares the project's objects, so nothing is written into the project's repository),
merges the jobs there, starts the copy and stays until `off`, or until `LIFE_S` after the last press. When it is killed, the process beside
its copy ends that; its folder has the form of a copy's, so the next `walk_copy.tidy`, whoever calls it, removes it.

In `place.out`: want.json (what the last press asked for), state.json (what is there), press.lock (held for a moment by whoever changes one
of them), keeper.lock (held as long as the keeper lives), logs/."""
import contextlib
import ctypes
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import namedtuple
from pathlib import Path

if str(Path(__file__).resolve().parents[1] / "walk") not in sys.path:
    sys.path.append(str(Path(__file__).resolve().parents[1] / "walk"))  # `python -I` leaves it off
import walk_copy  # noqa: E402
from walk_copy import NotNow, Wrong  # noqa: E402

LIFE_S = 4 * 60 * 60  # after the last press it ends by itself: a morning's look, and no copy left on over night
DROPS = 3  # so many jobs are left out, each alone and then together, when the copy does not start with all
AGAIN_S, GIVE_UP_S = 30, 60 * 60  # a copy that says "not now" is asked again, for so long
LOOK_S = 10  # between two looks whether the copy still listens
SPAWN_S = 30  # a keeper that holds no lock after this never came up
HEARD_S = 3  # a press waits so long for a keeper that is there, to tell its address at once
LOGS = 5
FILES = 3  # names of files in one line
LIVE = ("starting", "waiting", "on", "ending")
INNER = ("n", "inputs", "home", "spawned", "keeper")  # in state.json, but of no use to who asks

# top: a checkout of the project. out: the folder for the state. copies: `walk_copy.folder()`, or a test's own. settings(job, tree): the
# app.json for a job before anything is merged, or for the checkout `tree`; with neither main's. own: this machine's word over it.
# jobs(): the open jobs on the app, the oldest first, each {"id", "commit"}.
# links: folders that git does not hold and every checkout needs, [(path in the checkout, the real folder)]. link(real, there) makes one.
# keeper(): starts `keep` as a program of its own. idle: files that never change the app, when app.json names none
Place = namedtuple("Place", "top out copies settings own jobs links link keeper idle")


class _Moved(Exception):
    """Another press, `off` or the time came while the copy started."""


# ---- git: one commit out of several jobs

def git(at, *args, ok=(0,), **env):
    """(exit code, what it printed). No `GIT_*` of the caller comes along: it would point to another repository."""
    env = {**{k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")}, **env}
    done = subprocess.run(["git", "-c", "core.quotepath=off", "-c", "core.longpaths=true", "-c", "core.fsmonitor=false", "-c", "merge.renormalize=true", *map(str, args)], cwd=at, env=env,
                          stdin=subprocess.DEVNULL, capture_output=True, creationflags=0x08000000 if walk_copy.WIN else 0)
    if done.returncode not in ok:
        raise Wrong(f"git {args[0]} in {at}: {done.stderr.decode('utf-8', 'replace').strip()[:300]}", "see git's message")
    return done.returncode, done.stdout.decode("utf-8", "replace").strip()


def _merge(repo, ours, theirs):
    """(the merged tree, the files that clash). It touches no checkout."""
    code, said = git(repo, "merge-tree", "--write-tree", "--name-only", "-z", ours, theirs, ok=(0, 1))
    tree, *rest = said.split("\0")
    if not re.fullmatch(r"[0-9a-f]{40,64}", tree):
        raise Wrong(f"git could not merge {theirs[:8]}", "git 2.38 or newer is needed")
    return tree, rest[:rest.index("")] if code else []


def _keep_ours(repo, tree, ours, files):
    """`tree` with these files as they are in `ours`: half-merged ones are of no use to anybody."""
    env = {"GIT_INDEX_FILE": str(Path(git(repo, "rev-parse", "--absolute-git-dir")[1]) / "preview-index")}
    git(repo, "read-tree", tree, **env)
    for file in files:
        have = git(repo, "ls-tree", ours, "--", f":(top,literal){file}")[1]
        git(repo, "update-index", *(["--add", "--cacheinfo", ",".join((have.split()[0], have.split()[2], file))] if have else ["--force-remove", "--", file]), **env)
    return git(repo, "write-tree", **env)[1]


def names(files):
    return ", ".join(files[:FILES]) + f" and {len(files) - FILES} more" * (len(files) > FILES)


def compose(repo, main, jobs, idle=()):
    """`main` with each job merged in, in this order: {"commit", "in", "left_out", "notes"}. A job that clashes is left out and named with its
    files and with what it met. A clash only in files that never change the app keeps what is there. The same jobs give the same commit."""
    out = {"commit": main, "in": [], "left_out": [], "notes": []}
    quiet = lambda x: any(x.startswith(i) if i.endswith("/") else re.fullmatch(".*".join(map(re.escape, i.split("*"))), x) for i in idle)
    for job in jobs:
        if git(repo, "merge-base", "--is-ancestor", job["commit"], main, ok=(0, 1))[0] == 0:
            out["left_out"].append({**job, "why": "it has no commit yet that main lacks", "files": []})
            continue
        try:
            tree, files = _merge(repo, out["commit"], job["commit"])
        except Wrong as e:  # such as a branch with no commit in common: it holds up none of the others
            if len(jobs) == 1:
                raise
            out["left_out"].append({**job, "why": e.why, "files": []})
            continue
        if loud := [x for x in files if not quiet(x)]:
            met = next((x["id"] for x in ({"id": "main", "commit": main}, *out["in"]) if set(loud) & set(_merge(repo, x["commit"], job["commit"])[1])), "the others together")
            out["left_out"].append({**job, "why": f"it does not fit with {met}: {names(loud)}", "files": loud, "met": met})
            continue
        if files:
            tree = _keep_ours(repo, tree, out["commit"], files)
            out["notes"].append(f"{job['id']}: without its {names(files)}, which clashes and never changes the app")
        when = git(repo, "show", "-s", "--format=%ct +0000", job["commit"])[1]
        who = {f"GIT_{x}_{y}": z for x in ("AUTHOR", "COMMITTER") for y, z in (("NAME", "preview"), ("EMAIL", "preview@localhost"), ("DATE", when))}
        out["commit"] = git(repo, "commit-tree", tree, "-p", out["commit"], "-p", job["commit"], "-m", f"preview: {job['id']}", **who)[1]
        out["in"].append(job)
    return out


def _inputs(place, job):
    jobs = [{"id": x["id"], "commit": x["commit"]} for x in place.jobs() if job in (None, x["id"])]
    if job and not jobs:
        raise Wrong(f"{job} is no open job any more", "open another one, or all with `on`")
    return {"main": git(place.top, "rev-parse", "refs/heads/main")[1], "jobs": jobs}


# ---- what the commands do

@contextlib.contextmanager
def _turn(path, seconds):
    """True: this program has the lock now. It waits for it."""
    end = time.monotonic() + seconds
    while True:
        with walk_copy.grabbed(path) as got:
            if got or time.monotonic() > end:
                yield got
                return
        time.sleep(0.1)


@contextlib.contextmanager
def _pressing(place):
    with _turn(place.out / "press.lock", 30) as got:
        if not got:
            raise NotNow("another command is at work on the preview")
        yield


def _read(place):
    return walk_copy.read(place.out / "state.json") or {"state": "off"}


def _alive(place, state):
    """Is there a keeper behind this state? A look takes its lock for a moment, so a keeper asks for it more than once."""
    if state["state"] not in LIVE:
        return False
    return time.time() - state.get("spawned", 0) < SPAWN_S or _held(place)


def _held(place):
    with walk_copy.grabbed(place.out / "keeper.lock") as free:
        return not free


def _no_more(place):
    """The word that ends a keeper, also one that comes up late, after everybody took it for dead."""
    walk_copy.write(place.out / "want.json", {"off": True, "n": os.urandom(8).hex()})


def _inside(place, home):
    """The copies whose checkout is in there. Their `down` may need it, so it stays as long as they do."""
    return [x for x in walk_copy.running(at=place.copies) if home in x.top.parents]


def _sweep(place, state):
    """Clears up after a keeper that was killed, or that a restart of the machine took. Only for who has press.lock."""
    _no_more(place)
    home = Path(state["home"]) if state.get("home") else None
    left = walk_copy.tidy(place.copies)
    if home:
        if walk_copy.until(lambda: not _inside(place, home), 60):  # the process beside the killed one may be at it
            walk_copy.remove(home, tries=2)
    why = "it stopped before its end: the machine was restarted, or its program was ended"
    state = {"state": "off", "why": why + (f"; {left}" if left else ""), **({"left": left} if left else {})}
    walk_copy.write(place.out / "state.json", state)
    return state


def press(place, job=None):
    """Opens it, and answers at once. A second press gives the same copy, or takes in what is newer."""
    walk_copy.settings(place.settings(job), place.own)  # it says at once when the project tells of no second copy
    n = os.urandom(8).hex()
    with _pressing(place):
        state = _read(place)
        there = _alive(place, state)
        if not there and state["state"] in LIVE:
            _sweep(place, state)
        walk_copy.write(place.out / "want.json", {"job": job, "n": n, "until": time.time() + LIFE_S})
        if not there:
            walk_copy.write(place.out / "state.json", {"state": "starting", "job": job, "spawned": time.time()})
            place.keeper()
    if there:
        heard = lambda s: s.get("n") == n or s.get("job") == job and s["state"] in ("starting", "waiting")
        if not walk_copy.until(lambda: heard(_read(place)), HEARD_S):  # it is busy: what the state says is not about this press
            return {"state": "starting", "job": job}
    return _open(_read(place))


def off(place):
    """Ends it: what stayed all the same, or ""."""
    with _pressing(place):
        state = _read(place)
        if not _alive(place, state):
            if state["state"] in LIVE:
                return _sweep(place, state).get("left", "")
            left = walk_copy.tidy(place.copies) if state.get("left") else ""  # what did not go the last time
            walk_copy.write(place.out / "state.json", {"state": "off", **({"left": left} if left else {})})
            return left
        _no_more(place)
    again = lambda: not (walk_copy.read(place.out / "want.json") or {"off": True}).get("off")
    gone = walk_copy.until(lambda: again() or not _alive(place, _read(place)) and not _held(place), 2 * walk_copy.DOWN_S + 120)
    if again():
        return "somebody opened it again meanwhile"
    if not gone:
        return f"the preview is still ending; see {place.out / 'logs'}"
    state = _read(place)
    if state["state"] in LIVE:  # it was killed while it ended
        with _pressing(place):
            state = _sweep(place, state)
    return state.get("left", "")


def status(place):
    state = _read(place)
    if state["state"] in LIVE and not _alive(place, state):
        with _pressing(place):
            state = _read(place)
            if state["state"] in LIVE and not _alive(place, state):
                state = _sweep(place, state)
    if state["state"] == "on":
        state = {**state, "newer": _newer(place, state)}
    return _open(state)


def _newer(place, state):
    """What moved since: the next press takes it in."""
    try:
        now = _inputs(place, state["job"])
    except Wrong:  # its job is merged or closed
        return [state["job"]]
    was, now_ = ({x["id"]: x["commit"] for x in i["jobs"]} for i in (state["inputs"], now))
    return ["main"] * (now["main"] != state["inputs"]["main"]) + sorted(x for x in {*was, *now_} if was.get(x) != now_.get(x))


def _open(state):
    return {k: v for k, v in state.items() if k not in INNER}


def text(s):
    """The state in a few lines."""
    clock = lambda at: time.strftime("%H:%M", time.localtime(at))
    what = s.get("job") or "all open work"
    first = {"on": f"on: {what} at {s.get('url')}, commit {str(s.get('commit'))[:8]}", "starting": f"starting: {what}", "waiting": f"waiting, it cannot start now: {what}",
             "ending": "ending", "failed": f"did not start: {what}", "off": "off"}[s["state"]]
    lines = [f"preview: {first}"]
    if s.get("in"):
        lines.append(f"  in: {', '.join(x['id'] for x in s['in'])}")
    elif s["state"] == "on":
        lines.append("  in: only what is merged")
    lines += [f"  left out: {x['id']}: {x['why']}" for x in s.get("left_out", [])]
    lines += [f"  note: {x}" for x in s.get("notes", [])]
    if s.get("why"):
        lines.append(f"  why: {s['why']}")
    if s.get("left") and s["left"] not in s.get("why", ""):
        lines.append(f"  it did not go: {s['left']}; `off` tries again")
    if s.get("still"):
        lines.append(f"  until it is there, the one from before stays at {s['still']}")
    if s.get("newer"):
        lines.append(f"  moved since: {', '.join(s['newer'])}; open it again to take that in")
    if s["state"] == "failed" and s.get("log"):
        lines.append(f"  see {s['log']}")
    if s["state"] == "on":
        lines.append(f"  ends by itself at {clock(s['until'])}, or with `off`")
    return "\n".join(lines)


# ---- the keeper

def keep(place):
    """The program behind an open preview. A second one goes away again: the first reads what the press asked for."""
    _calm()
    with _turn(place.out / "keeper.lock", 15) as mine:
        if not mine:
            return 0
        home = place.copies / f"preview-{os.urandom(4).hex()}"
        home.mkdir(parents=True)
        with walk_copy.grabbed(home / "lock"):
            keeper = _Keeper(place, home)
            try:
                keeper.run()
            finally:
                keeper.end()
        if not _inside(place, home):  # else the next `tidy` ends the copy, and then this goes too
            walk_copy.remove(home)
    return 0


def _calm():
    """Its builds go behind the owner's app and all else on the machine; what it starts inherits that."""
    with contextlib.suppress(OSError):
        if walk_copy.WIN:
            kernel = ctypes.WinDLL("kernel32")
            kernel.SetPriorityClass(ctypes.c_void_p(-1), 0x4000)  # BELOW_NORMAL_PRIORITY_CLASS
        else:
            os.nice(5)


class _Keeper:
    def __init__(self, place, home):
        self.place, self.home = place, home
        self.copy = self.tree = self.now = None  # what is open: the copy, its checkout, its state
        self.seen = None  # the press it has answered
        self.broken = {}  # {job: what the copy did not start with}, until that job or main moves
        self.good = {}  # {job: commit} of the last copy that started
        self.trees = self.misses = 0
        self.left = []

    def run(self):
        while True:
            want = walk_copy.read(self.place.out / "want.json") or {"off": True, "n": None}
            last = None
            if want.get("off"):
                last = {"state": "off"}
            elif time.time() > want["until"]:
                last = {"state": "off", "why": f"it ended by itself, {LIFE_S / 3600:g} h after it was last opened"}
            elif want["n"] != self.seen:
                last = self._answer(want)
            elif gone := self._gone():
                last = {**self.now, "state": "failed", "url": None, "why": gone}
            if last and self._leave(want, last):
                return
            time.sleep(1)

    def _say(self, state):
        walk_copy.write(self.place.out / "state.json", {**state, "home": str(self.home), "keeper": os.getpid()})

    def _leave(self, want, last):
        """Ends all, and says so, unless another press came meanwhile. From that word on the next press starts a keeper of its own."""
        self._say({**(self.now or {}), "state": "ending", "url": None, "n": want["n"]})
        self.end()
        with _pressing(self.place):
            now = walk_copy.read(self.place.out / "want.json") or want
            if now["n"] != want["n"]:
                return False
            left = "; ".join(self.left)
            walk_copy.write(self.place.out / "state.json", {**{k: v for k, v in last.items() if k not in INNER}, **({"left": left} if left else {})})
            return True

    def _answer(self, want):
        """Makes what the press asked for. None: it is there, or the next press is to be read; else the last word."""
        job, before = want["job"], self.now
        state = {"job": job, "n": want["n"], "until": want["until"], "since": time.time()}
        still = {"still": before["url"]} if before else {}
        try:
            inputs = _inputs(self.place, job)
            if before and (before["job"], before["inputs"]) == (job, inputs):
                self.now = {**before, "n": want["n"], "until": want["until"]}
                self.now.pop("why", None)
            else:
                state["inputs"] = inputs
                self._say({**state, "state": "starting", **still})
                self._replace(*self._bring(want, state, still))
        except _Moved:
            return None
        except Exception as e:  # noqa: BLE001 - nobody watches the keeper: its record has to say it
            why = e.why if isinstance(e, Wrong) else str(e) if isinstance(e, (NotNow, walk_copy.Late)) else f"{type(e).__name__}: {e}"
            if not before:
                return {**state, "state": "failed", "why": why}
            self.now = {**before, "n": want["n"], "until": want["until"], "why": f"what was asked for ({job or 'all open work'}) did not start, so the one from before stays: {why}"}
        self.seen = want["n"]
        self._say(self.now)
        return None

    def _bring(self, want, state, still):
        """(copy, checkout, state). When it does not start with all jobs, it is tried without the newest change, without the one before it and so
        on, then without all of these: so a job is only blamed when the copy starts without it."""
        dropped, tries = {}, None  # tries: which jobs to leave out next, one row for each attempt
        while True:
            known = {} if state["job"] else {**self.broken, **dropped}  # the one he asks for by name is tried, whatever it did before
            out = {k: v for k, v in known.items() if v["main"] == state["inputs"]["main"] and {"id": k, "commit": v["commit"]} in state["inputs"]["jobs"]}
            tree, made = self._checkout(state, out)
            log = self._log()
            state.update(made, log=str(log), home=str(self.home))
            self._say({**state, "state": "starting", **still})
            try:
                copy = self._up(want, tree, log, state, still)
            except Wrong as e:
                self._drop(tree)
                if tries is None:
                    tries, first = [] if state["job"] else self._suspects(made["in"]), e
                if not tries:
                    raise Wrong(first.why + f"; nor did it without {', '.join(dropped)}" * bool(dropped), first.fix) from None
                row = tries.pop(0)
                words = "it" if len(row) == 1 else f"{', '.join(x['id'] for x in row)}, nor with only one of them left out"
                dropped = {x["id"]: {"commit": x["commit"], "main": state["inputs"]["main"], "why": f"the app did not start with {words}: {first.why}"} for x in row}
                continue
            except BaseException:
                self._drop(tree)
                raise
            self.broken.update(dropped)
            self.good = {x["id"]: x["commit"] for x in made["in"]}
            return copy, tree, {**state, "state": "on", "url": copy.url}

    def _suspects(self, jobs):
        """What changed since the last copy that started, the newest first: each alone, then together."""
        new = [x for x in jobs if self.good.get(x["id"]) != x["commit"]]
        when = {x["id"]: int(git(self.place.top, "show", "-s", "--format=%ct", x["commit"])[1]) for x in new}
        new = sorted(reversed(new), key=lambda x: -when[x["id"]])[:DROPS]
        return [[x] for x in new] + [new] * (len(new) > 1)

    def _checkout(self, state, broken):
        """A clone with the jobs in it, at one commit. It shares the project's objects, and has no way back to it."""
        self.trees += 1
        tree, job = self.home / f"tree-{self.trees}", state["job"]
        shared = git(self.place.top, "rev-parse", "--path-format=absolute", "--git-common-dir")[1]
        git(self.place.top, "clone", "-q", "--shared", "--no-checkout", shared, tree)
        git(tree, "remote", "remove", "origin")
        idle = walk_copy.said(self.place.settings(None), self.place.own).get("idle", self.place.idle)
        made = compose(tree, state["inputs"]["main"], [x for x in state["inputs"]["jobs"] if x["id"] not in broken], idle)
        made["left_out"] += [{"id": k, "commit": v["commit"], "why": v["why"], "files": []} for k, v in broken.items()]
        if job and made["left_out"] and made["left_out"][0]["files"]:  # he asked for this one: he gets it all the same
            alone = made["left_out"][0]
            made = {"commit": alone["commit"], "in": [{"id": job, "commit": alone["commit"]}], "left_out": [], "notes": [f"it does not fit on main yet ({names(alone['files'])}), so this is the job as its own branch stands"]}
        git(tree, "checkout", "-q", "-f", "--detach", made["commit"])
        for name, real in self.place.links:
            if real.is_dir() and not os.path.lexists(tree / name):
                (tree / name).parent.mkdir(parents=True, exist_ok=True)
                self.place.link(real, tree / name)
        return tree, made

    def _log(self):
        logs = self.place.out / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        for old in sorted(logs.glob("copy-*.log"))[:-LOGS + 1]:
            with contextlib.suppress(OSError):  # an open one stays on Windows
                old.unlink()
        return logs / f"copy-{time.strftime('%Y%m%d-%H%M%S')}-{self.trees}.log"

    def _up(self, want, tree, log, state, still):
        conf = walk_copy.settings(self.place.settings(None, tree), self.place.own)
        never = [conf["own_port"]]  # the job may name another address for the owner's app; it runs where main says
        conf["own_port"] = walk_copy._port(str(walk_copy.said(self.place.settings(None), self.place.own).get("url") or "")) or conf["own_port"]
        end = time.time() + GIVE_UP_S
        while True:
            done = threading.Event()
            cut = threading.Thread(target=self._cut, args=(want, tree, done), daemon=True)
            cut.start()
            try:
                return walk_copy.up(tree, conf, log, never=never, at=self.place.copies, tell=lambda x: x in state["notes"] or state["notes"].append(x))
            except Exception as e:
                if getattr(e, "left", ""):
                    self._stayed(e.left, tree)
                if self._moved(want):
                    raise _Moved from None
                if not isinstance(e, NotNow) or time.time() > end:
                    raise
                why = str(e)
            finally:
                done.set(), cut.join()
            self._say({**state, "state": "waiting", "why": why, **still})
            if walk_copy.until(lambda: self._moved(want), AGAIN_S):
                raise _Moved

    def _moved(self, want):
        now = walk_copy.read(self.place.out / "want.json") or want
        return now.get("off") or now["job"] != want["job"] or time.time() > now["until"]

    def _cut(self, want, tree, done):
        """`up` may build for minutes. When nobody wants it any more its command is ended, and then `up` itself clears up and says that it failed."""
        sign = signal.SIGTERM
        while not done.wait(0.5):
            if self._moved(want):
                for one in walk_copy.running(tree, self.place.copies):
                    for pid, when in one.holds["pids"][:1]:
                        if walk_copy.WIN:
                            walk_copy.stop(pid, when)
                        elif when and walk_copy.born(pid) == when:  # not `stop`: it would take the end from under the one who waits for it
                            with contextlib.suppress(OSError):
                                os.killpg(pid, sign)
                            sign = signal.SIGKILL

    def _replace(self, copy, tree, state):
        """The new one answers: only now the one from before goes."""
        self.end()
        self.copy, self.tree, self.now, self.misses, self.looked = copy, tree, state, 0, time.monotonic()

    def _gone(self):
        """Why the copy counts as ended by itself, or None."""
        if not self.copy or time.monotonic() - self.looked < LOOK_S:
            return None
        self.looked = time.monotonic()
        self.misses = 0 if walk_copy.taken(self.copy.port) else self.misses + 1
        return f"the app stopped by itself{walk_copy.last_words(self.copy.log)}" if self.misses > 1 else None

    def _stayed(self, left, tree):
        """What did not go is tried again by the process beside it, which needs the checkout for that."""
        if not walk_copy.until(lambda: not walk_copy.running(tree, self.place.copies), sum(walk_copy.AGAIN) + 10):
            self.left.append(left)

    def _drop(self, tree):
        if not walk_copy.running(tree, self.place.copies):
            walk_copy.remove(tree)

    def end(self):
        copy, tree, self.copy, self.tree, self.now = self.copy, self.tree, None, None, None
        if copy:
            if left := copy.end():
                self._stayed(left, tree)
            self._drop(tree)
