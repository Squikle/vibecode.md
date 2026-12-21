"""`gate.py mutate [sha] [--base <rev>]`: the project's mutation tool on the diff's files, opt-in and advisory: a test
that passes whatever the code does is the cheat a green gate cannot see. `tools/ci/ci.json`
`"mutate": {"cmd": "<tool> {files}", "paths": ["src/*.py"], "timeout": 20}`: `{files}` is the changed files that match
`paths`, quoted (no `{files}`: they go after the command); `timeout` in minutes, as a part's. An empty `cmd` (the
default) is off. It runs in the caller's tree, which must be at `sha` (a mutation tool edits and restores the files
it tests), writes `.work/ci/<sha8>.mutate.log` and prints one line with the tool's exit. Never part of a gate's
verdict, its result file or `integrate.py`'s checks: a reviewer reads the survivors in the log."""
from __future__ import annotations

import shlex
import subprocess
import time
from pathlib import Path

import gate_core as core

DEFAULT = {"cmd": "", "paths": ["*"], "timeout": 20}
OFF = "MUTATE off: no `mutate.cmd` in tools/ci/ci.json (tools/ci/README.md, \"Mutation\")"
EXIT_ELSEWHERE = 2  # the tree is at another commit: nothing ran


def quoted(files: list[str]) -> str:
    return subprocess.list2cmdline(files) if core.WINDOWS else " ".join(shlex.quote(f) for f in files)


def mutate(config: dict, sha: str, base: str, tree: Path | None = None) -> tuple[str, int]:
    """(the line, the exit: the tool's, 0 when off or nothing to run, `EXIT_ELSEWHERE`)."""
    spec = {**DEFAULT, **(config.get("mutate") or {})}
    if not str(spec["cmd"]).strip():
        return OFF, 0
    s8 = sha[:8]
    top = Path(core.git("rev-parse", "--show-toplevel", cwd=tree or core.caller()))
    at = core.git("rev-parse", "HEAD", cwd=top)
    if at != sha:
        return f"MUTATE {s8} refused: {top} is at {at[:8]}, not {s8}: run it from that commit's tree", EXIT_ELSEWHERE
    files = [f for f in core.changed_files(sha, core.merge_base(sha, base, cwd=top), cwd=top)
             if core.matches(f, spec["paths"]) and (top / f).is_file()]
    if not files:
        return f"MUTATE {s8} nothing to run: no file of the diff matches `mutate.paths`", 0
    cmd = spec["cmd"]
    cmd = cmd.replace("{files}", quoted(files)) if "{files}" in cmd else f"{cmd} {quoted(files)}"
    log = core.out_dir(config) / f"{s8}.mutate.log"
    log.parent.mkdir(parents=True, exist_ok=True)
    start = time.monotonic()
    done = core.run(cmd, cwd=top, shell=True, timeout=spec["timeout"] * 60, log=log)
    took = round(time.monotonic() - start)
    said = "timed out" if done.returncode == -9 else f"exit {done.returncode}"
    return (f"MUTATE {s8} {said} on {len(files)} file(s) in {took}s (log {log}): advisory, never part of the gate's "
            "verdict", 1 if done.returncode == -9 else done.returncode)
