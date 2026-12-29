"""A gate's run folder and its end (`gate.py`): the mark `take` makes, `wait`, and `ship`."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import importlib.util
import json
import os
import re
import shlex
import shutil
import subprocess
import time
import uuid
import urllib.parse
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
    if done is not None and done > marked and core.named(folder, path):
        return None
    by = next((x[3:] for x in text.splitlines() if x.startswith("by ")), "?")
    at = next((x[3:] for x in text.splitlines() if x.startswith("at ")), "")
    when = time.strftime("%H:%M:%S", time.localtime(float(at))) if at.isdigit() else "?"
    return f"GATE {sha[:8]} CANCELLED: by {by} at {when} (logs: {folder})"


def latest(out: Path, name: str, sha: str) -> tuple[dict | None, str]:
    """The result of the newest run in the run folder `name`; or None and why there is none: it runs, was cancelled or
    killed, or its json cannot be read. An older run's result is never given in its place. (None, ""): never run."""
    folder, path = out / name, out / f"{name}.json"
    if core.named(folder, path):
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
    """`kit gate status`: a cancelled run's line (`cancelled`), the lines of the newest whole run (`latest`) under any
    newer red (`red_since`), the gate slots and the line. Exit 0 with that run's result and no line over it; else 1."""
    out, view = core.out_dir(config), gate_queue.gate_view(config)
    gone = [g for n in (sha[:8], sha[:8] + ".only") if (g := cancelled(out / n, out / f"{n}.json", sha))]
    result, why = latest(out, sha[:8], sha)
    if result and (red := over(out, sha, result)):
        gone.append(red)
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
    """A gate of the run `folder` lives (its `gate.pid`, `live`) and its result is not in the json `path` (`named`)."""
    pid = folder / "gate.pid"
    try:
        text = pid.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    return core.live(pid, text) and not core.named(folder, path)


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
        if done is None or not core.named(folder, path):  # no result of the newest mark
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
        red = "" if name != sha[:8] else over(out, sha, result)
        return gate_reds.show(result, quiet=True, note="\n".join(x for x in (red, note) if x)), 1 if red else exit_of(result)


def exit_of(result: dict) -> int:
    return 0 if result["verdict"] in core.SHIPPABLE else gate_queue.EXIT_HELD if result["verdict"] == "STOPPED" else 1


# ---------------------------------------------------------------- ship

class ShipError(Exception):
    def __init__(self, step: str, reason: str):
        super().__init__(step)
        self.step, self.reason = step, " ".join(reason.split())[:200]


