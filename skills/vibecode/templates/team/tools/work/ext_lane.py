#!/usr/bin/env python3
"""Start a builder lane on another provider's own CLI (`roles.py provider <name>`): the CLI does the whole job
headless in the batch's worktree, under its adapter's policy (tools/work/provider.py): no push, no commit, no write
to the worktree's `.git`, the shared git directory, the main tree (`.work/` included) or the `main` worktree.
When the CLI exits, this launcher, outside the agent, commits the lane's changes and runs `flow.py ready-check`
(the quick check, on the report so far; a lone `FAIL gate`, no gate of the head yet, passes), then the gate. The
project's test python (`test_python`: the `--python` of `ready_tests` in tools/ci/ci.json) the CLI may run; its venv
it reads, never writes (`provider.Agy.policy`).

python3 -I -X utf8 tools/work/ext_lane.py <id> --worktree <dir> --brief <file> [--provider P] [--model M]
    [--effort E] [--timeout S] [--accept-outside WHY] [--research] from a background shell. --provider defaults to
    roles.json's `provider`; --model to the builder's model for it; --effort to the model's profile
    (`provider.PROFILES`; on an id with an effort suffix it replaces the suffix, `Agy.run_as`), whose step budget the
    prompt names and whose brief cap refuses a bigger brief (exit 2, naming the fix).
    Under the main tree's `.work/<id>/` it writes `<cli>-settings.json` (the policy), `builder.json` (the digest's
    tag: provider and model), `<cli>-<n>.json` and `<cli>-<n>.err` (the CLI's reply and stderr),
    `transcript-<n>.jsonl` (the CLI's per-step transcript, for the review), `handoff-<n>.md` (conversation n's
    handoff, below), `usage-before.json` and `usage-after.json`, `cost.json` (the model, effort, minutes and the
    drop per bucket, to calibrate the profile), `ready-<n>.log`, `gate-<n>.log` and `report.md` (the worktree's
    `.bt/lane/report.md`, the one place the lane writes it, plus the usage drop per bucket, a transcript line per
    conversation, the handoffs, the detector's notes, a failed ready-check's FAIL and fix rows and the verdict).
Compaction: no CLI here has a headless compaction key (`provider.Agy.compact_source`), so a model whose profile has
`compact` (`provider.parts`: Gemini 0.5, 40 steps -> 2 conversations of 20) runs in fresh conversations: each but the
last is told to stop after its steps, write `.bt/lane/handoff.md` (what is done, what is left) and exit; the
launcher moves it to `.bt/lane/handoff-<n>.md` and starts conversation n+1 on it. A conversation that ends without
a handoff, or fails, ends the run. Each conversation is its own run number `<n>`.
    Last line: `READY FOR REVIEW <id> base=<sha> head=<sha>` (the CLI succeeded, a new commit, the ready-check and
    the gate passed), or `LANE FAILED <id> <why> soft-denied=<n> base=<sha> head=<sha>` (exit 1; a failed
    ready-check: `ready-check exit=<n>: FAIL <rows> (ready-<n>.log)`, no gate), or `LANE FAILED <id> wrote outside:
    [ready-check: |gate: ]<tree> <paths>`. The CLI missing or signed out, or the provider `opencode` (a
    `subagent` builder): exit 2, one line naming the fix. `--research`: no commit, ready-check, gate or test
    python; `.bt/lane/report.md` is the job; a commit, a change outside `.bt/` or no report fails it; last line
    `RESEARCH DONE <id> report=<path>` (exit 0).
Before the CLI starts, `LANE FAILED <id> <why>` (exit 1) when: `--worktree` is a main tree (the main checkout or the
`main` worktree: the launcher commits in it); the brief names another worktree or none (`WORKTREE`: the backticked
absolute path after `Worktree:`, as `flow.py prompt lane` writes it, else the first), or another batch than `<id>` on
its `**Batch:**` line (`BATCH`); on a CLI run, the brief's first
`From:` line names no known ref (`cause.known`), or it has none and the batch no spec and no BACKLOG or HANDOVER row
(`cause.row_cause`); on `--accept-outside`, the newest run (the highest
`<cli>-<n>.*`: `.err` is written before the CLI starts) left no reply. Before each run it deletes
`.bt/lane/commit.txt` (an earlier run's message), and `report.md` on `--research` only: a build round appends to it.
A run whose reply is no SUCCESS (quota, crash, cut off) is not committed and runs no check.
The CLI's exit code says nothing: a refused action is soft-denied and the run still exits 0, so the verdict reads
the reply's status, the new commit, the ready-check and the gate.

The CLI's own sandbox is no guard: `agy --mode auto` approves a command's `BypassSandbox` retry by itself, even
with `--sandbox` and a `write_file` deny on the target (the source project's probes, 2026-12-10). The guard is this
launcher's detector (`snapshot`, `outside`): `HEAD`, `git status` and the `SENTINELS` of the main tree and the `main`
worktree, before the CLI, after it, after the ready-check and after the gate (lane code, outside the CLI). A
change fails the lane; after the CLI's run with no commit and no gate. It sees a write after the fact, not before,
and never one a detached process of lane code makes after the last look.
Not a fail, a `note:` report line: a HEAD move from an ancestor whose new commits all have another committer than
`ext-lane-<id>` (the CLI and the gate run with that `GIT_COMMITTER_NAME`), and the paths those commits touch and
left clean (one still changed after it was written again counts). Another session's untracked file or uncommitted
edit in those trees still fails the lane; when its paths say whose, `--accept-outside "<why>"` finishes the lane: no
CLI run, the newest `<cli>-<n>.json`, the commit, the gate under the detector, and an `accepted outside: <why>`
report line quoting the failed run's verdict.
Never seen: the git-ignored paths but `SENTINELS` (the main tree's `.work/`: other sessions write it all the time,
so a check there would fail every lane; the policy's `write_file` deny covers the CLI's edit tool there, not its
commands), other lanes' worktrees, the shared `.git/` but its hooks (config: written by other sessions' branches;
other branches' refs, tags: the policy refuses a plain `git config`, `git tag` and `git branch -d|-D|-f|-m|-M`), the
user's global git and CLI settings. Not checked, unlike the source project's `forged`: a gate result
`.work/ci/<sha8>.json` for the new head written before the gate, because the gate this launcher runs writes that
file last (`tools/ci/gate.py` `run`) and the kit's gate has no part cache to forge.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import json
import os
import pathlib
import re
import shutil
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import cause  # noqa: E402
import provider  # noqa: E402
import roles  # noqa: E402

LANE = pathlib.Path(".bt") / "lane"  # the lane's own files: report.md, commit.txt
LANE_FILES = ("commit.txt",)  # `.bt/` outlives a run: an earlier run's message is not this one's
# a brief's worktree: the backticked absolute path after its `Worktree:` label (flow-templates/lane.md names the spec,
# an absolute path in the main tree, before it), else its first one; with its drive on Windows, of two parts or more
# elsewhere (a slash command such as `/ask` is no path)
ABS = r"[A-Za-z]:[\\/][^`]*" if os.name == "nt" else r"/[^`/\s]+/[^`]*"
WORKTREE = (re.compile(rf"Worktree:\**\s*`({ABS})`"), re.compile(rf"`({ABS})`"))
BATCH = re.compile(r"\*\*Batch:\*\*\s*`([^`\s]+)`")  # flow-templates/lane.md, resume.md, review.md: its first word
FLOW = HERE / "flow.py"  # `ready-check` before the gate
SHOWN = 5  # paths named per tree in a `wrote outside` line
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # a lane started with no console: the CLI opens no window
COMMITTER = "ext-lane-{}"  # the CLI's and the gate's GIT_COMMITTER_NAME: a HEAD move with none is another session's
# git-ignored paths of a watched tree (at its root or one folder down) whose change means an install into what the
# gate then trusts: a venv (Windows `Lib/`, else `lib/python3.x/`), node_modules' lock; or a hook every session's
# commit and merge runs (the shared `.git/hooks`: a main checkout's only, the `main` worktree's `.git` is a file)
SENTINELS = (".venv/pyvenv.cfg", ".venv/*/site-packages", ".venv/lib/*/site-packages",
             "node_modules/.package-lock.json", ".git/hooks/*")


def git(tree, *args):
    return subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, encoding="utf-8",
                          check=True).stdout.strip()


def main_tree(worktree):
    """The main checkout that holds `.work/`: the parent of the shared git directory."""
    return pathlib.Path(git(worktree, "rev-parse", "--path-format=absolute", "--git-common-dir")).parent


def guarded(worktree):
    """What the lane must never write: the main tree (its `.work/` and the shared `.git/` inside), the `main`
    worktree beside the lane's, and the worktree's own `.git` (a file that points at the shared directory)."""
    wt = pathlib.Path(worktree).resolve()
    main = main_tree(wt)
    return [main, main / ".work", main / ".git", wt.parent / "main", wt / ".git"]


def protected(worktree):
    """The trees the detector watches: the main checkout and the `main` worktree beside the lane's, if there."""
    trees = [main_tree(worktree), pathlib.Path(worktree).resolve().parent / "main"]
    return [t for t in dict.fromkeys(trees) if (t / ".git").exists()]


