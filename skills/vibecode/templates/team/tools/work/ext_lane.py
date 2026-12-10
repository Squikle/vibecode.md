#!/usr/bin/env python3
"""Start a builder lane on another provider's own CLI (`roles.py provider <name>`): the CLI does the whole job
headless in the batch's worktree, under its adapter's policy (tools/work/provider.py): no push, no commit, no write
to the worktree's `.git`, the shared git directory, the main tree (`.work/` included) or the `main` worktree.
When the CLI exits, this launcher, outside the agent, commits the lane's changes and runs the gate.

python3 -I -X utf8 tools/work/ext_lane.py <id> --worktree <dir> --brief <file> [--provider P] [--model M] [--timeout S]
    from a background shell. --provider defaults to roles.json's `provider`; --model to the builder's model for it.
    Under the main tree's `.work/<id>/` it writes `<cli>-settings.json` (the policy), `builder.json` (the digest's
    tag: provider and model), `<cli>-<n>.json` and `<cli>-<n>.err` (the CLI's reply and stderr), `report.md`
    (copied from the worktree's `.bt/lane/report.md`, the one place the lane writes it) and `gate-<n>.log`.
    Last line: `READY FOR REVIEW <id> base=<sha> head=<sha>` (the CLI succeeded, a new commit, the gate passed), or
    `LANE FAILED <id> <why> soft-denied=<n> base=<sha> head=<sha>` (exit 1). The CLI missing or signed out, or the
    provider `opencode` (a `subagent` builder): exit 2, one line naming the fix.
The CLI's exit code says nothing: a refused action is soft-denied and the run still exits 0, so the verdict reads
the reply's status, the new commit and the gate.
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

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import provider  # noqa: E402
import roles  # noqa: E402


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


def prompt(bid, worktree, brief):
    return (f"You are the builder lane for batch {bid}, working in {worktree}. Your brief is {brief}: read it and do "
            f"it, but never run git commit or git push: when you exit, the launcher commits your changes and runs "
            f"the gate. Write your report to .bt/lane/report.md in this folder (the launcher copies it to "
            f".work/{bid}/report.md). End with `DONE {bid}`, or `BLOCKED {bid}: <why>`.")


def commit(wt, bid, report):
    """Stage everything but `.bt/` and commit it as the lane; True when a commit was made."""
    git(wt, "add", "-A", "--", ".", ":!.bt")
    if not git(wt, "diff", "--cached", "--name-only"):
        return False
    title = next((ln.strip("# ").strip() for ln in report.splitlines() if ln.strip()), "") if report else ""
    git(wt, "-c", "user.name=ext-lane", "-c", "user.email=ext-lane@localhost", "commit", "-q", "-m",
        f"{bid}: {title or 'the lane work'}"[:200])
    return True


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
    wt = pathlib.Path(a.worktree).resolve()
    out = main_tree(wt) / ".work" / a.id
    out.mkdir(parents=True, exist_ok=True)
    settings = out / f"{prov}-settings.json"
    settings.write_text(json.dumps(adapter.policy(wt, guarded(wt)), indent=2) + "\n", encoding="utf-8")
    (out / "builder.json").write_text(json.dumps({"provider": prov, "model": model}) + "\n", encoding="utf-8")
    n = len(list(out.glob(f"{prov}-[0-9]*.json"))) + 1
    base = git(wt, "merge-base", "HEAD", "main")
    p = call(adapter.argv(exe, prompt(a.id, wt, pathlib.Path(a.brief).resolve()), model, settings, a.timeout,
                          out / f"{prov}-{n}.log"), cwd=wt, capture_output=True, text=True, encoding="utf-8")
    (out / f"{prov}-{n}.json").write_text(p.stdout or "", encoding="utf-8")
    (out / f"{prov}-{n}.err").write_text(p.stderr or "", encoding="utf-8")
    report = wt / ".bt" / "lane" / "report.md"
    text = report.read_text(encoding="utf-8", errors="replace") if report.is_file() else ""
    if text:
        shutil.copyfile(report, out / "report.md")
    ok, status, denied = adapter.outcome(p.stdout or "", p.stderr or "")
    why = None if ok else f"status={status}"
    if ok:
        commit(wt, a.id, text)
    head = git(wt, "rev-parse", "HEAD")
    if not why and head == base:
        why = "no new commit"
    if not why:
        g = call([sys.executable, "-I", "-X", "utf8", str(wt / "tools" / "ci" / "gate.py"), "run", head,
                  "--base", base, "--queue"], cwd=wt, capture_output=True, text=True, encoding="utf-8")
        (out / f"gate-{n}.log").write_text((g.stdout or "") + (g.stderr or ""), encoding="utf-8")
        last = ((g.stdout or "").strip().splitlines() or ["no output"])[-1]
        why = None if g.returncode == 0 else f"gate: {last}"
    line = (f"READY FOR REVIEW {a.id} base={base} head={head}" if not why
            else f"LANE FAILED {a.id} {why} soft-denied={denied} base={base} head={head}")
    print(line)
    return 0 if not why else 1


def main(args=None, call=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("id")
    ap.add_argument("--worktree", required=True)
    ap.add_argument("--brief", required=True)
    ap.add_argument("--provider", choices=provider.PROVIDERS)
    ap.add_argument("--model")
    ap.add_argument("--timeout", type=int, default=5400, help="the CLI's own timeout, seconds")
    return run(ap.parse_args(args), call)


if __name__ == "__main__":
    sys.exit(main())
