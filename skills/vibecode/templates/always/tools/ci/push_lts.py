#!/usr/bin/env python3
"""`lts` follows `main`: every move of main is pushed, fast-forward only and in the background, to each mirror the
machine names, so a machine or a person that reads `lts` (a laptop with no access to the gated branch, a second
remote) gets main with no one asking. The gated branch stays the ship's. Stdlib only; any OS git runs on.

python3 -I tools/ci/push_lts.py kick        what the vault hook's `run` calls on main: marks the move, starts a detached
                                           `run-marked`, returns at once. Opt-in per machine: `"lts": {"to": ["origin"]}`
                                           in `<main tree>/.work/ci/machine.json`; without it, nothing
python3 -I tools/ci/push_lts.py run         marks and pushes now, in the foreground (by hand: a catch-up)
python3 -I tools/ci/push_lts.py run --dry   the opt-in, main's tip and the exact git commands a run gives; runs none
python3 -I tools/ci/push_lts.py status      one line per mirror: the last push's word and sha; exit 1 when one failed
python3 -I tools/ci/push_lts.py lag         `WATCH[lts-lag] ...` per mirror behind main for over LAG_MIN minutes, else
                                           nothing: a line for a watchdog
`run` and `run --dry` with no `lts` setting refuse with the entry to add; `kick` and `lag` stay silent there.

A push, of main's tip as it is then (`run-marked` waits DEBOUNCE_S first, so a merge and its docs commit go as one):
`git push --no-follow-tags <to> <sha>:refs/heads/<branch>` for each `to` (a git remote's name or a URL; `branch`:
`lts` unless set). Never `--force`, never a fetch, merge or rebase: a refused push (`lts` moved on its own) is
`refused(..)` in the log for a person to settle, a mirror that does not answer is `down(..)`; the next move catches
up. Files: `<main tree>/.work/lts/` state.json, push.log, run.lock, pending."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json, os, time  # noqa: E401,E402
from pathlib import Path  # noqa: E402

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import gate_core as core  # noqa: E402
import lock  # noqa: E402
import autodeploy  # noqa: E402  (its detached spawn, its lock and its log trim: one way to run in the background)

DEBOUNCE_S = 20
LAG_MIN = 15
WORDS = ("kick", "run", "run-marked", "status", "lag")
FIX = 'add `"lts": {"to": ["origin"]}` to .work/ci/machine.json (each `to`: a git remote or URL that mirrors main)'
REFUSED = ("rejected", "non-fast-forward", "fetch first", "stale info", "protected branch")
DOWN = ("could not resolve", "timed out", "connection refused", "no route to host", "connection closed",
        "could not read from remote", "unable to access", "network is unreachable")


def files(config: dict) -> dict:
    d = Path(config["main"]) / ".work" / "lts"
    return {"dir": d, "state": d / "state.json", "log": d / "push.log", "lock": d / "run.lock", "pending": d / "pending"}


def setting(config: dict) -> dict | None:
    """The machine's `lts` (`to`: a list of mirrors, `branch`), or None when off; refuses a malformed one."""
    given = config.get("lts")
    if not given:
        return None
    to = given.get("to") if isinstance(given, dict) else None
    if not isinstance(to, list) or not to or not all(isinstance(t, str) and t and not t.startswith("-") for t in to):
        raise SystemExit(f"lts: `to` {to!r} is no list of mirrors: {FIX}")
    branch = given.get("branch") or "lts"
    if not isinstance(branch, str) or branch.startswith("-") or " " in branch:
        raise SystemExit(f"lts: `branch` {branch!r}: a branch name, `lts` unless set")
    return {"to": to, "branch": branch}