def ship(sha: str, a, config: dict, secret=lambda sha, there: "") -> str:
    """`main` published at this very sha, which has passed its gate; HEAD may have moved on. In order: fetch, the
    refusals (`latest`, `not_ready`, `elsewhere`, last a `secret`, by `cli.secret`), the push of the sha (never forced, no other ref), the deploy (not for a
    docs-only diff) and its health check, or the one restart of the app that follows `main` (`follows`), the remote's
    fast-forward. What follows the push is owed (`owed`) from before the push until it worked, by whichever ship comes
    next. One line, its third word the outcome (`exit_of_ship`)."""
    short, cfg, steps, said = sha[:8], config.get("ship") or {}, [], ""
    tree = Path(cfg.get("tree") or core.main_checkout(config["main"]) or config["main"])
    os.environ["VIBECODE_MAIN"] = "1"  # main_hook.mjs's permit for the push of `main`
    out, branch, result = core.out_dir(config), core.trunk(tree), None
    path, there = out / f"{short}.json", f"refs/remotes/origin/{branch}"
    logs = out / "deploy.log", out / "deploy.err.log"

    def step(name: str, args, check=True, shell=False, env=None, logs=(None, None)) -> str:
        steps.append(name)
        if a.dry_run:
            print(f"  would run ({name}): {args if isinstance(args, str) else ' '.join(map(str, args))}")
            return ""
        wait = core.GIT_STEP_S.get(name)
        if wait:  # a hook, a credential prompt or a dead network held the ship for good: bounded, no stdin, no prompt
            env = {**(env or os.environ), "GIT_TERMINAL_PROMPT": "0"}
        done = core.run(args, cwd=str(tree), shell=shell, env=env, timeout=wait or 30 * 60,
                        stdin=subprocess.DEVNULL if wait else None, log=logs[0], errors=logs[1])
        if wait and done.returncode == -9 and done.stderr == "timed out":
            raise ShipError(name, f"timed out after {wait}s (a hook, a prompt or the network)")
        if check and done.returncode != 0:
            told = [done.stderr, done.stdout, *(x.read_text(encoding="utf-8", errors="replace") for x in reversed(logs) if x)]  # its errors first
            said = next((x for x in told if x.strip()), f"exit {done.returncode}")
            said = core.hide(said).strip().splitlines()
            why = [ln for ln in said if ln.startswith(("remote: ", " ! "))]  # a refused push: git's last line is a hint
            raise ShipError(name, " ".join(why) or said[-1])
        return done.stdout

    def same() -> bool:
        """No newer gate of the sha has begun or ended: the result this ship goes by is still the one."""
        return latest(out, short, sha)[0] == result

    def record(**more) -> bool:
        """Into the very result this ship goes by. False, nothing written: it is not the newest (`same`)."""
        if result and not a.dry_run:
            if not same():
                return False
            result.update(more)
            result["line"] = gate_reds.status_line(result)
            core.write(path, result)
        return True

    def paid(name: str) -> None:
        if not a.dry_run:
            owe(out, [(step, at) for step, at in owed(out) if step != name or not under(at, sha, tree)])

    if config.get("_unread"):
        return (f"SHIP {short} CONFIG: {config['_unread']}, so its deploy is not known: nothing pushed; correct that file "
                f"there, then ship again")
    try:
        app, later = follows(tree, core.home(config))
    except Exception as e:  # noqa: BLE001 - its own `Wrong`, or what else keeps that file from being read
        return f"SHIP {short} CONFIG: {e}: nothing pushed"
    publish, wrong = ("", "") if app else publishes(cfg.get("deploy"), sha, tree, config)
    if wrong:
        return f"SHIP {short} CONFIG: `ship.deploy` {wrong}: nothing pushed"
    if "origin" not in core.run(["git", "remote"], cwd=str(tree)).stdout.split():  # ship pushes there: nothing done yet
        return (f"SHIP {short} NO REMOTE: {tree} has no git remote `origin`, so there is nowhere to push; the owner adds it (`git remote add origin <url>`), then ship again")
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
        pushed, debts = under(sha, there, tree), owed(out)
        does = {"deploy": bool(app or cfg.get("deploy")), "remote": has_remote(config)}
        owes = {step for step, at in debts if does.get(step) and under(at, sha, tree)}
        already = f"in origin/{branch} already"
        if pushed and not owes:
            left = [at[:8] for step, at in debts if step == "deploy" and does[step] and under(at, there, tree)]
            line = (f"SHIP {short} OK {already}: nothing pushed"
                    + (f"; the deploy of {left[-1]} above it is still owed: ship that one" if left else ""))
            if result and not result.get("shipped"):  # pushed by hand, or a ship that died before it wrote this
                record(shipped={"summary": f"{short} already", "line": line, "steps": []})
            return line
        now = f"{already}, its {' and '.join(sorted(owes))} still owed: " if pushed else ""
        if why.startswith("RUNNING"):
            return f"SHIP {short} NOT-NOW: {now}{why}"
        if pushed:  # it passed a gate to get there; a later one that ended without an answer says nothing against it
            if red := red_since(out, sha, result) or ("the gate said " + result["verdict"] if (result or {}).get("verdict") in
                                              ("NEW-RED", "ERROR") else ""):
                return f"SHIP {short} NOT-GREEN: {now}{red}"
        elif why:
            return f"SHIP {short} NOT-GATED: {why}; run `kit gate run {short} --base origin/{branch}` again"
        elif refused := not_ready(sha, tree, result, config, getattr(a, "config", None)) or elsewhere(short, tree, branch, ask):
            return refused
        elif red := red_since(out, sha, result):
            return f"SHIP {short} NOT-GREEN: {red}"
        files = [] if pushed else core.changed_files(sha, there, cwd=tree)
        due = does["deploy"] and ("deploy" in owes or any(not core.matches(f, config["docs_only"]) for f in files))
        if due and (head := core.git("rev-parse", "HEAD", cwd=tree)) != sha and not (later and under(sha, head, tree)):
            return (f"SHIP {short} NOT-NOW: {now}the deploy needs {tree} at this sha, it is at {head[:8]}; nothing "
                    f"{'deployed' if pushed else 'pushed'}; gate and ship {head[:8]}")
        if not pushed:
            if not a.dry_run:
                if not same() or core.outdone(path):
                    return f"SHIP {short} NOT-NOW: a newer gate of it began; nothing pushed; ship again when it has ended"
                if late := late_red(sha, result, config, tree):
                    return late
                owe(out, [*debts, *([("deploy", sha)] if due else []), *([("remote", sha)] if has_remote(config) else [])])
            if why := secret(sha, there):  # what is owed is noted by now, so after a push by hand the next ship does it
                return (f"SHIP {short} SECRET: {why}; nothing pushed; fix: tell the owner. It is theirs to take it out of the commits. If it "
                        f"holds none, as a `.env.example` with made-up values, they push it: git -C \"{tree.as_posix()}\" push origin "
                        f"{sha[:12]}:refs/heads/{branch} ; then `kit gate ship {short} --words \"<their words>\"` once more"
                        + (", for only that brings the app to it" if due else ""))
            step("push", [*core.PUSH, "origin", f"{sha}:refs/heads/{branch}"], env=core.git_env())
            step("look", look, env=core.git_env())  # the push itself moved `there`, also when it went to a `pushurl`
            if not a.dry_run and not under(sha, there, tree):
                raise ShipError("look", f"origin/{branch} does not hold it after the push: see where `git remote -v` pushes")
        if due and app:
            step("deploy", ["kit", "app", "run"]) if a.dry_run else steps.append("deploy")
            code, said = (0, "") if a.dry_run else app(sha)
            if code == 3:
                return f"SHIP {short} NOT-SURE: {already}, its deploy still owed: {said}; then ship it again"
            if code:
                raise ShipError("deploy", said)
            paid("deploy")
        elif due:
            # into files: a server that it started holds its output, and a pipe would wait for that one
            step("deploy", publish, shell=isinstance(publish, str), logs=logs)
            if cfg.get("health") and not a.dry_run:
                healthy(cfg["health"])
            paid("deploy")
        remote = remote_ff(config, step, sha)
        if remote == "ok":
            paid("remote")
    except ShipError as e:
        also = f"; it is in origin/{branch}, its deploy still owed: ship it again" if e.step in ("deploy", "health") else ""
        also += f"; all it said: {', '.join(x.as_posix() for x in logs)}" if e.step == "deploy" and not app else ""
        return f"SHIP {short} FAIL {e.step}: {e.reason}{also}"
    deployed = "yes" if due else "no"
    flaky = (result or {}).get("new_flaky") or []
    old = [f"{p['name']}:{i['id']}" for p in (result or {}).get("parts") or [] for i in p.get("old") or []]
    line = (f"SHIP {short} OK {already + ':' if pushed else f'pushed={short}'} deploy={deployed} remote={remote}"
            + (f" new-flaky={','.join(f['part'] + ':' + f['id'] for f in flaky)} (list it in .kit/known-reds.json by `kit own`)" if flaky else "")
            + (f" old={','.join(old)} (list each by `kit own`: its `listing` in .work/ci/{short}.json)" if old else "")
            + (f" ({said})" if said else "")
            + (" (dry run: nothing changed)" if a.dry_run else ""))
    if not record(shipped={"summary": f"{short} deploy={deployed}", "line": line, "steps": steps}):
        line += " (not noted in its result: a newer gate of this sha has begun)"
    return line


