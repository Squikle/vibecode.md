#!/usr/bin/env python3
"""Runs a command (usually e2e files) for this worktree's COMMITTED HEAD on the second machine, under its lock.

    python3 -I tools/work/remote-run.py --id <batch> --cmd "<bash: bring the stack up && run the named files>"
        [--host {{REMOTE_HOST}}] [--path {{REMOTE_PATH}}] [--link web/node_modules ...] [--log .work/remote-<id>.log]

In the foreground with a long tool timeout; read the log's tail once, no polling. It pushes HEAD to the second
machine's clone as refs/heads/remote/<id>, checks it out in <path>-wt-remote-<id> there, links each `--link` folder to
the clone's own, and runs `--cmd` (bash, the far machine's language) through that machine's `tools/ci/lock.py e2e`.
The log gets a start and a done line; it exits with the far run's code. The far side is macOS or Linux: one with no
`uname` (Windows) exits 2."""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import datetime
import os
import shlex
import shutil
import subprocess
from pathlib import Path

SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=20", "-o", "ServerAliveInterval=30", "-o",
            "ServerAliveCountMax=4"]  # every ssh bounded: never a prompt, never a dead link held open


def far_script(rid: str, cmd: str, path: str, links: list[str], sha: str) -> str:
    """The script the far side's `bash -s` reads: every value through `shlex.quote`."""
    q = shlex.quote
    wt = f"{path}-wt-remote-{rid}"
    lines = [
        "set -u",
        '[ -d "$HOME/.docker-ssh" ] && export DOCKER_CONFIG="$HOME/.docker-ssh"  # an ssh session on macOS has no keychain',
        f"wt={q(wt)}",
        f'[ -d "$wt" ] || git -C {q(path)} worktree add -q --detach "$wt" {q("remote/" + rid)}',
        f'git -C "$wt" checkout -q --detach -f {q(sha)} || exit 3',
        *(f'[ -e "$wt"/{q(rel)} ] || {{ mkdir -p "$(dirname "$wt"/{q(rel)})" && ln -s {q(path + "/" + rel)} '
          f'"$wt"/{q(rel)}; }}' for rel in links),  # a link's folder may be ignored, so not in the worktree
        f'echo "testing {sha} in $wt"',
        f'python3 -I "$wt/tools/ci/lock.py" e2e {q("remote-" + rid)} --dir "$wt" -- bash -c {q(cmd)}',
        "rc=$?",
        'echo "exit $rc"',
        "exit $rc",
    ]
    return "\n".join(lines) + "\n"


def probe(ssh: str, host: str) -> tuple[int | None, str]:
    """`ssh <host> uname -s`: its code and output; code None when it gave no answer in 120 s."""
    try:
        done = subprocess.run([ssh, *SSH_OPTS, host, "uname", "-s"], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return None, ""
    return done.returncode, done.stdout


def not_posix(code: int | None, out: str) -> str | None:
    """Why the far side cannot take the run, from `ssh <host> uname -s` (255: ssh itself failed)."""
    if code is None:
        return "FAILED: ssh to the second machine: no answer in 120 s"
    if code == 255:
        return "FAILED: ssh to the second machine (BatchMode: a key, not a password)"
    if code or not out.strip():
        return "the second machine has no `uname`: a Windows second machine is not supported, use macOS or Linux"
    return None


def stamp() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(prog="remote-run.py", description=__doc__.split("\n\n")[0])
    ap.add_argument("--id", required=True)
    ap.add_argument("--cmd", required=True, help="a bash command line, run on the second machine")
    ap.add_argument("--host", default="{{REMOTE_HOST}}")
    ap.add_argument("--path", default="{{REMOTE_PATH}}")
    ap.add_argument("--link", action="append", default=[])
    ap.add_argument("--log")
    a = ap.parse_args(argv)
    log = Path(a.log or f".work/remote-{a.id}.log")
    log.parent.mkdir(parents=True, exist_ok=True)

    def note(text: str) -> None:
        with open(log, "a", encoding="utf-8") as out:
            out.write(text + "\n")

    log.write_text(f"start {stamp()}\n", encoding="utf-8")
    status = subprocess.run(["git", "status", "--porcelain"], capture_output=True, text=True).stdout
    if any(".serena" not in line for line in status.splitlines()):
        note("WARN: uncommitted changes are NOT tested")
    sha = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    ssh = shutil.which("ssh") or "ssh"
    code, out = probe(ssh, a.host)
    if why := not_posix(code, out):
        note(why)
        print(f"remote-run.py: {why}", file=sys.stderr)
        return 1 if code in (None, 255) else 2
    env = dict(os.environ)
    env.setdefault("GIT_SSH_COMMAND", " ".join(["ssh", *SSH_OPTS]))  # git's ssh has no timeout; an owner's is kept
    with open(log, "a", encoding="utf-8") as out:
        pushed = subprocess.run(["git", "push", "-q", "-f", f"{a.host}:{a.path}", f"HEAD:refs/heads/remote/{a.id}"],
                                stdout=out, stderr=subprocess.STDOUT, env=env).returncode
    if pushed:
        note(f"FAILED: push to {a.host}")
        return 1
    with open(log, "a", encoding="utf-8") as out:
        code = subprocess.run([ssh, *SSH_OPTS, a.host, "bash", "-s"], input=far_script(a.id, a.cmd, a.path, a.link, sha).encode("utf-8"),
                              stdout=out, stderr=subprocess.STDOUT).returncode  # bytes: a text pipe on Windows sends CRLF
    note(f"done {stamp()}")
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
