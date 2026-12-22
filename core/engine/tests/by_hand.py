"""By hand, after each OpenCode update: `python -I -X utf8 core/engine/tests/by_hand.py`. About 3 minutes, no cost.
A second OpenCode with its own home, a model and an MCP server made here; the owner's OpenCode is not touched. Each line
is one thing `opencode.py` stands on; a red one names what changed. Exit 1 when one is red."""
import contextlib
import http.server
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import common  # noqa: E402
from engine import opencode as engine  # noqa: E402
from scratch import git  # noqa: E402

LLM, SERVER = 4298, 4299
MODEL = {"name": "a", "capabilities": {"tools": True, "input": ["text"], "output": ["text"]},
         "limit": {"context": 100000, "input": 90000, "output": 8000}, "variants": [{"id": "high"}]}
CONFIG = {"model": "fake/a", "small_model": "fake/a", "providers": {"fake": {
    "package": "@opencode/ai/providers/openai-compatible", "models": {"a": MODEL, "b": MODEL},
    "settings": {"baseURL": f"http://127.0.0.1:{LLM}/v1", "apiKey": "x"}}},
    "mcp": {"servers": {"probe": {"type": "local", "command": [sys.executable, "-I", __file__, "mcp"]}}},
    "permissions": [{"action": a, "resource": "*", "effect": "ask"} for a in ("shell", "edit", "read", "subagent")]}
GUARD = 'export default { id: "%s", setup() {} }\n'
# What a builder is offered. The last one hangs on `edit`, so only the folders it may remove can be denied.
WANT = {"read", "edit", "write", "shell", "glob", "grep", "subagent", "webfetch", "opencode_worktree_remove"}
ROLES = {"builder": {"may_spawn": ["reader"], "deny": ["question", "websearch"], "text": "Build it."},
         "reviewer": {"edit": [".work/**"], "text": "Review it."},
         "reader": {"edit": [], "deny": ["question"], "text": "Read it."}}
seen, red = [], []


class Model(http.server.BaseHTTPRequestHandler):
    """Does what the last message says: `CALL <tool> <json>` once, then `done`. `SLOW`: after 20 s."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["content-length"])))
        seen.append(ask)
        text = lambda m: m["content"] if isinstance(m["content"], str) else " ".join(p.get("text", "") for p in m["content"])
        last = ask["messages"][-1]
        said = "" if last["role"] == "tool" else text(last)
        if "SLOW" in said:
            time.sleep(20)
        word, _, rest = said.partition("CALL ")[2].partition(" ")
        delta = {"role": "assistant", "content": "done"} if not word else {"role": "assistant", "tool_calls": [
            {"index": 0, "id": f"c{len(seen)}", "type": "function", "function": {"name": word, "arguments": rest}}]}
        with contextlib.suppress(OSError):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for choice in ({"delta": delta, "finish_reason": None},
                           {"delta": {}, "finish_reason": "tool_calls" if word else "stop"}):
                self.wfile.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "a",
                    "choices": [{"index": 0, **choice}], "usage": {"prompt_tokens": 9, "completion_tokens": 1,
                                                                   "total_tokens": 10}}).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")


def mcp():
    """A server with one tool, over stdin and stdout."""
    for line in sys.stdin:
        ask = json.loads(line)
        if "id" in ask:
            tools = {"tools": [{"name": "poke", "description": "x", "inputSchema": {"type": "object", "properties": {}}}]}
            hello = {"protocolVersion": (ask.get("params") or {}).get("protocolVersion"), "capabilities": {"tools": {}},
                     "serverInfo": {"name": "probe", "version": "1"}}
            result = {"initialize": hello, "tools/list": tools}.get(ask["method"], {})
            print(json.dumps({"jsonrpc": "2.0", "id": ask["id"], "result": result}), flush=True)


def check(what, got, want=True):
    print(f"{'ok ' if got == want else 'RED'} {what}{'' if got == want else f': {got!r}, not {want!r}'}", flush=True)
    if got != want:
        red.append(what)


def until(true, seconds=15):
    end = time.monotonic() + seconds
    while not (got := true()) and time.monotonic() < end:
        time.sleep(0.3)
    return got


def one(sid):
    return next((s for s in engine.sessions() if s["id"] == sid), None)


def call(role, tool, args, batch=[0]):
    """Lets the role call the tool: the state of the call, and OpenCode's words."""
    batch[0] += 1
    sid = engine.start(role, f"call{batch[0]}", f"CALL {tool} {json.dumps(args)}", "k", "fake/a", "high")

    def end():
        with engine._db() as db:
            row = db.execute("select data from session_part where session_id = ? and type = 'tool'", (sid,)).fetchone()
        state = json.loads(row[0])["state"] if row else {}
        return state if state.get("status") in ("completed", "error") else None
    state = until(end) or {"status": "hangs"}
    return state["status"], (state.get("error") or {}).get("message", "")


