"""A gate's run folder and its end (`gate.py`): the mark `take` makes, `wait`, and `ship`."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import os
import subprocess
import time
import uuid
import urllib.request
from pathlib import Path

import gate_core as core
import gate_queue  # noqa: E402
import gate_slots
import gate_reds
from lock import drop_if, since


def take(logs: Path, more: str = "") -> bool:
    """`run`'s mark of its folder: `gate.pid` with this pid (and `OPENCODE_SESSION_ID`: whose gate; `more`: its `sha`
    and `branch` lines, which `stop_older` reads) and the run's own name (`core.ended`), made exclusively, so of two
    runs of one commit one gets it. False while the mark's gate lives (`live`): nothing made, wiped or written. A dead
    gate's mark is replaced once, and only while it is the mark judged dead (`drop_if`): a run that took it in between
    wins."""
    pid = logs / "gate.pid"
    sid = os.environ.get("OPENCODE_SESSION_ID", "")
    logs.mkdir(parents=True, exist_ok=True)
    for attempt in range(2):
        try:
            fd = os.open(pid, os.O_WRONLY | os.O_CREAT | os.O_EXCL)
        except FileExistsError:
            try:
                text = pid.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return False
            if attempt or core.live(pid, text):
                return False
            drop_if(pid, text.strip())
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(f"pid {os.getpid()}\n" + (f"session {sid}\n" if sid else "") + more + f"run {uuid.uuid4().hex}\n")
        (logs / CANCELLED).unlink(missing_ok=True)  # an older run's `kit gate cancel` (`gate_cancel`)
        return True
    return False


def clear(logs: Path) -> None:
    """An earlier run's files go before this run writes; its own mark (`take`) stays."""
    for old in logs.iterdir():
        if old.name == "gate.pid":
            continue
        if old.is_dir():
            gate_slots.wipe(old)
        else:
            old.unlink(missing_ok=True)


LOOK_S = 5  # `wait`: a look at the run folder this often
READ_S = 20  # `wait`: a json that does not parse is read again for this long (being written)
START_S = 60  # `wait`: a gate started beside it marks its folder only after Python's start, the config and
# `git rev-parse`; until then no mark newer than `wait`'s start answers NONE or DEAD


CANCELLED = "cancelled"  # `<run>/cancelled`: `kit gate cancel` killed its gate (`gate_cancel`)


def cancelled(folder: Path, path: Path, sha: str) -> str | None:
    """`kit gate cancel`'s line for a run whose gate it killed (`<run>/cancelled` as new as its json `path`, or no
    json), else None."""
    mark, done = folder / CANCELLED, mtime(path)
    try:
        text, marked = mark.read_text(encoding="utf-8"), mark.stat().st_mtime
    except OSError:
        return None
    if done is not None and done > marked and core.ended(folder, path):
        return None
    by = next((x[3:] for x in text.splitlines() if x.startswith("by ")), "?")
    at = next((x[3:] for x in text.splitlines() if x.startswith("at ")), "")
    when = time.strftime("%H:%M:%S", time.localtime(float(at))) if at.isdigit() else "?"
    return f"GATE {sha[:8]} CANCELLED: by {by} at {when} (logs: {folder})"


def latest(out: Path, name: str, sha: str) -> tuple[dict | None, str]:
    """The result of the newest run in the run folder `name`; or None and why there is none: it runs, was cancelled or
    killed, or its json cannot be read. An older run's result is never given in its place. (None, ""): never run."""
    folder, path = out / name, out / f"{name}.json"
    if core.ended(folder, path):
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(result, dict) and result.get("verdict"):
                return result, ""
            why = "no result in it"
        except (OSError, ValueError) as exc:
            why = (str(exc).splitlines() or [repr(exc)])[0]
        return None, f"UNREADABLE: {path}: {why}"
    if running(folder, path):
        return None, f"RUNNING: a gate of it runs now; its result: `kit gate wait {sha[:8]}`"
    if gone := cancelled(folder, path, sha):
        return None, gone.split(" ", 2)[2]
    if (folder / "gate.pid").exists():
        return None, f"DEAD: its last gate ended with no result (logs: {folder})"
    return None, ""


