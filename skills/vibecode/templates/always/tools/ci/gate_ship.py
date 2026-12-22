"""A gate's run folder and its end (`gate.py`): the mark `take` makes, `wait`, and `ship`."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import os
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

import gate_core as core
import gate_queue  # noqa: E402
import gate_slots
import gate_reds
from lock import drop_if, since


def take(logs: Path, more: str = "") -> bool:
    """`run`'s mark of its folder: `gate.pid` with this pid (and `OPENCODE_SESSION_ID`: whose gate; coord-beat drops
    the waits of a gate whose pid is gone; `more`: its `sha` and `branch` lines, which `stop_older` reads), made
    exclusively, so of two runs of one commit one gets it. False while
    the mark's gate lives (`live`): nothing made, wiped or written. A dead gate's mark is replaced once, and only
    while it is the mark judged dead (`drop_if`): a run that took it in between wins."""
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
            f.write(f"pid {os.getpid()}\n" + (f"session {sid}\n" if sid else "") + more)
        (logs / CANCELLED).unlink(missing_ok=True)  # an older run's `gate.py cancel` (`gate_cancel`)
        return True
    return False


def clear(logs: Path) -> None:
    """An earlier run's files go before this run writes; its own mark (`take`) stays."""
    for old in logs.iterdir():
        if old.name == "gate.pid":
            continue
        if old.is_dir() and not old.is_symlink():
            shutil.rmtree(old, ignore_errors=True)
        else:
            old.unlink(missing_ok=True)


LOOK_S = 5  # `wait`: a look at the run folder this often
READ_S = 20  # `wait`: a json that does not parse is read again for this long (being written)
START_S = 60  # `wait`: a gate started beside it marks its folder only after Python's start, the config and
# `git rev-parse`; until then no mark newer than `wait`'s start answers NONE or DEAD


CANCELLED = "cancelled"  # `<run>/cancelled`: `gate.py cancel` killed its gate (`gate_cancel`)


def cancelled(folder: Path, path: Path, sha: str) -> str | None:
    """`gate.py cancel`'s line for a run whose gate it killed (`<run>/cancelled` as new as its json `path`, or no
    json), else None."""
    mark, done = folder / CANCELLED, mtime(path)
    try:
        text, marked = mark.read_text(encoding="utf-8"), mark.stat().st_mtime
    except OSError:
        return None
    if done is not None and done > marked:
        return None
    by = next((x[3:] for x in text.splitlines() if x.startswith("by ")), "?")
    at = next((x[3:] for x in text.splitlines() if x.startswith("at ")), "")
    when = time.strftime("%H:%M:%S", time.localtime(float(at))) if at.isdigit() else "?"
    return f"GATE {sha[:8]} CANCELLED: by {by} at {when} (logs: {folder})"


def status(config: dict, sha: str) -> tuple[str, int]:
    """`gate.py status`: a cancelled run's line (`cancelled`), the last whole run's lines, the gate slots and the
    line. Exit 0 with a whole run's json and no cancelled run; else 1."""
    out = core.out_dir(config)
    gone = [g for n in (sha[:8], sha[:8] + ".only") if (g := cancelled(out / n, out / f"{n}.json", sha))]
    path, view = out / f"{sha[:8]}.json", gate_queue.gate_view(config)
    if path.exists() and not cancelled(out / sha[:8], path, sha):
        shown = gate_reds.show(json.loads(path.read_text(encoding="utf-8")), quiet=False)
        return "\n".join([*gone, shown, view]), 1 if gone else 0
    if gone:
        return "\n".join([*gone, view]), 1
    return f"GATE {sha[:8]} NONE: no run yet ({path})\n{view}", 1


def mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def running(folder: Path, path: Path) -> bool:
    """A gate of the run `folder` lives (its `gate.pid`, `live`) and wrote no json (`path`) as new as its mark."""
    pid = folder / "gate.pid"
    try:
        text = pid.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    marked, done = mtime(pid), mtime(path)
    return core.live(pid, text) and not (done is not None and marked is not None and done >= marked)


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
    the result of <HH:MM:SS>, <n> min ago`. Its gate dead with no newer json: one `DEAD` line naming its folder (`CANCELLED`: `gate.py cancel` killed it); no
    gate and no json: `NONE`; both exit 1, once `wait` has looked for `START_S` with no mark newer than its start.
    A json that does not parse is looked at again, for `READ_S`."""
    name = sha[:8] + ".only" if only else later(out, sha)
    folder, path, since, unread = out / name, out / f"{name}.json", clock(), None
    while True:
        if running(folder, path):
            sleep(LOOK_S)
            continue
        marked, done = mtime(folder / "gate.pid"), mtime(path)
        if done is None or (marked is not None and done < marked):  # no result of the newest mark
            if gone := cancelled(folder, path, sha):  # `gate.py cancel` killed it (`gate_cancel`)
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


def main_worktree(config: dict) -> Path:
    """The worktree with `main` checked out (`ship.tree` in the config overrides)."""
    if (config.get("ship") or {}).get("tree"):
        return Path(config["ship"]["tree"])
    tree = None
    for line in core.git("worktree", "list", "--porcelain", cwd=config["main"]).splitlines():
        if line.startswith("worktree "):
            tree = line[9:]
        elif line.strip() == "branch refs/heads/main" and tree:
            return Path(tree)
    raise SystemExit("no worktree has main checked out")


def ship(sha: str, a, config: dict) -> str:
    """Only after a GREEN or KNOWN-RED gate of this very sha, from the main worktree at that sha. In order: fetch
    (MOVED when origin/main is no longer under the sha), the ROADMAP check, the merge log and its commit, the push,
    the vault, the deploy (not for a docs-only diff) and its health check, the remote's fast-forward."""
    short, tree, steps = sha[:8], main_worktree(config), []
    os.environ["VIBECODE_MAIN"] = "1"  # main_hook.mjs's permit: the merge log's commit and the push of `main`
    path = core.out_dir(config) / f"{short}.json"
    result = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    if core.git("rev-parse", "HEAD", cwd=tree) != sha and not a.dry_run:
        return f"SHIP {short} FAIL tree: {tree} is not at the gated sha"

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
            raise ShipError(name, (done.stderr or done.stdout or f"exit {done.returncode}").strip().splitlines()[-1])
        return done.stdout

    if "origin" not in core.run(["git", "remote"], cwd=str(tree)).stdout.split():  # ship pushes there: nothing done yet
        return (f"SHIP {short} NO REMOTE: {tree} has no git remote `origin`, which ship fetches and pushes; add it "
                f"(`git remote add origin <url>`), then ship again")
    try:
        fetched = core.run(["git", "fetch", "-q", "origin"], cwd=str(tree), env=core.git_env(), timeout=core.GIT_NET_S)
        if fetched.returncode != 0:
            raise ShipError("fetch", "git fetch failed: " + ((fetched.stderr or "").strip().splitlines() or ["?"])[0])
        if refused := not_ready(sha, a, tree, result):
            return refused
        files = core.changed_files(sha, "origin/main", cwd=tree)
        code = [f for f in files if not core.matches(f, config["docs_only"])]
        cfg = config.get("ship") or {}
        up = a.up or ((f"yes, redeployed and healthy" if cfg.get("deploy") else "no deploy configured") if code else "no, docs only")
        if (tree / "tools/work/merge-log.py").exists() and (tree / "docs/MERGES.md").exists():
            log_merge(a, tree, config, short, up, step)
        pushed = sha if a.dry_run else core.git("rev-parse", "HEAD", cwd=tree)
        step("push", ["git", "push", "-q", "origin", "HEAD:main"], env=core.git_env())
        vault = vault_of(tree, a, step) if (tree / "tools/vault/vaultify.py").exists() else "skip"
        deployed = "no"
        if code and cfg.get("deploy") and config.get("autodeploy") and not a.dry_run:
            try:
                import autodeploy                            # the app follows main: its runner and lock, no 2nd build
            except ImportError:
                raise ShipError("deploy", "ci.json's `autodeploy` needs the ci-farm pack (tools/ci/autodeploy.py)") from None
            steps.append("deploy")
            autodeploy.mark(config)
            if autodeploy.run(config, tree, wait=True):
                raise ShipError("deploy", (autodeploy.read_state(config).get("tail") or ["autodeploy: FAIL"])[-1])
            deployed = "yes"
        elif code and cfg.get("deploy"):
            step("deploy", cfg["deploy"], shell=True)
            deployed = "yes"
            if cfg.get("health") and not a.dry_run:
                healthy(cfg["health"])
        remote = remote_ff(config, step, short)
    except ShipError as e:
        line = f"SHIP {short} FAIL {e.step}: {e.reason}"
    else:
        flaky = result.get("new_flaky") or []
        old = [f"{p['name']}:{i['id']}" for p in result.get("parts") or [] for i in p.get("old") or []]
        line = (f"SHIP {short} OK pushed={pushed[:8]} deploy={deployed} vault={vault} remote={remote}"
                + (f" new-flaky={','.join(f['part'] + ':' + f['id'] for f in flaky)} (list it in tools/ci/known-reds.json)" if flaky else "")
                + (f" old={','.join(old)} (list each: its `listing` in .work/ci/{short}.json)" if old else "")
                + (" (dry run: nothing changed)" if a.dry_run else ""))
        if not a.dry_run:
            result["shipped"] = {"summary": f"{pushed[:8]} deploy={deployed}", "line": line, "steps": steps}
            result["line"] = gate_reds.status_line(result)
            path.write_text(json.dumps(result, indent=1), encoding="utf-8")
    return line


def not_ready(sha: str, a, tree: Path, result: dict | None) -> str:
    """`ship`'s refusals once fetched: no full gate of the sha, not green, origin/main moved, old reds judged at
    another base, an open ROADMAP row. "" when it may ship."""
    short = sha[:8]
    if not result or result.get("sha") != sha or result.get("mode") == "only":
        return f"SHIP {short} NOT-GATED: no full gate of this sha (run `gate.py run {short}` first)"
    if result["verdict"] not in core.SHIPPABLE:
        return f"SHIP {short} NOT-GREEN: the gate said {result['verdict']}"
    if core.run(["git", "merge-base", "--is-ancestor", "origin/main", sha], cwd=str(tree)).returncode != 0:
        return f"SHIP {short} MOVED: origin/main moved past the merge's base; merge it and gate again"
    # old reds judged at local main's tip (a gate before the fast-forward onto main) may be unshipped reds of other
    # branches: only those judged where origin/main as fetched meets the sha hold (`old_reds`)
    if n_old := sum(len(p.get("old") or []) for p in result.get("parts") or []):
        shipped = core.run(["git", "merge-base", sha, "origin/main"], cwd=str(tree)).stdout.strip()
        if result.get("old_base") != shipped:
            return (f"SHIP {short} NOT-GREEN: {n_old} old red(s) judged at {(result.get('old_base') or 'no base')[:8]}, "
                    f"not at origin/main's {shipped[:8] or '(none)'}: gate it again")
    roadmap = core.run(["git", "show", f"{sha}:docs/ROADMAP.md"], cwd=str(tree)).stdout
    open_rows = [l for l in roadmap.splitlines() if l.startswith("|") and f"`{a.batch}`" in l and "✅" not in l]
    if open_rows and not a.no_roadmap:
        return f"SHIP {short} ROADMAP: `{a.batch}` has a docs/ROADMAP.md row not marked ✅ (or --no-roadmap)"
    return ""


def log_merge(a, tree: Path, config: dict, short: str, up: str, step) -> None:
    """`ship`'s merge-log entry and its commit; its cause and Try by default from the spec, else the report."""
    cause = a.from_ or cause_of(a.batch, tree, config["main"])  # the spec, then the report's From: line
    if not cause:
        raise ShipError("cause", f"NO CAUSE: no --from, no docs/specs/{a.batch}.md, no From: line in its report")
    try_ = a.try_ or try_of(a.batch, tree, config["main"])  # the spec's Try, else the report's
    if not try_:
        raise ShipError("cause", f"NO TRY: no --try, no **Try:** in docs/specs/{a.batch}.md, no Try in "
                                 f".work/{a.batch}/'s reports")
    step("merge-log", [sys.executable, "-I", "tools/work/merge-log.py", "--batch", a.batch, "--sha", short,
                       "--what", a.what, "--up", up, "--try", try_, "--from", cause])
    step("commit", ["git", "commit", "-q", "-m", f"Merge log: {a.batch}", "--", "docs/MERGES.md"])


def vault_of(tree: Path, a, step) -> str:
    """`ship`'s vault step: `written/misses` from vaultify.py's last line."""
    out = step("vault", [sys.executable, "-I", "tools/vault/vaultify.py", "--rev", "origin/main"], check=False)
    try:
        v = json.loads(out.strip().splitlines()[-1])
        vault = f"{v['written']}/{v['misses']}"
    except (IndexError, ValueError, KeyError):
        vault = "dry" if a.dry_run else "?"
    return vault


def cause_of(batch: str, tree: Path, main) -> str:
    """The merge's default cause (tools/work/cause.py, `merge-cause`): the spec in `tree`, then the `From:` line of
    `<main>/.work/<id>/report.md`; "" when there is none or the tree has no cause.py."""
    sys.path.insert(0, str(Path(tree) / "tools" / "work"))
    try:
        from cause import cause_in
    except ImportError:
        return ""
    return cause_in(batch, Path(tree), Path(main))


def try_of(batch: str, tree: Path, main) -> str:
    """The ship's default `--try` (tools/work/cause.py `try_in`, merge-log.py's reader too): the spec's `**Try:**` in
    `tree`, else the Try of `<main>/.work/<id>/`'s newest report."""
    sys.path.insert(0, str(Path(tree) / "tools" / "work"))
    try:
        from cause import try_in
    except ImportError:
        return ""
    return try_in(batch, Path(tree), Path(main))


def healthy(url: str) -> None:
    for _ in range(10):
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                if r.status == 200:
                    return
        except OSError:
            time.sleep(3)
    raise ShipError("health", f"{url} did not answer 200")


def remote_ff(config: dict, step, short: str) -> str:
    """The remote machine's checkout fast-forwarded to the pushed main (a push of a temp branch, then `--ff-only`
    there). `skip` with no `remote.git`; a failure is reported, the ship stands."""
    r = config.get("remote") or {}
    if not r.get("git") or config.get("no_remote"):
        return "skip"
    tmp = f"ci/ship-{short}"
    try:
        step("remote-push", ["git", "push", "-q", "-f", r["git"], f"HEAD:refs/heads/{tmp}"], env=core.git_env())
        step("remote-ff", ["ssh", *core.SSH_OPTS, r["ssh"], f"cd {r.get('repo', '.')} && {{ git merge -q --ff-only {tmp}; rc=$?; git branch -q -D {tmp}; exit $rc; }}"])
    except ShipError as e:
        return f"fail({e.reason[:60]})"
    return "ok"