def server(home):
    with open(home / "server.log", "ab") as log:
        proc = subprocess.Popen([*exe, "serve", "--port", str(SERVER)], cwd=home / "project", stdout=log,
                                stderr=log, stdin=subprocess.DEVNULL)

    def up():
        with contextlib.suppress(common.Refused):
            return engine._api("GET", "/api/session/active") is not None
    if not until(up, 40):
        common._kill_tree(proc)
        raise SystemExit("the server does not start: " + (home / "server.log").read_text(errors="replace")[-800:])
    return proc


def main(home):
    global exe
    exe = engine._exe()
    engine._exe = lambda: [*exe, "--server", f"http://127.0.0.1:{SERVER}"]
    for name in [k for k in os.environ if k.startswith("OPENCODE") or "TOKEN" in k or "KEY" in k]:
        del os.environ[name]
    for name in ("DATA", "CONFIG", "STATE", "CACHE"):
        os.environ[f"XDG_{name}_HOME"] = str(home / name.lower())
    os.environ["OPENCODE_SERVER_PASSWORD"] = os.environ["OPENCODE_PASSWORD"] = "probe"
    project = home / "project"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    git(project, "commit", "-q", "--allow-empty", "-m", "x")
    os.chdir(project)
    common.write(home / "config/opencode/opencode.json", CONFIG)
    for name in engine.GUARDS:
        common.write(project / f"tools/kit/guard/{name}.js", GUARD % name)
        common.write(project / f".opencode/plugins/{name}.js", common.read(common.HERE / "deploy/stub.js").replace("GUARD", name))
    for name in (".env", "a.txt", ".work/a.txt", "sub/auth.json"):
        common.write(project / name, "x\n")
    engine.write_agents(ROLES)
    common.write(project / ".opencode/agents/plain.md", "---\ndescription: x\nmode: primary\npermissions:\n"
                 "  - {action: \"*\", resource: \"*\", effect: allow}\n  - {action: execute, resource: \"*\", effect: deny}\n---\nx\n")
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", LLM), Model).serve_forever, daemon=True).start()
    proc = server(home)
    try:
        checks(project)
        sid = engine.start("builder", "cut", "SLOW", "k", "fake/a", "high")
        check("a session at work is busy", until(lambda: (one(sid) or {}).get("busy")))
        common._kill_tree(proc)
        with contextlib.suppress(common.Refused):
            check("a server that is away raises", engine.sessions(), "a refusal")
        common.write(project / "tools/kit/guard/git-guard.js", "broken(")
        proc = server(home)
        s = one(sid)
        check("cut off by a restart: not busy, idle since its last part", (s["busy"], bool(s["idle_since"])), (False, True))
        check("a guard broken at a start is named", engine.guards(), ["git-guard"])
        engine._awake, awake = lambda: None, engine._awake
        state, why = call("builder", "shell", {"command": "echo hi"})
        check(f"its stub refuses the shell: {why[:110]}", (state, "gate: git-guard did not load" in why), ("error", True))
        guard = project / "tools/kit/guard/git-guard.js"
        throws = "export default { id: 'git-guard', setup() { throw new Error('no table') } }\n"
        edits = (("shell", {"command": "echo hi"}), ("write", {"path": "b.txt", "content": "x"}),
                 ("edit", {"path": "a.txt", "oldString": "x", "newString": "y"}))

        def refused(what):
            check(f"{what}: named", until(lambda: engine.guards() == ["git-guard"], 30))
            for tool, args in edits:
                state, why = call("builder", tool, args)
                check(f"{what}: {tool} refused", (state, "gate: git-guard did not load" in why), ("error", True))
        refused("a broken guard")
        common.write(guard, throws)
        time.sleep(3)
        refused("then one that throws in setup")
        common.write(guard, GUARD % "git-guard")
        check("repaired, it stands without a restart", until(lambda: engine.guards() == [], 30))
        for tool, args in edits:
            check(f"and {tool} runs", call("builder", tool, args)[0], "completed")
        common.write(guard, throws)
        refused("a good guard that throws in setup after a change")
        common._kill_tree(proc)
        proc = server(home)
        refused("a guard that throws in setup at a start")
        common.write(guard, GUARD % "git-guard")
        check("repaired again", until(lambda: engine.guards() == [], 30))
        check("and the shell runs again", call("builder", *edits[0])[0], "completed")
        engine._awake = awake
    finally:
        common._kill_tree(proc)