def status(config: dict, sha: str) -> tuple[str, int]:
    """`kit gate status`: a cancelled run's line (`cancelled`), the lines of the newest whole run (`latest`), the gate
    slots and the line. Exit 0 with that run's result and no cancelled run; else 1."""
    out, view = core.out_dir(config), gate_queue.gate_view(config)
    gone = [g for n in (sha[:8], sha[:8] + ".only") if (g := cancelled(out / n, out / f"{n}.json", sha))]
    result, why = latest(out, sha[:8], sha)
    if result:
        return "\n".join([*gone, gate_reds.show(result, quiet=False), view]), 1 if gone else 0
    if gone:
        return "\n".join([*gone, view]), 1
    return f"GATE {sha[:8]} {why or f'NONE: no run yet ({out / sha[:8]}.json)'}\n{view}", 1


def mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def running(folder: Path, path: Path) -> bool:
    """A gate of the run `folder` lives (its `gate.pid`, `live`) and its result is not in the json `path` (`ended`)."""
    pid = folder / "gate.pid"
    try:
        text = pid.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return core.live(pid, text) and not core.ended(folder, path)


def later(out: Path, sha: str) -> str:
    """`wait` without `--only`: of `<sha8>` and `<sha8>.only`, the run whose mark or json is newer; `<sha8>` when
    neither is there."""
    def newest(name: str) -> float:
        return max([t for t in (mtime(out / name / "gate.pid"), mtime(out / f"{name}.json")) if t is not None] or [-1])
    return max((sha[:8], sha[:8] + ".only"), key=newest)  # a tie (neither there): the first


def wait(out: Path, sha: str, only: bool, sleep=time.sleep, clock=time.time) -> tuple[str, int]:
    """Silent while the run's gate lives (`running`), then its lines (`show`, quiet: at most `QUIET_LINES`) and
    `exit_of` its json: one call instead of a sleep loop and a read of the json. Without `only` the run is the later
    of `<sha8>` and `<sha8>.only` (`later`). A json older than `wait`'s own start gets the first line `no live gate:
    the result of <HH:MM:SS>, <n> min ago`. Its gate dead with no newer json: one `DEAD` line naming its folder (`CANCELLED`: `kit gate cancel` killed it); no
    gate and no json: `NONE`; both exit 1, once `wait` has looked for `START_S` with no mark newer than its start.
    A json that does not parse is looked at again, for `READ_S`."""
    name = sha[:8] + ".only" if only else later(out, sha)
    folder, path, since, unread = out / name, out / f"{name}.json", clock(), None
    while True:
        if running(folder, path):
            sleep(LOOK_S)
            continue
        marked, done = mtime(folder / "gate.pid"), mtime(path)
        if done is None or not core.ended(folder, path):  # no result of the newest mark
            if gone := cancelled(folder, path, sha):  # `kit gate cancel` killed it (`gate_cancel`)
                return gone, 1
            if clock() - since < START_S and (marked is None or marked < since):  # a gate starting: not marked yet
                sleep(LOOK_S)
                continue
            if marked is not None:
                return f"GATE {sha[:8]} DEAD: its gate ended with no result after it (logs: {folder})", 1
            return f"GATE {sha[:8]} NONE: no gate and no run ({path})", 1
        try:
            result = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:  # being written: looked at again
            unread = unread if unread is not None else clock()
            if clock() - unread >= READ_S:
                return f"GATE {sha[:8]} UNREADABLE: {path}: {str(exc).splitlines()[0] if str(exc) else exc!r}", 1
            sleep(LOOK_S)
            continue
        note = "" if done >= since else (f"no live gate: the result of {time.strftime('%H:%M:%S', time.localtime(done))}"
                                       f", {int((since - done) // 60)} min ago")
        return gate_reds.show(result, quiet=True, note=note), exit_of(result)


def exit_of(result: dict) -> int:
    return 0 if result["verdict"] in core.SHIPPABLE else gate_queue.EXIT_HELD if result["verdict"] == "STOPPED" else 1


# ---------------------------------------------------------------- ship

class ShipError(Exception):
    def __init__(self, step: str, reason: str):
        super().__init__(step)
        self.step, self.reason = step, " ".join(reason.split())[:200]