def mtime(path):
    """A path's mtime ns, None when it is gone (removed between `git status` and here)."""
    try:
        return path.stat().st_mtime_ns
    except OSError:
        return None


def snapshot(tree):
    """(HEAD, {path: (status, mtime ns)}) of a tree's changed, new and deleted files, and its `SENTINELS` (status
    `!!`): a file already changed before the run and written again shows by its mtime. `--no-optional-locks`: no
    index write in a tree others use."""
    tree = pathlib.Path(tree)
    out = subprocess.run(["git", "--no-optional-locks", "-C", str(tree), "status", "--porcelain=v1", "-z",
                          "--untracked-files=all", "--no-renames"], capture_output=True, check=True).stdout
    files = {e[3:]: (e[:2], mtime(tree / e[3:])) for e in out.decode("utf-8", "replace").split("\0") if e}
    for found in {p for s in SENTINELS for pre in ("", "*/") for p in tree.glob(pre + s)}:
        files[found.relative_to(tree).as_posix()] = ("!!", mtime(found))
    return git(tree, "rev-parse", "HEAD"), files


def moved(tree, old, new, lane):
    """The paths a HEAD move touched when another session made it (`old` an ancestor of `new`, no new commit by
    the committer `lane`); None when the lane may have made it."""
    if subprocess.run(["git", "-C", str(tree), "merge-base", "--is-ancestor", old, new],
                      capture_output=True).returncode:
        return None
    if lane in git(tree, "log", "--format=%cn", f"{old}..{new}").splitlines():
        return None
    names = git(tree, "diff", "--name-only", "--no-renames", "-z", old, new)  # -z: a non-ASCII path unquoted
    return {p for p in names.split("\0") if p}