def owed(out: Path) -> list[tuple[str, str]]:
    """What ships left to do after their push, `<step> <sha>` a line in `ship-owed`: `deploy`, `remote` (the other
    machine's fast-forward). Not in a gate's result: the next gate of the sha writes a new one."""
    try:
        lines = (out / "ship-owed").read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    return [(line.split()[0], line.split()[1]) for line in lines if len(line.split()) == 2]


def owe(out: Path, debts: list[tuple[str, str]]) -> None:
    tmp = out / f"ship-owed.{os.getpid()}.tmp"
    tmp.write_text("".join(f"{step} {sha}\n" for step, sha in dict.fromkeys(debts)), encoding="utf-8")
    os.replace(tmp, out / "ship-owed")


def exit_of_ship(line: str) -> int:
    """0 shipped, or in `origin/main` already; 3 not now: a gate of it runs, or a deploy is due and the checkout moved
    on; else 1, NOT-SURE too: somebody has to look, the next ship does not settle it."""
    return {"OK": 0, "NOT-NOW": 3}.get(line.split()[2].strip(":"), 1)


def under(old: str, new: str, tree: Path) -> bool:
    """Whether commit `old` is `new` or lies under it; False when either is unknown."""
    return core.run(["git", "merge-base", "--is-ancestor", old, new], cwd=str(tree)).returncode == 0