def ship(sha: str, a, config: dict) -> str:
    """`main` published at this very sha, which has passed its gate; HEAD may have moved on. In order: fetch, the
    refusals (`latest`, `not_ready`, `elsewhere`), the push of the sha (never forced, no other ref), the deploy (not for a
    docs-only diff) and its health check, the remote's fast-forward. One line, its third word the outcome
    (`exit_of_ship`)."""
    short, cfg, steps = sha[:8], config.get("ship") or {}, []
    tree = Path(cfg.get("tree") or core.main_checkout(config["main"]) or config["main"])
    os.environ["VIBECODE_MAIN"] = "1"  # main_hook.mjs's permit for the push of `main`
    out, branch, result = core.out_dir(config), core.trunk(tree), None
    path, there = out / f"{short}.json", f"refs/remotes/origin/{branch}"

    def step(name: str, args, check=True, shell=False, env=None) -> str:
        steps.append(name)
        if a.dry_run:
            print(f"  would run ({name}): {args if isinstance(args, str) else ' '.join(map(str, args))}")
            return ""
        wait = core.GIT_STEP_S.get(name)
        if wait:  # a hook, a credential prompt or a dead network held the ship for good: bounded, no stdin, no prompt
            env = {**(env or os.environ), "GIT_TERMINAL_PROMPT": "0"}
        done = core.run(args, cwd=str(tree), shell=shell, env=env, timeout=wait or 30 * 60,
                        stdin=subprocess.DEVNULL if wait else None)
        if wait and done.returncode == -9 and done.stderr == "timed out":
            raise ShipError(name, f"timed out after {wait}s (a hook, a prompt or the network)")
        if check and done.returncode != 0:
            said = (done.stderr or done.stdout or f"exit {done.returncode}").strip().splitlines()
            why = [ln for ln in said if ln.startswith(("remote: ", " ! "))]  # a refused push: git's last line is a hint
            raise ShipError(name, " ".join(why) or said[-1])
        return done.stdout

    def record(**more) -> bool:
        """Into the very result this ship goes by. False, nothing written: a newer gate of the sha has begun or ended."""
        if result and not a.dry_run:
            if latest(out, short, sha)[0] != result:
                return False
            result.update(more)
            result["line"] = gate_reds.status_line(result)
            core.write(path, result)
        return True

    if "origin" not in core.run(["git", "remote"], cwd=str(tree)).stdout.split():  # ship pushes there: nothing done yet
        return (f"SHIP {short} NO REMOTE: {tree} has no git remote `origin`, so there is nowhere to push; add it "
                f"(`git remote add origin <url>`), then ship again")
    try:
        ask = {"cwd": str(tree), "env": core.git_env(), "timeout": core.GIT_NET_S}
        # by its name: git's own fetch settings may leave this branch out, and an old copy of it would answer
        look = ["git", "fetch", "-q", "--no-tags", "origin", f"+refs/heads/{branch}:{there}"]
        fetched = core.run(look, **ask)
        if fetched.returncode != 0:
            if core.run(["git", "ls-remote", "--exit-code", "origin", f"refs/heads/{branch}"], **ask).returncode == 2:
                return no_main(short, branch)
            raise ShipError("fetch", "git fetch failed: " + ((fetched.stderr or "").strip().splitlines() or ["?"])[0])
        result, why = latest(out, short, sha)
        pushed, owed = under(sha, there, tree), bool((result or {}).get("deploy_owed"))
        if pushed and not owed:
            line = f"SHIP {short} OK in origin/{branch} already: nothing pushed"
            if result and not result.get("shipped"):  # pushed by hand, or a ship that died before it wrote this
                record(shipped={"summary": f"{short} already", "line": line, "steps": []})
            return line
        if why:
            return (f"SHIP {short} NOT-NOW: {why}" if why.startswith("RUNNING") else
                    f"SHIP {short} NOT-GATED: {why}; run `kit gate run {short} --base origin/{branch}` again")
        if not pushed and (refused := not_ready(sha, tree, result, config, getattr(a, "config", None))
                           or red_alone(out, sha, result) or elsewhere(short, tree, branch, ask)):
            return refused
        files = [] if pushed else core.changed_files(sha, there, cwd=tree)
        due = bool(cfg.get("deploy")) and (owed or any(not core.matches(f, config["docs_only"]) for f in files))
        if due and (head := core.git("rev-parse", "HEAD", cwd=tree)) != sha:
            return (f"SHIP {short} NOT-NOW: the deploy needs {tree} at this sha, it is at {head[:8]}; nothing "
                    f"{'deployed' if pushed else 'pushed'}; gate and ship {head[:8]}")
        if not pushed:
            if not record(deploy_owed=due):  # before the push: a ship that dies after it leaves its deploy to the next one
                return f"SHIP {short} NOT-NOW: a newer gate of it began; nothing pushed; ship again when it has ended"
            step("push", [*core.PUSH, "origin", f"{sha}:refs/heads/{branch}"], env=core.git_env())
            step("look", look, env=core.git_env())  # the push itself moved `there`, also when it went to a `pushurl`
            if not a.dry_run and not under(sha, there, tree):
                raise ShipError("look", f"origin/{branch} does not hold it after the push: see where `git remote -v` pushes")
        if due:
            step("deploy", cfg["deploy"], shell=True)
            if cfg.get("health") and not a.dry_run:
                healthy(cfg["health"])
        remote = remote_ff(config, step, sha)
    except ShipError as e:
        return f"SHIP {short} FAIL {e.step}: {e.reason}"
    deployed = "yes" if due else "no"
    flaky = result.get("new_flaky") or []
    old = [f"{p['name']}:{i['id']}" for p in result.get("parts") or [] for i in p.get("old") or []]
    line = (f"SHIP {short} OK pushed={short} deploy={deployed} remote={remote}"
            + (f" new-flaky={','.join(f['part'] + ':' + f['id'] for f in flaky)} (list it in .kit/known-reds.json)" if flaky else "")
            + (f" old={','.join(old)} (list each: its `listing` in .work/ci/{short}.json)" if old else "")
            + (" (dry run: nothing changed)" if a.dry_run else ""))
    if not record(shipped={"summary": f"{short} deploy={deployed}", "line": line, "steps": steps}, deploy_owed=False):
        line += " (not noted in its result: a newer gate of this sha has begun)"
    return line


