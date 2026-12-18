#!/usr/bin/env python3
"""A lane that outlives the chat that starts it, for the envs that run no service (Claude Code, pi): closing such a
chat ends its subagents and its background shells, where an OpenCode lane lives on in OpenCode's server. So a lane
there is a headless run started out of the chat's process tree and job, recorded in `<main tree>/.work/lanes/<id>.json`.

python3 -I -X utf8 tools/work/claude_lane.py start <id> <dir> (<prompt file> | --prompt-text "<text>")
        [--env claude|pi] [--agent builder] [--mode acceptEdits] [--caller <session id>]
    `--prompt-text`: the brief itself, kept in `.work/lanes/<id>.prompt.md`; a prompt file that does not exist stops
    with exit 2 and a line saying so.
    `roles.py gate` first (as the PreToolUse hook does for a subagent), then in <dir> (the lane's worktree, from
    `lane.py new`), by `--env` (default: `.work/seat.json`'s env, else claude):
    claude: `claude -p --agent <agent> --session-id <new id> --permission-mode <mode> --output-format stream-json
        --verbose`, the prompt file on stdin, its events in `.work/lanes/<id>.jsonl`.
    pi: `pi -p --session-id <id> --approve` (`--approve`: a headless run cannot answer pi's trust prompt, and `.pi/`
        loads only in a trusted project), `/<agent> <prompt>` on stdin from `.work/lanes/<id>.pi-in.md`, its output in
        `.work/lanes/<id>.log`. Stdin, not an argument: npm installs pi as `pi.cmd`, which Windows runs through
        cmd.exe, which cuts an argument at its first newline and reads `&`, `|`, `"` as its own; and no 32,767-character
        command-line cap. pi's docs (`docs/cli.md`): "Piped stdin | Prepend its contents to the first prompt"; with no
        message argument stdin alone is that prompt (`src/cli/initial-message.ts` `buildInitialMessage`), sent by the
        same `session.prompt` as a message argument (`src/modes/print-mode.ts`), so `/<agent>` still opens a template.
    `<id>` and `--agent`: letters, digits, `.`, `_`, `-`, starting and ending with a letter or digit (pi's session
    id rule; the id names files in `.work/lanes/`); another stops with exit 2.
    A middle process starts it and exits, so a tree kill of the chat (Windows `taskkill /T`, a POSIX process group)
    cannot reach it; on Windows it also leaves the chat's job where the job allows it.
python3 -I -X utf8 tools/work/claude_lane.py list
    Each recorded lane: its env, running or done (claude: its log ends with a `result` event; pi: `see log`), and the
    line to resume it.

A closed chat resumes with `claude --agent coordinator --continue` in the project folder (its newest session) or
`claude --agent coordinator --resume <.work/seat.json "session">`; a lane's own session with `claude --resume <its
session>`, a pi lane's with `pi --session-id <id>`, each in its folder. Its lanes ran on meanwhile.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import json
import pathlib
import re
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
MIDDLE_S = 30  # the middle process starts the lane and exits; it never waits on it
# CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP: a hidden console of its own. Not DETACHED_PROCESS: a `.cmd` (npm's
# `pi.cmd`, `claude.cmd`) started without a console runs its program in a new console that reads that console, not
# the brief's file: measured 2026-12-18, `findstr` and `node` behind a `.cmd` hung; tests/test_claude_env.py
# `test_a_pi_lane_gets_a_many_line_brief_whole_through_a_cmd_shim`.
FLAGS = 0x08000000 | 0x00000200
BREAKAWAY = 0x01000000  # CREATE_BREAKAWAY_FROM_JOB: refused by a job that forbids it, then started inside it
ENVS = ("claude", "pi")
NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?")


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
    with open(spec["stdin"] or spec["prompt"], "rb") as fin, open(log, "ab") as fout:
        pid = popen_out(spec["argv"], spec["dir"], fin if spec["stdin"] else subprocess.DEVNULL, fout)
    rec = {k: spec[k] for k in ("id", "env", "agent", "dir", "session", "log", "look")} | {
        "pid": pid, "started": time.strftime("%Y-%m-%dT%H:%M:%S")}
    pathlib.Path(spec["record"]).write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
    return rec


def seat_env(work):
    """The seat's env in `.work/seat.json` when it is one this runner starts, else claude."""
    try:
        env = json.loads((pathlib.Path(work) / "seat.json").read_text(encoding="utf-8")).get("env")
    except (OSError, ValueError, AttributeError):
        env = None
    return env if env in ENVS else "claude"


def lane_argv(env, exe, lane, agent, mode, prompt, lanes):
    """(argv, session, stdin file, log suffix, resume line) of one lane in `env`; no brief text in the argv."""
    if env == "pi":
        stdin = pathlib.Path(lanes) / f"{lane}.pi-in.md"
        stdin.write_bytes(f"/{agent} ".encode("utf-8") + pathlib.Path(prompt).read_bytes())
        return [*exe, "-p", "--session-id", lane, "--approve"], lane, str(stdin), ".log", f"pi --session-id {lane}"
    sid = str(uuid.uuid4())
    return ([*exe, "-p", "--agent", agent, "--session-id", sid, "--permission-mode", mode, "--output-format",
             "stream-json", "--verbose"], sid, str(prompt), ".jsonl", f"claude --resume {sid}")