def no_main(short: str, branch: str) -> str:
    return f"SHIP {short} NO MAIN: origin has no branch `{branch}`; the owner makes its first push"


def rerun(sha: str, result: dict | None) -> str:
    """The command of the sha's next gate, up to its `--base`. After a gate of every part, one of every part again: it may
    have been one because a plain gate leaves something untested (`unrun`), and then asks for `--all`."""
    return f"kit gate run {sha[:8]}" + (" --all" if (result or {}).get("mode") == "all" else "")


def red_since(out: Path, sha: str, result: dict | None) -> str:
    """Why the passed gate `result` of the sha does not count: a red of it is open, or came after that gate was planned
    (`core.outdone`). An `--only` run's red too."""
    path = out / f"{sha[:8]}.red"
    found = core.reds(path)
    if names := sorted({e["part"] or "a line that cannot be read" for e in core.against(found)}):
        return (f"a red of it is open ({', '.join(names)}; {path}) until that part passes; run `{rerun(sha, result)}` again "
                f"with the same `--base`: it runs it whole")
    if not core.outdone(out / f"{sha[:8]}.json"):
        return ""
    return (f"a newer run of it was red ({found[-1]['part']}, {path}); run `{rerun(sha, result)}` again with the same "
            f"`--base`")


def over(out: Path, sha: str, result: dict) -> str:
    """The line over a whole run's passed result that does not count (`red_since`), else ""."""
    red = red_since(out, sha, result) if result["verdict"] in core.SHIPPABLE else ""
    return red and f"GATE {sha[:8]} NOT-GREEN: {red}"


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
            return f"its .kit/ci.json names no part, so nothing tested {named}; add a part by `kit own`"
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