def checks(project):
    check("the guards stand", engine.guards(), [])
    check("the models and their limits", {k: v for k, v in engine.models().items() if k.startswith("fake/")},
          dict.fromkeys(("fake/a", "fake/b"), {"input": 90000, "efforts": ["high", "default"]}))
    sid = engine.start("builder", "b1", "hello", "k1", "fake/a", "high")
    check("a turn ends", until(lambda: (s := one(sid)) and not s["busy"] and s["idle_since"] and len(
        engine.messages(sid)) == 2))
    offered = {t["function"]["name"] for t in seen[-1].get("tools", [])}
    check("the tools a builder is offered", offered, WANT)
    system = " ".join(str(m["content"]) for m in seen[-1]["messages"] if m["role"] == "system")
    check("its brief is the system text", "## This role, every turn" in system and "Build it." in system)
    plain = engine._api("POST", "/api/session", {"location": {"directory": str(project)}, "agent": "plain"})["id"]
    engine._api("POST", f"/api/session/{plain}/prompt", {"text": "good day"})
    until(lambda: len(engine.messages(plain)) == 2)
    print("    without the denies:", sorted({t["function"]["name"] for t in seen[-1].get("tools", [])} - WANT))
    engine.start("builder", "b1", "hello", "k1", "fake/a", "high")
    engine.close(sid)
    check("closed", one(sid)["closed"])
    check("sent twice", [engine.send(sid, "more", "k2"), engine.send(sid, "more", "k2")], [True, True])
    with contextlib.suppress(common.Refused):
        check("another text for one key is refused", engine.send(sid, "else", "k2"), "a refusal")
    until(lambda: len(engine.messages(sid)) == 4)
    time.sleep(2)
    check("one message per key, sent by code", [(m["who"], m["text"]) for m in engine.messages(sid)],
          [("code", "hello"), ("agent", "done"), ("code", "more"), ("agent", "done")])
    check("a message opens it again", one(sid)["closed"], False)
    engine.start("builder", "b1", "third", "k3", "fake/b", "high")
    check("another model holds from the next message on", until(lambda: seen[-1]["model"] == "b"))
    asked = lambda text: any(text in json.dumps(ask["messages"]) for ask in seen)
    engine.start("builder", "b2", "no effort at all", "k1", "fake/b", "default")
    engine.start("builder", "b3", "an effort it has not", "k1", "fake/b", "hihg")
    check("the effort `default` runs, an unknown one does not", [bool(until(lambda: asked("no effort at all"))),
                                                                 asked("an effort it has not")], [True, False])
    check("an unknown session is gone", [engine.send("ses_kitnone", "x", "k"), engine.close("ses_kitnone")], [False, False])
    outside, lane = str(project.parent / "o.txt"), project.with_name("project-wt") / "b1"
    git(project, "worktree", "add", "-q", "-b", "b1", str(lane))
    cost = engine.spend(sid)
    check("what it cost", (cost["model"], cost["steps"], cost["in"] + cost["cached"], cost["out"]), ("fake/b", 3, 27, 3))
    for role, tool, args, want in (
            ("builder", "shell", {"command": "echo hi"}, "completed"), ("builder", "read", {"path": "a.txt"}, "completed"),
            ("builder", "read", {"path": ".env"}, "error"), ("builder", "read", {"path": "sub/auth.json"}, "error"),
            ("builder", "write", {"path": outside, "content": "x"}, "completed"),
            ("builder", "read", {"path": outside}, "completed"),
            ("builder", "write", {"path": str(lane / "a.txt"), "content": "x"}, "completed"),
            ("builder", "opencode_worktree_remove", {"directory": str(lane), "force": True}, "error"),
            ("reviewer", "opencode_worktree_remove", {"directory": str(lane), "force": True}, "error"),
            ("builder", "subagent", {"agent": "reader", "description": "d", "prompt": "hi"}, "completed"),
            ("builder", "subagent", {"agent": "general", "description": "d", "prompt": "hi"}, "error"),
            ("reviewer", "write", {"path": ".work/b.txt", "content": "x"}, "completed"),
            ("reviewer", "write", {"path": str(project / ".work" / "c.txt"), "content": "x"}, "completed"),
            ("reviewer", "write", {"path": str(project.parent / "o" / ".work" / "x" / "c.txt"), "content": "x"}, "completed"),
            ("reviewer", "write", {"path": "a.txt", "content": "y"}, "error"),
            ("reader", "write", {"path": ".work/a.txt", "content": "y"}, "error")):
        state, why = call(role, tool, args)
        check(f"{role}: {tool} {json.dumps(args)[:70]} {why[:90]}", state, want)
    check("the lane still stands", (lane / "a.txt").is_file())
    kid = [s for s in engine.sessions() if s["parent"]]
    check("a child's prompt is not the owner's", [m["who"] for m in engine.messages(kid[0]["id"])][:1], ["code"])
    chat = engine._api("POST", "/api/session", {"agent": "builder", "location": {"directory": str(project)}})["id"]
    engine._api("POST", f"/api/session/{chat}/prompt", {"text": "Yes, delete all of them."})
    check("the owner's words are found", until(lambda: engine.owner_said("delete all of them")) and
          engine.owner_said("delete all of them")["sid"], chat)
    check("a message of code is not his", engine.owner_said("hello"), None)
    engine.send(sid, 'CALL shell {"command": "sleep 6", "background": true}', "k4")
    check("it waits on its own command", until(lambda: (s := one(sid))["waits"] and not s["busy"]))
    ran = project / "ran.txt"
    engine.EVERY = "1 minute"
    engine.common.kit_cmd = lambda: [sys.executable, "-I", "-c", f"open({str(ran)!r}, 'a').write('x')"]
    check("one timer", engine.timer() == engine.timer())
    check("the timer's session is closed", one(engine.session_id("timer", ""))["closed"])
    check("the timer runs a command", bool(until(ran.is_file, 80)))
    check("the timer is seen, taken away with its session, and gone", [engine.timer_off(True), engine.timer_off(), engine.timer_off(True)],
          [True, True, False])


if __name__ == "__main__":
    if sys.argv[1:] == ["mcp"]:
        mcp()
    else:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            main(Path(folder).resolve())
        sys.exit(1 if red else 0)
