#!/usr/bin/env python3
"""Claude Code's hooks for this kit (`.claude/settings.json`, written by `deploy.py --env claude`): the twins of the
OpenCode plugins `core-keep.js` and `spawn-gate.js`, each a shim over the same core. Claude Code passes the event as
JSON on stdin. Each hook command picks the python as spawn-gate.js does, at run time: `SPAWN_GATE_PYTHON`, else
`python` where `$OS` is `Windows_NT` (a python.org install has no `python3`), else `python3`; with none it logs
`skip (no python: <name>)` to the main tree's `.work/telemetry/spawn-gate.log` and exits 0. Inline, since the kit
tracks no shell script (tests/test_portable.py).

python3 -I -X utf8 tools/work/claude_hook.py session-start
    SessionStart, matcher `compact|resume`: prints `core_keep.py push --env claude`'s text (the coordinator's core,
    checkpoint, live state and files to read again; nothing for any other session); Claude Code adds it to the
    session's context. Always exit 0.
python3 -I -X utf8 tools/work/claude_hook.py pre-tool
    PreToolUse on the subagent tool (`Task`, `Agent`): `roles.py gate`, as spawn-gate.js runs it. A refusal (exit 1 with
    a `gate: ` line) exits 2 with that line on stderr, which Claude Code shows the model and blocks the call; anything
    else lets the call through, and what python could not run is logged to `.work/telemetry/spawn-gate.log`.
Each event's keys go to `<main tree>/.work/telemetry/claude-hook.log` (one JSON line; no prompt text).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import json
import pathlib
import subprocess
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))  # `python3 -I` leaves it off
import core_keep  # noqa: E402
from role_data import main_work  # noqa: E402

SUBAGENT_TOOLS = ("Task", "Agent")  # Claude Code's subagent tool, under its older and newer name
BUILT_IN = {"general-purpose": "general"}  # as the gate knows it: a fresh `general` spawn is no role (role_gate)
GATE_S = 3


def session_start(event, root=ROOT, work=None):
    """The text to add to the coordinator's context; '' for any other session."""
    return core_keep.push("claude", str(event.get("agent_type") or event.get("agent") or ""),
                          str(event.get("session_id") or ""), root, work, str(event.get("source") or ""))


def gate_call(args, root=ROOT):
    """(code, out, err) of `roles.py gate <args>`; code `timeout` or `ENOENT` when it did not run."""
    try:
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(root / "tools/work/roles.py"), "gate", *args],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=GATE_S)
        return done.returncode, done.stdout, done.stderr
    except subprocess.TimeoutExpired:
        return "timeout", "", ""
    except OSError as e:
        return "ENOENT", "", str(e)


def spawn_log(work, event, agent, decision):
    try:
        p = pathlib.Path(work) / "telemetry"
        p.mkdir(parents=True, exist_ok=True)
        kind = "resume" if (event.get("tool_input") or {}).get("resume") else "fresh"
        with open(p / "spawn-gate.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M')} {event.get('session_id') or '-'} {agent or '-'} {kind} {decision}\n")
    except OSError:
        pass  # a broken log never stops the work


def pre_tool(event, root=ROOT, work=None, gate=gate_call):
    """(exit code, stderr text): 2 and the gate's line on a refusal, else 0."""
    if event.get("tool_name") not in SUBAGENT_TOOLS:
        return 0, ""
    work = pathlib.Path(work or main_work(root))
    inp = event.get("tool_input") or {}
    agent = str(inp.get("subagent_type") or "")
    agent = BUILT_IN.get(agent, agent)
    if not (root / "tools/work/roles.py").is_file():
        spawn_log(work, event, agent, "skip (no roles.py)")
        return 0, ""
    with tempfile.TemporaryDirectory(prefix="spawn-gate-") as tmp:
        f = pathlib.Path(tmp) / "prompt.txt"
        f.write_text(str(inp.get("prompt") or ""), encoding="utf-8")
        args = ["--agent", agent, "--caller", str(event.get("session_id") or ""), "--prompt-file", str(f)]
        args += ["--session", str(inp["resume"])] if inp.get("resume") else []
        args += ["--model", str(inp["model"])] if "/" in str(inp.get("model") or "") else []  # a provider/id only
        code, out, err = gate(args, root)
    if code == 1 and out.startswith("gate: "):
        return 2, out.strip()
    if code != 0:
        last = (err.strip().splitlines() or ["no output"])[-1].strip()[:160]
        spawn_log(work, event, agent, {"ENOENT": "skip (no python)", "timeout": f"skip (timeout {GATE_S} s)"}.get(
            code, f"ERROR (exit {code}: {last})"))
    return 0, ""


def log_event(work, kind, event):
    try:
        p = pathlib.Path(work) / "telemetry"
        p.mkdir(parents=True, exist_ok=True)
        keys = {k: v for k, v in event.items() if isinstance(v, (str, int, bool)) and k not in ("prompt",)}
        with open(p / "claude-hook.log", "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "hook": kind, "keys": sorted(event),
                                **{k: keys[k] for k in ("session_id", "source", "agent_type", "tool_name") if k in keys}})
                    + "\n")
    except OSError:
        pass


def main(argv):
    if argv[:1] not in (["session-start"], ["pre-tool"]):
        print("usage: claude_hook.py session-start|pre-tool  (the event as JSON on stdin)", file=sys.stderr)
        return 2
    try:
        event = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
    except ValueError:
        event = {}
    work = main_work(ROOT, core_keep.GIT_S)  # a hung git: this checkout's `.work`, the hook in time
    log_event(work, argv[0], event)
    if argv[0] == "session-start":
        text = session_start(event, ROOT, work)
        if text:
            sys.stdout.buffer.write((text + "\n").encode("utf-8"))
        return 0
    code, why = pre_tool(event, ROOT, work)
    if why:
        sys.stderr.buffer.write((why + "\n").encode("utf-8"))
    return code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