def read_state(config: dict) -> dict:
    try:
        return json.loads(files(config)["state"].read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def tip(tree) -> str:
    return core.git("rev-parse", "refs/heads/main", cwd=tree)


def push_cmd(sha: str, to: str, branch: str) -> list[str]:
    return ["git", "push", "--no-follow-tags", to, f"{sha}:refs/heads/{branch}"]


def word(done) -> str:
    """`ok`, `refused(..)` (the mirror's `lts` moved on its own: a person settles it), `down(..)`, or `error(..)`."""
    if done.returncode == 0:
        return "ok"
    text = (done.stderr or done.stdout or "").strip()
    last = (text.splitlines() or [f"exit {done.returncode}"])[-1][:120]
    low = text.lower()
    if done.returncode == -9:
        return f"down(no end in {core.GIT_NET_S // 60} min)"
    kind = "refused" if any(w in low for w in REFUSED) else "down" if any(w in low for w in DOWN) else "error"
    return f"{kind}({last})"


def once(config: dict, tree, runner=core.run) -> dict:
    """Pushes main's tip to each mirror; records each mirror's word, its sha and main's move time in state.json and one
    log line."""
    lts, state = setting(config), read_state(config)
    sha, at = tip(tree), time.strftime("%Y-%m-%d %H:%M:%S")
    mirrors = state.get("mirrors", {})
    for to in lts["to"]:
        renew(files(config)["lock"])
        done = runner(push_cmd(sha, to, lts["branch"]), cwd=str(tree), env=core.git_env(), timeout=core.GIT_NET_S)
        said = word(done)
        mirrors[to] = {"word": said, "sha": sha if said == "ok" else mirrors.get(to, {}).get("sha"), "at": at}
    state = {"main": sha, "moved": state.get("moved") if state.get("main") == sha else time.time(), "mirrors": mirrors}
    files(config)["state"].write_text(json.dumps(state, indent=1), encoding="utf-8")
    trim_log(files(config)["log"], f"{at} {sha[:8]} " + " ".join(f"{t}={mirrors[t]['word']}" for t in lts["to"]))
    return state


def renew(lock: Path) -> None:
    """The held lock's time is now, before each mirror: each push may take `core.GIT_NET_S`, and `autodeploy.take`
    calls a lock older than `autodeploy.STALE_S` a dead run's."""
    try:
        os.utime(lock)
    except OSError:  # no lock: a run by hand that holds none
        pass


def trim_log(path: Path, line: str) -> None:
    if path.is_file() and path.stat().st_size > autodeploy.LOG_KB * 1024:
        keep = path.read_bytes()[-autodeploy.LOG_KB * 512:]
        path.write_bytes(keep[keep.find(b"\n") + 1:])
    with path.open("a", encoding="utf-8") as f:
        f.write(line.rstrip("\n") + "\n")


def run(config: dict, tree, runner=core.run, sleep=time.sleep, wait: float = 0, hold: bool = False) -> int:
    """Pushes while `pending` is marked, one run at a time (`wait` s first: the debounce); a run that finds the lock
    leaves the mark to its holder. Exit 1 when a mirror's last word is not `ok`."""
    f = files(config)
    f["dir"].mkdir(parents=True, exist_ok=True)
    if wait:
        sleep(wait)
    while f["pending"].exists():
        if not autodeploy.take(f["lock"], hold):
            return 0
        try:
            while f["pending"].exists():
                f["pending"].unlink(missing_ok=True)
                once(config, tree, runner)
        finally:
            lock.drop(f["lock"])
    return 1 if any(m["word"] != "ok" for m in read_state(config).get("mirrors", {}).values()) else 0


def mark(config: dict) -> None:
    f = files(config)
    f["dir"].mkdir(parents=True, exist_ok=True)
    f["pending"].write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")


def kick(config: dict | None = None, spawn=autodeploy.spawn) -> str:
    config = config or core.load(None)
    if not setting(config):
        return "lts: off on this machine"
    mark(config)
    spawn([sys.executable, "-I", str(Path(__file__).resolve()), "run-marked"])
    return "lts: kicked"


def dry(config: dict, tree) -> list[str]:
    lts, sha = setting(config), tip(tree)
    return ([f"lts --dry: on, main {sha[:8]}, branch {lts['branch']}, {len(lts['to'])} mirror(s); would run:"]
            + ["  " + " ".join(push_cmd(sha, to, lts["branch"])) for to in lts["to"]])


def status(config: dict) -> tuple[list[str], bool]:
    """One line per mirror, and whether one's last word is not `ok`."""
    mirrors = read_state(config).get("mirrors", {})
    lines = [f"lts {to} {m['word']} {(m.get('sha') or '-')[:8]} {m['at'][11:16]}" for to, m in mirrors.items()]
    return lines or ["lts: no push yet"], any(m["word"] != "ok" for m in mirrors.values())


def lag(config: dict, tree, now: float | None = None) -> list[str]:
    """A mirror whose last good push is not main's tip, when main's tip has stood LAG_MIN minutes or more."""
    lts = setting(config)
    if not lts:
        return []
    state, sha = read_state(config), tip(tree)
    moved = state.get("moved") if state.get("main") == sha else None
    if moved is None:
        moved = float(core.git("log", "-1", "--format=%ct", sha, cwd=tree) or 0)
    late = ((now or time.time()) - moved) / 60
    if late < LAG_MIN:
        return []
    out = []
    for to in lts["to"]:
        m = state.get("mirrors", {}).get(to, {})
        if m.get("sha") != sha:
            out.append(f"WATCH[lts-lag] {to} {lts['branch']} is not main's {sha[:8]} for {late:.0f} min (last: "
                       f"{m.get('word', 'no push')}): python3 -I tools/ci/push_lts.py run")
    return out


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in WORDS or argv[1:] not in ([], ["--dry"]) or (argv[1:] and argv[0] != "run"):
        print(__doc__.split("\n\n")[1], file=sys.stderr)    # live state: an unknown argument is refused, never guessed
        return 2
    config, tree = core.load(None), HERE.parents[1]
    if argv[0] == "kick":
        print(kick(config))
        return 0
    if argv[0] == "status":
        lines, failed = status(config)
        print("\n".join(lines))
        return int(failed)
    if argv[0] == "lag":
        for line in lag(config, tree):
            print(line)
        return 0
    if not setting(config):
        print(f"lts: off on this machine: {FIX}", file=sys.stderr)
        return 2 if argv[0] == "run" else 0
    if argv[1:] == ["--dry"]:
        print("\n".join(dry(config, tree)))
        return 0
    if argv[0] == "run":
        mark(config)
    return run(config, tree, wait=DEBOUNCE_S if argv[0] == "run-marked" else 0, hold=argv[0] == "run")


if __name__ == "__main__":
    sys.exit(main())
