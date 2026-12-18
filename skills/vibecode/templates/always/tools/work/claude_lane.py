#!/usr/bin/env python3
"""A lane that outlives the Claude Code chat that starts it. Claude Code runs no service: closing the chat ends its
subagents and its background shells, where an OpenCode lane lives on in OpenCode's server. So a Claude Code lane is a
headless `claude -p` started out of the chat's process tree and job, recorded in `<main tree>/.work/lanes/<id>.json`.

python3 -I -X utf8 tools/work/claude_lane.py start <id> <dir> <prompt file> [--agent builder] [--mode acceptEdits]
        [--caller <session id>]
    `roles.py gate` first (as the PreToolUse hook does for a subagent); then `claude -p --agent <agent> --session-id
    <new id> --permission-mode <mode> --output-format stream-json --verbose` in <dir> (the lane's worktree, from
    `lane.py new`), the prompt file on stdin, its events in `.work/lanes/<id>.jsonl`. A middle process starts it and
    exits, so a tree kill of the chat (Windows `taskkill /T`, a POSIX process group) cannot reach it; on Windows it also
    leaves the chat's job where the job allows it.
python3 -I -X utf8 tools/work/claude_lane.py list
    Each recorded lane: running or done (its log ends with a `result` event), and the line to look into it.

A closed chat resumes with `claude --agent coordinator --continue` in the project folder (its newest session) or
`claude --agent coordinator --resume <.work/seat.json "session">`; a lane's own session with `claude --resume <its
session>` in its folder. Its lanes ran on meanwhile.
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
import uuid

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import claude_hook  # noqa: E402
from role_data import main_work  # noqa: E402

WIN = sys.platform == "win32"
MIDDLE_S = 30  # the middle process starts claude and exits; it never waits on it
FLAGS = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP, as tools/work/restart_oc.py
BREAKAWAY = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB: refused by a job that forbids it, then started inside it


def popen_out(argv, cwd, stdin, stdout, popen=subprocess.Popen):
    """Starts `argv` in its own process group (session), out of the job where allowed: its pid."""
    kw = {"cwd": str(cwd), "stdin": stdin, "stdout": stdout, "stderr": subprocess.STDOUT, "close_fds": True}
    tries = [{"creationflags": FLAGS | BREAKAWAY}, {"creationflags": FLAGS}] if WIN else [{"start_new_session": True}]
    why = None
    for extra in tries:
        try:
            return popen(argv, **kw, **extra).pid
        except OSError as e:
            why = e
    raise why


def middle(spec):
    """In the middle process: start the lane, write its record, return. `spec`: what `start` passed."""
    log = pathlib.Path(spec["log"])
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(spec["prompt"], "rb") as fin, open(log, "ab") as fout:
        pid = popen_out(spec["argv"], spec["dir"], fin, fout)
    rec = {k: spec[k] for k in ("id", "agent", "dir", "session", "log")} | {
        "pid": pid, "started": time.strftime("%Y-%m-%dT%H:%M:%S"), "look": f"claude --resume {spec['session']}"}
    pathlib.Path(spec["record"]).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    return rec


def start(lane, folder, prompt, agent="builder", mode="acceptEdits", caller="", root=ROOT, work=None, claude=None,
          gate=claude_hook.gate_call):
    """(0, record) or (1, why): the gate, then the lane through a middle process this call waits for."""
    work = pathlib.Path(work or main_work(root))
    if (root / "tools/work/roles.py").is_file():
        code, out, err = gate(["--agent", agent, "--caller", caller, "--prompt-file", str(prompt)], root)
        if code == 1 and out.startswith("gate: "):
            return 1, out.strip()
    claude = claude or [shutil.which("claude") or "claude"]
    sid = str(uuid.uuid4())
    lanes = work / "lanes"
    lanes.mkdir(parents=True, exist_ok=True)
    spec = {"id": lane, "agent": agent, "dir": str(pathlib.Path(folder).resolve()), "session": sid,
            "prompt": str(pathlib.Path(prompt).resolve()), "log": str(lanes / f"{lane}.jsonl"),
            "record": str(lanes / f"{lane}.json"),
            "argv": [*claude, "-p", "--agent", agent, "--session-id", sid, "--permission-mode", mode,
                     "--output-format", "stream-json", "--verbose"]}
    (lanes / f"{lane}.spec.json").write_text(json.dumps(spec), encoding="utf-8")
    pathlib.Path(spec["record"]).unlink(missing_ok=True)
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", __file__, "_middle", str(lanes / f"{lane}.spec.json")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=MIDDLE_S,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode or not pathlib.Path(spec["record"]).is_file():
        return 1, f"lane {lane} not started: {(done.stderr or done.stdout).strip()[-300:] or done.returncode}"
    return 0, json.loads(pathlib.Path(spec["record"]).read_text(encoding="utf-8"))


def finished(log):
    try:
        lines = pathlib.Path(log).read_text(encoding="utf-8", errors="replace").strip().splitlines()
        return bool(lines) and json.loads(lines[-1]).get("type") == "result"
    except (OSError, ValueError, AttributeError):
        return False


def main(argv):
    if argv[:1] == ["_middle"]:
        middle(json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8")))
        return 0
    ap = argparse.ArgumentParser(prog="claude_lane.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("id")
    s.add_argument("dir")
    s.add_argument("prompt")
    s.add_argument("--agent", default="builder")
    s.add_argument("--mode", default="acceptEdits")
    s.add_argument("--caller", default="")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    work = main_work(ROOT)
    if a.cmd == "start":
        code, rec = start(a.id, a.dir, a.prompt, a.agent, a.mode, a.caller, ROOT, work)
        if code:
            print(rec, file=sys.stderr)
            return 1
        print(f"lane {rec['id']}: pid {rec['pid']}, session {rec['session']}, events {rec['log']}; it outlives this"
              f" chat. Look into it: cd {rec['dir']} && {rec['look']}")
        return 0
    for p in sorted((work / "lanes").glob("*.json")):
        if p.name.endswith(".spec.json"):
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        print(f"{r['id']} {'done' if finished(r['log']) else 'running'} pid {r['pid']} since {r['started']}:"
              f" cd {r['dir']} && {r['look']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