def exit_of_ship(line: str) -> int:
    """0 shipped, or in `origin/main` already; 3 not now: a gate of it runs, or a deploy is due and the checkout moved
    on; else 1."""
    return {"OK": 0, "NOT-NOW": 3}.get(line.split()[2].strip(":"), 1)


def under(old: str, new: str, tree: Path) -> bool:
    """Whether commit `old` is `new` or lies under it; False when either is unknown."""
    return core.run(["git", "merge-base", "--is-ancestor", old, new], cwd=str(tree)).returncode == 0


def no_main(short: str, branch: str) -> str:
    return f"SHIP {short} NO MAIN: origin has no branch `{branch}`; its first push is made by hand"


def red_alone(out: Path, sha: str, result: dict) -> str:
    """The refusal when an `--only` run of the sha, newer than its whole gate, found a red."""
    only, _ = latest(out, f"{sha[:8]}.only", sha)
    if not only or only["verdict"] != "NEW-RED" or only.get("at", 0) <= result.get("at", 0):
        return ""
    return (f"SHIP {sha[:8]} NOT-GREEN: a newer `--only` run of it said NEW-RED (logs: {out / sha[:8]}.only); run "
            f"`kit gate run {sha[:8]} --fresh` with the same `--base`")


def elsewhere(short: str, tree: Path, branch: str, ask: dict) -> str:
    """The refusal when a push to `origin` does not go to the one repository just fetched (`remote.origin.pushurl`, a
    second `url`): another address may be the same place, and is when its branch stands at the same commit. No address
    is said: it may hold a password."""
    at, to = (core.git("remote", "get-url", *more, "--all", "origin", cwd=tree).splitlines() for more in ([], ["--push"]))
    if to == at[:1]:
        return ""
    if len(to) == 1:
        said = core.run(["git", "ls-remote", to[0], f"refs/heads/{branch}"], **ask).stdout.split()
        if said[:1] == [core.git("rev-parse", f"refs/remotes/origin/{branch}", cwd=tree)]:
            return ""
    return (f"SHIP {short} PUSH-URL: a push to `origin` goes to {'several places' if to[1:] else 'another place'} than a "
            f"fetch from it, so what is there now is not known; see `git remote -v`, and give `origin` one address")


def unrun(sha: str, result: dict, config: dict, machine: str | None, tree: Path) -> str:
    """Why the gate's plan did not test all that the sha changes; "" when it did. First a changed path that no part has
    (`docs_only` ones need none): only a gate of every part (`--all`) counts then. Then each part of the sha's `ci.json`,
    or left out by the gate, that has no run in this result. A reused or carried part did run, on the same inputs; the
    shares of a split part stand for it. A part the plan skipped as `core.UNTOUCHED` is fine if the gate measured from
    the very commit `origin/main` stands on, and this diff, read again here, has no path of that part's."""
    ran = {n for p in result.get("parts") or [] for n in (p["name"], p.get("of"))}
    left = {s["name"]: s.get("reason") or "skipped, no reason given" for s in result.get("skipped") or []}
    own = core.of_commit(config, sha, machine)
    globs = {p["name"]: p.get("paths", ["*"]) for p in own.get("parts") or []}
    missing = [n for n in dict.fromkeys([*globs, *left]) if n not in ran]
    origin = core.git("rev-parse", f"refs/remotes/origin/{core.trunk(tree)}", cwd=tree)
    changed, since = core.changed_files(sha, origin, cwd=tree), result.get("since") or "no base"
    if nobodys := core.strays(changed, own, list(globs.values())):
        named = nobodys[0] + (f" and {len(nobodys) - 1} more" if nobodys[1:] else "")
        if not globs:
            return f"its .kit/ci.json names no part, so nothing tested {named}; add a part"
        if result.get("mode") != "all":
            return f"no part has {named} in its `paths`"

    def stops(name: str) -> str:
        if left.get(name) != core.UNTOUCHED or result.get("mode") != "auto" or name not in globs:
            return left.get(name, "not in the result")
        if since != origin:
            return f"skipped against {since[:8]}, not origin/main's {origin[:8]}"
        if hit := [f for f in changed if core.matches(f, globs[name])]:
            return f"skipped, but {hit[0]} changed"
        return ""
    return ", ".join(f"{n} ({why})" for n in missing if (why := stops(n)))


