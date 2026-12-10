#!/usr/bin/env python3
"""Start a builder lane on another provider's own CLI (`roles.py provider <name>`): the CLI does the whole job
headless in the batch's worktree, under its adapter's policy (tools/work/provider.py): no push, no commit, no write
to the worktree's `.git`, the shared git directory, the main tree (`.work/` included) or the `main` worktree.
When the CLI exits, this launcher, outside the agent, commits the lane's changes and runs the gate.

python3 -I -X utf8 tools/work/ext_lane.py <id> --worktree <dir> --brief <file> [--provider P] [--model M]
    [--effort E] [--timeout S] from a background shell. --provider defaults to roles.json's `provider`; --model to
    the builder's model for it; --effort to the model's profile (`provider.PROFILES`), whose step budget the prompt
    names and whose brief cap refuses a bigger brief (exit 2, naming the fix).
    Under the main tree's `.work/<id>/` it writes `<cli>-settings.json` (the policy), `builder.json` (the digest's
    tag: provider and model), `<cli>-<n>.json` and `<cli>-<n>.err` (the CLI's reply and stderr),
    `transcript-<n>.jsonl` (the CLI's per-step transcript, for the review), `usage-before.json` and
    `usage-after.json`, `cost.json` (the model, effort, minutes and the drop per bucket, to calibrate the
    profile), `gate-<n>.log` and `report.md` (the worktree's `.bt/lane/report.md`, the one place the lane
    writes it, plus the usage drop per bucket and the verdict).
    Last line: `READY FOR REVIEW <id> base=<sha> head=<sha>` (the CLI succeeded, a new commit, the gate passed), or
    `LANE FAILED <id> <why> soft-denied=<n> base=<sha> head=<sha>` (exit 1), or `LANE FAILED <id> wrote outside:
    <tree> <paths>`. The CLI missing or signed out, or the provider `opencode` (a `subagent` builder): exit 2, one
    line naming the fix.
The CLI's exit code says nothing: a refused action is soft-denied and the run still exits 0, so the verdict reads
the reply's status, the new commit and the gate.

The CLI's own sandbox is no guard: `agy --mode auto` approves a command's `BypassSandbox` retry by itself, even
with `--sandbox` and a `write_file` deny on the target (EnIde's probes, 2026-12-10). The guard is this launcher's
detector: `HEAD` and `git status` of the main tree and the `main` worktree before and after the CLI; any change
fails the lane. Its limits: it sees a write after the fact; it misses git-ignored paths; another session's commit or
edit in those trees during the run fails the lane too (read the paths before blaming the lane).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import json
import pathlib
import shutil
import subprocess
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import provider  # noqa: E402
import roles  # noqa: E402

LANE = pathlib.Path(".bt") / "lane"  # the lane's own files: report.md, commit.txt
SHOWN = 5  # paths named per tree in a `wrote outside` line


def git(tree, *args):
    return subprocess.run(["git", "-C", str(tree), *args], capture_output=True, text=True, check=True).stdout.strip()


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


def snapshot(tree):
    """(HEAD, {path: (status, mtime ns)}) of a tree's changed, new and deleted files: a file already changed before
    the run and written again shows by its mtime. `--no-optional-locks`: no index write in a tree others use."""
    out = subprocess.run(["git", "--no-optional-locks", "-C", str(tree), "status", "--porcelain=v1", "-z",
                          "--untracked-files=all", "--no-renames"], capture_output=True, check=True).stdout
    files = {}
    for entry in out.decode("utf-8", "replace").split("\0"):
        if entry:
            p = pathlib.Path(tree) / entry[3:]
            files[entry[3:]] = (entry[:2], p.stat().st_mtime_ns if p.exists() else None)
    return git(tree, "rev-parse", "HEAD"), files


def outside(before, after):
    """`<tree> <paths>` for each tree whose snapshot changed; a moved HEAD reads `HEAD <old>..<new>`."""
    said = []
    for tree, (head, files) in before.items():
        head2, files2 = after[tree]
        paths = ([f"HEAD {head[:9]}..{head2[:9]}"] if head2 != head else []) + \
            sorted(p for p in files.keys() | files2.keys() if files.get(p) != files2.get(p))
        if paths:
            more = f" +{len(paths) - SHOWN}" if len(paths) > SHOWN else ""
            said.append(f"{tree} {', '.join(paths[:SHOWN])}{more}")
    return said


def prompt(bid, worktree, brief, steps):
    return (f"You are the builder lane for batch {bid}, working in {worktree}. Your brief is {brief}: read it and do "
            f"it in at most {steps} tool steps. Write only inside this folder. Do not commit and never push: after you exit the launcher commits "
            f"your changes with the message you write to {LANE.as_posix()}/commit.txt (imperative, at most two "
            f"sentences), then runs the gate; a red gate fails the lane. Write your report to "
            f"{LANE.as_posix()}/report.md (the launcher copies it to .work/{bid}/report.md and adds the verdict "
            f"line). If you cannot finish, end the report with `BLOCKED {bid}: <why>`.")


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
                        "commit", "-q", "-F", str(msg)], capture_output=True, text=True)
    return None if p.returncode == 0 else f"commit failed: {(p.stderr or p.stdout).strip()[:200]}"


def run(a, call=None):
    call = call or subprocess.run
    reg = roles.load()
    prov = a.provider or provider.current(reg)
    if prov not in provider.ADAPTERS:
        print(f"ext_lane: builders are on {prov!r}: start a `subagent` builder, or `roles.py provider "
              f"<{'|'.join(provider.ADAPTERS)}>` first")
        return 2
    adapter = provider.ADAPTERS[prov]
    exe, why = adapter.ready(call)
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
    out = main_tree(wt) / ".work" / a.id
    out.mkdir(parents=True, exist_ok=True)
    settings = out / f"{prov}-settings.json"
    settings.write_text(json.dumps(adapter.policy(wt, guarded(wt)), indent=2) + "\n", encoding="utf-8")
    (out / "builder.json").write_text(json.dumps({"provider": prov, "model": model}) + "\n", encoding="utf-8")
    n = len(list(out.glob(f"{prov}-[0-9]*.json"))) + 1
    base = git(wt, "merge-base", "HEAD", "main")
    trees = protected(wt)
    spent = adapter.usage(exe, call)
    (out / "usage-before.json").write_text(spent, encoding="utf-8")
    before, effort, start = {t: snapshot(t) for t in trees}, a.effort or adapter.effort(model), time.time()
    p = call(adapter.argv(exe, prompt(a.id, wt, brief, prof["steps"]), model, settings, a.timeout,
                          out / f"{prov}-{n}.log", effort), cwd=wt, capture_output=True, text=True, encoding="utf-8")
    minutes = round((time.time() - start) / 60, 1)
    wrote = outside(before, {t: snapshot(t) for t in trees})
    (out / f"{prov}-{n}.json").write_text(p.stdout or "", encoding="utf-8")
    (out / f"{prov}-{n}.err").write_text(p.stderr or "", encoding="utf-8")
    adapter.transcript(p.stdout or "", out / f"transcript-{n}.jsonl")
    left = adapter.usage(exe, call)
    (out / "usage-after.json").write_text(left, encoding="utf-8")
    a0, a1 = adapter.buckets(spent), adapter.buckets(left)
    (out / "cost.json").write_text(json.dumps({"model": model, "effort": effort, "minutes": minutes, "drop": {
        k: round(100 * (a0[k] - a1[k]), 1) for k in a0 if k in a1}}) + "\n", encoding="utf-8")
    ok, status, denied = adapter.outcome(p.stdout or "", p.stderr or "")
    why = None if ok else f"status={status}"
    if not wrote and ok:
        why = commit(wt)
    head = git(wt, "rev-parse", "HEAD")
    if not wrote and not why and head == base:
        why = "no new commit"
    if not wrote and not why:
        g = call([sys.executable, "-I", "-X", "utf8", str(wt / "tools" / "ci" / "gate.py"), "run", head,
                  "--base", base, "--queue"], cwd=wt, capture_output=True, text=True, encoding="utf-8")
        (out / f"gate-{n}.log").write_text((g.stdout or "") + (g.stderr or ""), encoding="utf-8")
        last = ((g.stdout or "").strip().splitlines() or ["no output"])[-1]
        why = None if g.returncode == 0 else f"gate: {last}"
    if wrote:
        line = f"LANE FAILED {a.id} wrote outside: {'; '.join(wrote)}"
    elif why:
        line = f"LANE FAILED {a.id} {why} soft-denied={denied} base={base} head={head}"
    else:
        line = f"READY FOR REVIEW {a.id} base={base} head={head}"
    report = wt / LANE / "report.md"
    said = report.read_text(encoding="utf-8", errors="replace").rstrip() + "\n\n" if report.is_file() else ""
    (out / "report.md").write_text(said + adapter.drop(spent, left) + "\n\n" + line + "\n", encoding="utf-8")
    print(line)
    return 0 if line.startswith("READY") else 1


def main(args=None, call=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("id")
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--brief", required=True)
    ap.add_argument("--provider", choices=provider.PROVIDERS)
    ap.add_argument("--model")
    ap.add_argument("--effort", help="the CLI's reasoning effort (agy: none|low|medium|high|xhigh|max)")
    ap.add_argument("--timeout", type=int, default=5400, help="the CLI's own timeout, seconds")
    return run(ap.parse_args(args), call)


if __name__ == "__main__":
    sys.exit(main())