def late_red(sha: str, result: dict, config: dict, tree: Path) -> str:
    """The refusal for an open red of a commit below the sha, not in `origin/main` yet, that the sha's gate did not know
    when it was planned: by its line, as `<sha8>.red` only grows (`below` in the result), not by a count, which stays the
    same when one ends and another comes. The next gate knows it, whatever it finds. "" when there is none."""
    short, there = sha[:8], f"origin/{core.trunk(tree)}"
    known = {tuple(e) for e in result.get("below") or []}
    late = [e for e in core.opened_below(config, sha, f"refs/remotes/{there}", tree) if (e["sha"][:8], e["line"]) not in known]
    if not late:
        return ""
    more = f" (and {len(late) - 1} more)" if late[1:] else ""
    why = ("noted after its gate was planned" if "below" in result else
           "and its result, of an older core/gate, does not say whether its gate knew that")
    return (f"SHIP {short} NOT-GREEN: a commit below it, {late[0]['sha'][:8]}, is red in "
            f"{late[0]['part'] or 'a line that cannot be read'}{more}, {why}; run `{rerun(sha, result)} --base {there}` again: "
            f"it looks at that")


def not_ready(sha: str, tree: Path, result: dict | None, config: dict, machine: str | None) -> str:
    """`ship`'s refusals once fetched: a sha `main` does not have, no gate of it with every part (`unrun`), not green,
    `origin/main` moved, an earlier merge no gate tested, a red below it (`late_red`), old reds
    judged at another base. "" when it may ship."""
    short, branch = sha[:8], core.trunk(tree)
    there, again = f"refs/remotes/origin/{branch}", f"run `{rerun(sha, result)} --base origin/{branch}` first"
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
    if late := late_red(sha, result, config, tree):
        return late
    # old reds judged at local main's tip (a gate before the fast-forward onto main) may be unshipped reds of other
    # branches: only those judged where origin/main as fetched meets the sha hold (`old_reds`)
    if n_old := sum(len(p.get("old") or []) for p in result.get("parts") or []):
        shipped = core.run(["git", "merge-base", sha, there], cwd=str(tree)).stdout.strip()
        if result.get("old_base") != shipped:
            return (f"SHIP {short} NOT-GREEN: {n_old} old red(s) judged at {(result.get('old_base') or 'no base')[:8]}, "
                    f"not at origin/{branch}'s {shipped[:8] or '(none)'}: gate it again")
    return ""


def follows(tree: Path, home: Path):
    """The owner's app has its own way to start (`up` in `.kit/app.json`): the call that has it run at least a given sha,
    in one restart with the one that a merge asked for. It gives (0, "" or a word more), (1, why not) or (3, why it is not sure).
    None: `ship.deploy` does it, as ever.
    And whether it may run a later one: only an app that follows `main` would have had that anyway."""
    file = Path(__file__).resolve().parents[1] / "app" / "follow.py"
    if not file.is_file():
        return None, False
    spec = importlib.util.spec_from_file_location("app_follow", file)
    follow = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(follow)
    place = follow.Place(tree, (core.kit.HOME or tree) / ".kit" / "app.json", home / ".work" / "app")
    if not (conf := follow.settings(place)):
        return None, False
    then = follow.walk(conf, file.parents[1] / "kit.py")
    return (lambda sha: follow.publish(place, sha, then)), conf["follows"]


WORD = re.compile(r"\{(id|says)\}")
SHELL = re.compile(r"[|;<>&$`]")


def publishes(command: str | None, sha: str, tree: Path, config: dict) -> tuple[str | list[str], str]:
    """(the project's publish command, what is wrong with it). One that has `{id}` or `{says}` gets the name of the newest job
    in the sha and what it brings, each as a single argument to the program itself: no shell reads the words. Any other
    command goes to a shell, as ever."""
    if not command or not WORD.search(command):
        return command or "", ""
    if odd := SHELL.search(command):
        return "", f"has {{id}} or {{says}}, so no shell runs it, and it needs one for `{odd[0]}`; put that into a script and name the script"
    try:
        program, *args = shlex.split(command) if os.name != "nt" else [x.replace('"', "") for x in shlex.split(command, posix=False)]
    except ValueError as e:
        return "", f"cannot be read: {e}"
    found = shutil.which(str(tree / program) if re.search(r"[/\\]", program) else program)  # an absolute one stays as it is
    if not found:
        return "", f"names {program}, and there is no such program"
    if found.lower().endswith((".cmd", ".bat")):
        return "", f"has {{id}} or {{says}}, and {found} is run by a shell that would read the words; name the program behind it, as `node <file>`"
    words = dict(zip(("id", "says"), newest(sha, tree, config)))
    return [found, *(WORD.sub(lambda m: words[m[1]], x) for x in args)], ""