def not_ready(sha: str, tree: Path, result: dict | None, config: dict, machine: str | None) -> str:
    """`ship`'s refusals once fetched: a sha `main` does not have, no gate of it with every part (`unrun`), not green,
    `origin/main` moved, an earlier merge no gate tested, old reds judged at another base. "" when it may ship."""
    short, branch = sha[:8], core.trunk(tree)
    there, again = f"refs/remotes/origin/{branch}", f"run `kit gate run {short} --base origin/{branch}` first"
    if not under(sha, f"refs/heads/{branch}", tree):
        return f"SHIP {short} NOT-IN-MAIN: `{branch}` does not hold this sha; merge it first"
    if not result or result.get("sha") != sha or result.get("mode") == "only":
        return f"SHIP {short} NOT-GATED: no full gate of this sha; {again}"
    if result["verdict"] not in core.SHIPPABLE:
        return f"SHIP {short} NOT-GREEN: the gate said {result['verdict']}"
    if core.run(["git", "rev-parse", "--verify", "--quiet", there], cwd=str(tree)).returncode != 0:
        return no_main(short, branch)
    if not under(there, sha, tree):
        return f"SHIP {short} MOVED: origin/{branch} moved past the merge's base; merge it and gate again"
    # a commit on `main` gated against `main` is measured from its first parent: a merge just below it is untested
    if (since := result.get("since")) and since != core.EMPTY_TREE and not under(since, there, tree):
        return (f"SHIP {short} UNTESTED: its gate looked only at what came after {since[:8]}, which origin/{branch} lacks; "
                f"{again}")
    if left := unrun(sha, result, config, machine, tree):
        every = "no part has " in left  # the same plan again would skip the same parts
        return f"SHIP {short} NOT-GATED: not all of it was tested: {left}; {again.replace(' --base', ' --all --base') if every else again}"
    # old reds judged at local main's tip (a gate before the fast-forward onto main) may be unshipped reds of other
    # branches: only those judged where origin/main as fetched meets the sha hold (`old_reds`)
    if n_old := sum(len(p.get("old") or []) for p in result.get("parts") or []):
        shipped = core.run(["git", "merge-base", sha, there], cwd=str(tree)).stdout.strip()
        if result.get("old_base") != shipped:
            return (f"SHIP {short} NOT-GREEN: {n_old} old red(s) judged at {(result.get('old_base') or 'no base')[:8]}, "
                    f"not at origin/{branch}'s {shipped[:8] or '(none)'}: gate it again")
    return ""


def healthy(url: str) -> None:
    for _ in range(10):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(3)
    raise ShipError("health", f"{url} did not answer 200")


def remote_ff(config: dict, step, sha: str) -> str:
    """The remote machine's checkout fast-forwarded to the pushed main (a push of a temp branch, then `--ff-only`
    there). `skip` with no `remote.git`; a failure is reported, the ship stands."""
    r = config.get("remote") or {}
    if not r.get("git") or config.get("no_remote"):
        return "skip"
    tmp = f"ci/ship-{sha[:8]}"
    try:
        step("remote-push", [*core.PUSH, "-f", r["git"], f"{sha}:refs/heads/{tmp}"], env=core.git_env())
        step("remote-ff", ["ssh", *core.SSH_OPTS, r["ssh"], f"cd {r.get('repo', '.')} && {{ git merge -q --ff-only {tmp}; rc=$?; git branch -q -D {tmp}; exit $rc; }}"])
    except ShipError as e:
        return f"fail({e.reason[:60]})"
    return "ok"