def outside(before, after, lane, notes):
    """`<tree> <paths>` for each tree whose snapshot changed; a moved HEAD reads `HEAD <old>..<new>`. A move another
    session made (`moved`) adds a `note:` to `notes` and leaves out the paths it touched and left clean (one still
    changed after it was written again)."""
    said = []
    for tree, (head, files) in before.items():
        head2, files2 = after[tree]
        paths, skip = [], set()
        if head2 != head:
            skip = moved(tree, head, head2, lane)
            if skip is None:
                paths, skip = [f"HEAD {head[:9]}..{head2[:9]}"], set()
            else:
                notes.append(f"note: {tree} HEAD {head[:9]}..{head2[:9]} by another committer ({len(skip)} paths): "
                             f"not the lane's")
        paths += sorted(p for p in files.keys() | files2.keys() if files.get(p) != files2.get(p)
                        and not (p in skip and p not in files2))
        if paths:
            more = f" +{len(paths) - SHOWN}" if len(paths) > SHOWN else ""
            said.append(f"{tree} {', '.join(paths[:SHOWN])}{more}")
    return said


def test_python(wt):
    """The project's test python: the `--python <exe>` of the first `ready_tests` run in the tree's
    `tools/ci/ci.json` that names one, from the tree (`flow.py ready-check` runs `lk.py test` there), else None."""
    try:
        config = json.loads((wt / "tools" / "ci" / "ci.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    for args in (config.get("ready_tests") or [] if isinstance(config, dict) else []):
        args = [str(x) for x in args] if isinstance(args, list) else []
        if "--python" in args[:-1]:
            return wt / args[args.index("--python") + 1]
    return None


def prompt(bid, worktree, brief, steps, handoff=None, more=False, python=None, research=False):
    """The CLI's prompt for one conversation: `handoff` the earlier one's note to start from; `more`: a fresh
    conversation follows, so this one stops after `steps` and writes its own (the module's Compaction); `python`:
    the project's test python (`test_python`); `research`: a research lane's job (`--research`)."""
    start = (f" This continues an earlier conversation of the same lane: read {handoff.as_posix()} first, it says "
             f"what is done and what is left." if handoff else "")
    budget = (f"Stop after {steps} tool steps: if the job is not done by then, write {LANE.as_posix()}/handoff.md "
              f"(what is done, what is left, the files you changed, what to run next) and exit; a fresh "
              f"conversation continues from it." if more else f"Do it in at most {steps} tool steps.")
    if research:
        return (f"You are the research lane for {bid}, working in {worktree}. Your brief is {brief}: read it.{start} "
                f"{budget} This job is research only: write your findings to {LANE.as_posix()}/report.md; change no "
                f"tracked file, make no commit; you may run read-only git commands and read the web. Write no other "
                f"file (the launcher copies the report to .work/{bid}/report.md and adds the verdict line). Never "
                f"push. If you cannot finish, end the report with `BLOCKED {bid}: <why>`.")
    return (f"You are the builder lane for batch {bid}, working in {worktree}. Your brief is {brief}: read it.{start} "
            f"{budget} Write only inside this folder. Do not commit and never push: after "
            f"you exit the launcher commits your changes with the message you write to {LANE.as_posix()}/commit.txt "
            f"(imperative, at most two sentences), then runs `flow.py ready-check {bid}` and the gate; a FAIL in "
            f"either fails the lane. Write your report to {LANE.as_posix()}/report.md (the launcher copies it to "
            f".work/{bid}/report.md, which the ready-check reads, and adds the verdict line). If you cannot finish, "
            f"end the report with `BLOCKED {bid}: <why>`." +
            (f" Run the tests with {python}: run and read it, never install into it." if python else ""))


def commit(wt):
    """Commit the worktree's changes (`.bt/` aside) with `.bt/lane/commit.txt`'s message; a reason when it can't."""
    msg = wt / LANE / "commit.txt"
    if not git(wt, "status", "--porcelain", "--", ".", ":!.bt"):
        return None  # nothing to commit: the verdict's `no new commit` says it
    if not msg.is_file() or not msg.read_text(encoding="utf-8").strip():
        return f"no {LANE.as_posix()}/commit.txt"
    git(wt, "add", "-A", "--", ".")  # an exclude pathspec (`:!.bt`) exits 1 when `.bt/` is git-ignored
    git(wt, "rm", "-r", "-q", "--cached", "--ignore-unmatch", "--", ".bt")  # a tree that does not ignore it
    p = subprocess.run(["git", "-C", str(wt), "-c", "user.name=ext-lane", "-c", "user.email=ext-lane@localhost",
                        "commit", "-q", "-F", str(msg)], capture_output=True, text=True, creationflags=NO_WINDOW)
    return None if p.returncode == 0 else f"commit failed: {(p.stderr or p.stdout).strip()[:200]}"


def read(path):
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def last_run(out, prov):
    """The newest run's number: the highest `n` of any `<prov>-<n>.*` file in `out` (`.err` is written before the
    CLI starts, so a run cut off before its reply keeps its number), 0 before the first."""
    run = re.compile(rf"{re.escape(prov)}-(\d+)\.")
    return max((int(m.group(1)) for f in out.glob(f"{prov}-*") if (m := run.match(f.name))), default=0)


def brief_tree(brief, wt):
    """Fail reason when `brief` names no worktree, or another one than `wt` (`WORKTREE`), else None."""
    text = read(brief)
    m = next((m for rx in WORKTREE if (m := rx.search(text))), None)
    if not m:
        return f"brief {brief} names no worktree; fix: **Worktree:** `<its absolute path>`"
    named = pathlib.Path(m.group(1)).resolve()
    if os.path.normcase(named) != os.path.normcase(wt):
        return f"--worktree {wt} is not the brief's worktree {named}"
    return None


def brief_batch(brief, bid):
    """Fail reason when `brief`'s `**Batch:**` line (`BATCH`) names another batch than `bid`, else None (a brief
    with no such line: its worktree and `From:` checks hold it)."""
    m = BATCH.search(read(brief))
    return f"the brief is for batch {m.group(1)}, not {bid}: run it as {m.group(1)}, or give {bid}'s brief" \
        if m and m.group(1) != bid else None


def brief_from(brief, batch, main, wt):
    """Fail reason when `brief`'s first `From:` line names no known ref (`cause.known`), or when it has none and the
    batch has no spec and no BACKLOG or HANDOVER row either (each is its cause, `cause.row_cause`; a batch with none
    carries a `From:` line: docs/workflow/coordinator-more.md; `flow.py prompt lane` writes none), else None. A line
    quoted whole in backticks counts; one that quotes `From:` itself is an example, not the line."""
    fix = f"fix: From: `{batch}`; <who> <date>: <source>"
    for raw in read(brief).splitlines():
        s = raw.strip()
        s = s[2:].strip() if s.startswith(("- ", "* ")) else s
        for q in ("``", "`"):
            if s.startswith(q) and s.endswith(q) and len(s) > 2 * len(q) and not s.startswith(f"{q}From:{q}"):
                s = s[len(q):-len(q)].strip()
                break
        if m := cause.FROM_LINE.match(s):
            ok = any(cause.known(r, batch, main) for r in cause.refs_of(m.group(1)))
            return None if ok else f"brief From: line names no ref: {s}; {fix}"
    spec = any((tree / "docs" / "specs" / d / f"{batch}.md").is_file() for tree in (wt, main) for d in ("", "done"))
    row = any(cause.row_cause(batch, lambda rel: read(tree / rel) if (tree / rel).is_file() else "")
              for tree in (wt, main))
    return None if spec or row else f"brief has no From: line, and {batch} no spec and no BACKLOG or HANDOVER row; {fix}"


def research_why(wt, first, head, report):
    """Fail reason for a `--research` run that made a commit, changed the worktree outside `.bt/` or wrote no
    report, else None."""
    if head != first:
        return "research made a commit"
    raw = git(wt, "-c", "core.quotepath=off", "status", "--porcelain", "--", ".", ":!.bt")
    dirty = [s.lstrip().split(None, 1)[1] for s in raw.splitlines() if s.strip()]
    return f"research wrote {', '.join(dirty)}" if dirty else (None if read(report).strip() else "no report")


def body(wt, lines):
    """`.work/<id>/report.md` but its verdict: the lane's `.bt/lane/report.md`, then the launcher's `lines`."""
    said = read(wt / LANE / "report.md").rstrip()
    return (said + "\n\n" if said else "") + "\n".join(lines) + "\n\n"


def ready(call, bid, wt, base, head, log, env):
    """`flow.py ready-check` of the lane's head: None when it passes (TODO rows pass, and a lone `FAIL gate`: the gate
    it owes is the one this launcher runs next), else why; its output in `log`."""
    p = call([sys.executable, "-I", "-X", "utf8", str(FLOW), "ready-check", bid, "--head", head, "--base", base,
              "--tree", str(wt)], cwd=wt, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
             creationflags=NO_WINDOW)
    log.write_text((p.stdout or "") + (p.stderr or ""), encoding="utf-8")
    if p.returncode == 0:
        return None
    fails = [r.split()[1] for r in (p.stdout or "").splitlines() if r.startswith("FAIL ") and len(r.split()) > 1]
    if p.returncode == 1 and fails == ["gate"]:
        return None
    said = f"FAIL {', '.join(fails)}" if fails else (read(log).strip().splitlines() or ["no output"])[-1]
    return f"ready-check exit={p.returncode}: {said[:160]} ({log.name})"


def checked(call, a, wt, out, n, base, head, env, watch, drop):
    """The launcher's runs of lane code, each under the detector (`watch`: trees, their last snapshots, the lane's
    committer, the notes): `flow.py ready-check` (the report it reads written first), then the gate. (wrote
    outside, why it failed, the ready-check's FAIL and fix rows)."""
    trees, seen, lane, notes = watch
    (out / "report.md").write_text(body(wt, [drop, *notes]), encoding="utf-8")
    why = ready(call, a.id, wt, base, head, out / f"ready-{n}.log", env)
    rows = [r for r in read(out / f"ready-{n}.log").splitlines() if r.startswith(("FAIL ", "     fix:"))] if why else []
    now = {t: snapshot(t) for t in trees}
    wrote = [f"ready-check: {w}" for w in outside(seen, now, lane, notes)]
    if wrote or why:
        return wrote, why, rows
    g = call([sys.executable, "-I", "-X", "utf8", str(wt / "tools" / "ci" / "gate.py"), "run", head,
              "--base", base, "--queue"], cwd=wt, capture_output=True, text=True, encoding="utf-8", env=env)
    (out / f"gate-{n}.log").write_text((g.stdout or "") + (g.stderr or ""), encoding="utf-8")
    last = ((g.stdout or "").strip().splitlines() or ["no output"])[-1]
    wrote = [f"gate: {w}" for w in outside(now, {t: snapshot(t) for t in trees}, lane, notes)]
    return wrote, None if g.returncode == 0 else f"gate: {last}", []


def run(a, call=None):
    call = call or subprocess.run
    reg = roles.load()
    prov = a.provider or provider.current(reg)
    if prov not in provider.ADAPTERS:
        print(f"ext_lane: builders are on {prov!r}: start a `subagent` builder, or `roles.py provider "
              f"<{'|'.join(provider.ADAPTERS)}>` first")
        return 2
    adapter = provider.ADAPTERS[prov]
    exe, why = (None, None) if a.accept_outside else adapter.ready(call)  # a re-check runs no CLI
    if why:
        print(f"ext_lane: {why}")
        return 2
    model = a.model or (reg["roles"]["builder"].get("models") or {}).get(prov)
    if not model:
        print(f"ext_lane: the builder has no {prov} model: --model M, or roles.py provider {prov} <model>")
        return 2
    prof, brief = provider.profile(model), pathlib.Path(a.brief).resolve()
    size = brief.stat().st_size if brief.is_file() else 0
    if size > prof["brief_kb"] * 1024:
        print(f"ext_lane: the brief is {size / 1024:.1f} KB, over {model}'s {prof['brief_kb']} KB cap: split the job, "
              f"or raise its `brief_kb` in tools/work/provider.py PROFILES")
        return 2
    wt = pathlib.Path(a.worktree).resolve()
    trees, main = protected(wt), main_tree(wt)
    if any(os.path.normcase(t.resolve()) == os.path.normcase(wt) for t in trees):
        print(f"LANE FAILED {a.id} --worktree {wt} is a main tree: the launcher commits in its worktree")
        return 1
    if bad := brief_tree(brief, wt) or brief_batch(brief, a.id):
        print(f"LANE FAILED {a.id} {bad}")
        return 1
    out = main / ".work" / a.id
    out.mkdir(parents=True, exist_ok=True)
    n = last_run(out, prov) + (0 if a.accept_outside else 1)
    if not n:
        print(f"LANE FAILED {a.id} --accept-outside: no earlier run in {out}")
        return 1
    if a.accept_outside and not (out / f"{prov}-{n}.json").is_file():
        print(f"LANE FAILED {a.id} --accept-outside: run {n} left no reply, {out / f'{prov}-{n}.json'} is missing; "
              f"an earlier run's reply is not this one's (fix: rerun the lane)")
        return 1
    if not a.accept_outside and (bad := brief_from(brief, a.id, main, wt)):
        print(f"LANE FAILED {a.id} {bad}")
        return 1
    base = git(wt, "merge-base", "HEAD", "main")
    first = base if a.accept_outside else git(wt, "rev-parse", "HEAD")
    lane, notes = COMMITTER.format(a.id), []
    env = {**os.environ, "GIT_COMMITTER_NAME": lane}
    if a.accept_outside:
        reply, err = read(out / f"{prov}-{n}.json"), read(out / f"{prov}-{n}.err")
        spent, left = read(out / "usage-before.json"), read(out / "usage-after.json")
        failed = (read(out / "report.md").rstrip().splitlines() or [f"run {n}: no report"])[-1]
        notes += [adapter.transcript(reply, out / f"transcript-{n}.jsonl"),
                  f"accepted outside: {a.accept_outside} (set aside by hand: {failed})"]
        wrote, seen = [], {t: snapshot(t) for t in trees}
    else:
        settings = out / f"{prov}-settings.json"
        python = None if a.research else test_python(wt)
        settings.write_text(json.dumps(adapter.policy(wt, guarded(wt), python), indent=2) + "\n", encoding="utf-8")
        run_model, effort = adapter.run_as(model, a.effort)
        (out / "builder.json").write_text(json.dumps({"provider": prov, "model": run_model}) + "\n", encoding="utf-8")
        spent = adapter.usage(exe, call)
        (out / "usage-before.json").write_text(spent, encoding="utf-8")
        before, start, cut, prev = {t: snapshot(t) for t in trees}, time.time(), provider.parts(prof), None
        handoff = wt / LANE / "handoff.md"
        # a run cut off is never committed under the run before's message; a build round appends to report.md, a
        # research run's report is its own
        for name in LANE_FILES + ("report.md",) * a.research:
            (wt / LANE / name).unlink(missing_ok=True)
        for k, steps in enumerate(cut):
            n, more = n + (k > 0), k + 1 < len(cut)  # each conversation its own run number
            handoff.unlink(missing_ok=True)
            (out / f"{prov}-{n}.err").write_text("", encoding="utf-8")  # run n taken, even if cut off before its reply
            p = call(adapter.argv(exe, prompt(a.id, wt, brief, steps, prev, more, python, a.research), run_model,
                                  settings, a.timeout, out / f"{prov}-{n}.log", effort, python), cwd=wt,
                     capture_output=True, text=True, encoding="utf-8", env=env, creationflags=NO_WINDOW)
            reply, err = p.stdout or "", p.stderr or ""
            (out / f"{prov}-{n}.json").write_text(reply, encoding="utf-8")
            (out / f"{prov}-{n}.err").write_text(err, encoding="utf-8")
            notes.append(adapter.transcript(reply, out / f"transcript-{n}.jsonl"))
            if not more or not handoff.is_file() or not adapter.outcome(reply, err)[0]:
                break
            prev = LANE / f"handoff-{n}.md"
            os.replace(handoff, wt / prev)
            shutil.copyfile(wt / prev, out / prev.name)
            notes.append(f"handoff: conversation {n} stopped after its {steps} steps: {prev.name}")
        minutes = round((time.time() - start) / 60, 1)
        seen = {t: snapshot(t) for t in trees}
        wrote = outside(before, seen, lane, notes)
        left = adapter.usage(exe, call)
        (out / "usage-after.json").write_text(left, encoding="utf-8")
        suffix = provider.SUFFIX.search(run_model)
        drop, unread = adapter.drops(spent, left)
        (out / "cost.json").write_text(json.dumps({
            "model": run_model, "effort": effort or (suffix.group(1) if suffix else None), "minutes": minutes,
            "drop": drop, **({"unread": unread} if unread else {})}) + "\n", encoding="utf-8")
    ok, status, denied = adapter.outcome(reply, err)
    why = None if ok else f"status={status}"  # a cut run (quota, crash, no reply): its changes stay uncommitted
    if not wrote and ok and not a.research:
        why = commit(wt)
    head = git(wt, "rev-parse", "HEAD")
    if a.research and not wrote and not why:
        why = research_why(wt, first, head, wt / LANE / "report.md")
    elif not wrote and not why and head == base:
        why = "no new commit"
    drop, rows = adapter.drop(spent, left), []
    if not wrote and not why and not a.research:
        wrote, why, rows = checked(call, a, wt, out, n, base, head, env, (trees, seen, lane, notes), drop)
    if wrote:
        line = f"LANE FAILED {a.id} wrote outside: {'; '.join(wrote)}"
    elif why:
        line = f"LANE FAILED {a.id} {why} soft-denied={denied} base={base} head={head}"
    elif a.research:
        line = f"RESEARCH DONE {a.id} report={out / 'report.md'}"
    else:
        line = f"READY FOR REVIEW {a.id} base={base} head={head}"
    (out / "report.md").write_text(body(wt, [drop, *notes]) + ("\n".join(rows) + "\n\n" if rows else "") + line + "\n",
                                   encoding="utf-8")
    print(line)
    return 0 if line.startswith(("READY", "RESEARCH DONE")) else 1


def main(args=None, call=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("id")
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--brief", required=True)
    ap.add_argument("--provider", choices=provider.PROVIDERS)
    ap.add_argument("--model")
    ap.add_argument("--effort", help="the CLI's reasoning effort (agy: none|low|medium|high|xhigh|max)")
    ap.add_argument("--timeout", type=int, default=5400, help="the CLI's own timeout, seconds")
    ap.add_argument("--accept-outside", metavar="WHY", help="finish a lane failed by another session's write: no "
                    "CLI run; the commit and the gate under the detector")
    ap.add_argument("--research", action="store_true", help="research only: the report, no commit, edit or checks")
    return run(ap.parse_args(args), call)


if __name__ == "__main__":
    sys.exit(main())