def newest(sha: str, tree: Path, config: dict) -> tuple[str, str]:
    """(the job, what it brings) of the top entry in the sha's list of merges; without one the commit speaks for itself. The hidden
    folder's list is in no commit of the project, and may be ahead of the sha: there the top entry is the first whose commit the sha holds.
    That is the one which `kit merge` made of the job, by its record: an entry names the job's own last commit, and no history holds that."""
    def landed(entry) -> str:
        rec = core.kit.read(core.home(config) / ".work" / entry[1] / "merged.json") or {}
        return rec["merge"] if str(rec.get("head")).startswith(entry[2]) else entry[2]
    if core.kit.HOME:
        file = core.kit.docs("MERGES.md")
        text = file.read_text(encoding="utf-8", errors="replace") if file.is_file() else ""
    else:
        try:
            docs = json.loads((tree / ".kit" / "kit.json").read_text(encoding="utf-8-sig")).get("docs_folder") or "docs"
        except (OSError, ValueError):
            docs = "docs"
        file = docs.replace("\\", "/").strip("/") + "/MERGES.md"
        text = core.run(["git", "show", f"{sha}:{file}"], cwd=str(tree)).stdout or ""
        if file.startswith(".work/") and (core.home(config) / file).is_file():  # docs that git never sees
            text = (core.home(config) / file).read_text(encoding="utf-8", errors="replace")
    entries = re.finditer(r"^### [^\n]* · (\S+) · (\w{7,40})\s*$(.*?)(?=^### |\Z)", text, re.M | re.S)
    if (entry := next((x for x in entries if not core.kit.HOME or under(landed(x), sha, tree)), None)) and \
            (what := re.search(r"^- \*\*What:\*\*[ \t]*(\S.*?)\s*$", entry[3], re.M)):
        return entry[1], what[1]
    return sha[:8], core.run(["git", "log", "-1", "--format=%s", sha, "--"], cwd=str(tree)).stdout.strip()


def healthy(url: str) -> None:
    here = urllib.parse.urlsplit(url).hostname in ("127.0.0.1", "::1", "localhost")  # no proxy knows this machine's own
    ask = urllib.request.build_opener(*[urllib.request.ProxyHandler({})] * here)
    for _ in range(10):
        try:
            with ask.open(url, timeout=5) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(3)
    raise ShipError("health", f"{url} did not answer 200")


def has_remote(config: dict) -> bool:
    return bool((config.get("remote") or {}).get("git")) and not config.get("no_remote")


def remote_ff(config: dict, step, sha: str) -> str:
    """The remote machine's checkout fast-forwarded to the pushed main (a push of a temp branch, then `--ff-only`
    there). `skip` with no `remote.git`; a failure is reported, the ship stands, and the next ship tries again."""
    if not has_remote(config):
        return "skip"
    r = config["remote"]
    tmp = f"ci/ship-{sha[:8]}"
    try:
        step("remote-push", [*core.PUSH, "-f", r["git"], f"{sha}:refs/heads/{tmp}"], env=core.git_env())
        step("remote-ff", ["ssh", *core.SSH_OPTS, r["ssh"], f"cd {r.get('repo', '.')} && {{ git merge -q --ff-only {tmp}; rc=$?; git branch -q -D {tmp}; exit $rc; }}"])
    except ShipError as e:
        return f"fail({e.reason[:60]})"
    return "ok"