def bad_name(lane, agent):
    """Why `lane` or `agent` cannot be used, or None (they name files and pass through a Windows `.cmd`)."""
    for what, name in (("lane id", lane), ("agent", agent)):
        if not NAME.fullmatch(str(name)):
            return f"{what} {name!r}: letters, digits, '.', '_', '-' only, starting and ending with a letter or digit"
    return None


def start(lane, folder, prompt, agent="builder", mode="acceptEdits", caller="", root=ROOT, work=None, exe=None,
          gate=claude_hook.gate_call, env=None):
    """(0, record) or (1, why): the gate, then the lane through a middle process this call waits for. `exe`: the
    program's argv head (default: `claude` or `pi` on PATH)."""
    if why := bad_name(lane, agent):
        return 1, f"lane not started: {why}"
    work = pathlib.Path(work or main_work(root))
    env = env or seat_env(work)
    if not pathlib.Path(prompt).is_file():
        return 1, f"lane {lane} not started: no prompt file {prompt} (literal text goes in --prompt-text)"
    if (root / "tools/work/roles.py").is_file():
        code, out, err = gate(["--agent", agent, "--caller", caller, "--prompt-file", str(prompt)], root)
        if code == 1 and out.startswith("gate: "):
            return 1, out.strip()
    exe = exe or [shutil.which(env) or env]
    prompt = pathlib.Path(prompt).resolve()
    lanes = work / "lanes"
    lanes.mkdir(parents=True, exist_ok=True)
    argv, sid, stdin, suffix, look = lane_argv(env, exe, lane, agent, mode, prompt, lanes)
    spec = {"id": lane, "env": env, "agent": agent, "dir": str(pathlib.Path(folder).resolve()), "session": sid,
            "prompt": str(prompt), "stdin": stdin, "log": str(lanes / f"{lane}{suffix}"), "look": look,
            "record": str(lanes / f"{lane}.json"), "argv": argv}
    (lanes / f"{lane}.spec.json").write_text(json.dumps(spec), encoding="utf-8")
    pathlib.Path(spec["record"]).unlink(missing_ok=True)
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", __file__, "_middle", str(lanes / f"{lane}.spec.json")],
                          capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=MIDDLE_S,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode or not pathlib.Path(spec["record"]).is_file():
        return 1, f"lane {lane} not started: {(done.stderr or done.stdout).strip()[-300:] or done.returncode}"
    return 0, json.loads(pathlib.Path(spec["record"]).read_text(encoding="utf-8"))


def prompt_of(work, lane, path=None, text=None):
    """(prompt file, None) or (None, why): `path` as given, or `text` written to `.work/lanes/<id>.prompt.md`."""
    if (path is None) == (text is None):
        return None, "give the brief once: a prompt file or --prompt-text \"<text>\""
    if text is None:
        p = pathlib.Path(path)
        return (p, None) if p.is_file() else (None, f"no prompt file {path} (literal text goes in --prompt-text)")
    p = pathlib.Path(work) / "lanes" / f"{lane}.prompt.md"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p, None


def state(rec):
    """claude: done when its log's last event is a `result`, else running; pi: its `-p` output has no such event."""
    if rec.get("env", "claude") != "claude":
        return "see log"
    try:
        lines = pathlib.Path(rec["log"]).read_text(encoding="utf-8", errors="replace").strip().splitlines()
        return "done" if lines and json.loads(lines[-1]).get("type") == "result" else "running"
    except (OSError, ValueError, AttributeError):
        return "running"


def main(argv):
    if argv[:1] == ["_middle"]:
        middle(json.loads(pathlib.Path(argv[1]).read_text(encoding="utf-8")))
        return 0
    ap = argparse.ArgumentParser(prog="claude_lane.py", description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start")
    s.add_argument("id")
    s.add_argument("dir")
    s.add_argument("prompt", nargs="?", help="the brief's file")
    s.add_argument("--prompt-text", help="the brief itself, instead of a file")
    s.add_argument("--env", choices=ENVS)
    s.add_argument("--agent", default="builder")
    s.add_argument("--mode", default="acceptEdits")
    s.add_argument("--caller", default="")
    sub.add_parser("list")
    a = ap.parse_args(argv)
    work = main_work(ROOT)
    if a.cmd == "start":
        why = bad_name(a.id, a.agent)
        prompt, why = (None, why) if why else prompt_of(work, a.id, a.prompt, a.prompt_text)
        if why:
            print(f"claude_lane: lane {a.id} not started: {why}", file=sys.stderr)
            return 2
        code, rec = start(a.id, a.dir, prompt, a.agent, a.mode, a.caller, ROOT, work, env=a.env)
        if code:
            print(rec, file=sys.stderr)
            return 1
        print(f"lane {rec['id']} ({rec['env']}): pid {rec['pid']}, session {rec['session']}, log {rec['log']}; it"
              f" outlives this chat. Resume it: cd {rec['dir']} && {rec['look']}")
        return 0
    for p in sorted((work / "lanes").glob("*.json")):
        if p.name.endswith(".spec.json"):
            continue
        r = json.loads(p.read_text(encoding="utf-8"))
        print(f"{r['id']} {r.get('env', 'claude')} {state(r)} pid {r['pid']} since {r['started']}:"
              f" cd {r['dir']} && {r['look']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
