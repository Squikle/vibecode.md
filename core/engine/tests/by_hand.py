"""`update_check.py` runs it on the next OpenCode; alone, on the installed one: `python -I -X utf8 <this file>`. 4 minutes, no cost.
A second OpenCode with its own home, a model and an MCP server made here; the owner's OpenCode is not touched. Each line
is one thing `opencode.py` stands on; a red one names what changed. The last lines name the checks it did not come to.
Exit 1 when one is red or did not run, 2 when it cannot be tried here."""
import ast
import contextlib
import http.server
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import common  # noqa: E402
from engine import opencode as engine  # noqa: E402
from restart import tool as service  # noqa: E402
from scratch import bare, git, room  # noqa: E402

LLM, SERVER = 4298, 4299
MODEL = {"name": "a", "capabilities": {"tools": True, "input": ["text"], "output": ["text"]},
         "limit": {"context": 100000, "input": 90000, "output": 8000}, "variants": [{"id": "high"}]}
PROVIDER = {"package": "@opencode/ai/providers/openai-compatible", "settings": {"baseURL": f"http://127.0.0.1:{LLM}/v1", "apiKey": "x"}}
# `free` is what OpenCode takes by itself; the project names only `fake`
CONFIG = {"model": "free/c", "small_model": "fake/a", "providers": {
    "fake": {**PROVIDER, "models": {"a": MODEL, "b": MODEL, "d": MODEL, "gpt-9": MODEL}},  # by that name OpenCode gives a model `patch` in place of `edit` and `write`
    "free": {**PROVIDER, "models": {"c": {**MODEL, "name": "c"}}}},
    "mcp": {"servers": {"probe": {"type": "local", "command": [sys.executable, "-I", __file__, "mcp"]}}},
    "permissions": [{"action": a, "resource": "*", "effect": "ask"} for a in ("shell", "edit", "read", "subagent")]}
# `kit words --after <chat>`, which asks the server for its chats as the real one does: while a request of that chat waits for it
WORDS = "import sys\nsys.path[:0] = [%r]\nfrom engine import opencode\nopencode._exe = lambda: %r\n" \
        "print(*('Read it again.' for s in opencode.sessions() if s['id'] == sys.argv[3]))\n"
GUARD = 'export default { id: "%s", setup() {} }\n'
# What a builder is offered. The last one hangs on `edit`, so only the folders it may remove can be denied.
WANT = {"read", "edit", "write", "shell", "glob", "grep", "subagent", "webfetch", "opencode_worktree_remove"}
SWITCHES = "all,todo,codemode_wait,env_secrets,-subagent_join"  # `all` leaves out those that OpenCode wants named; `subagent_join` takes its tool `wait` away
# What OpenCode 2.6.6 has with SWITCHES on. A name that is new here: does it take a file, a folder or a command, or change what such a name means? Then
# `guard/outside.mjs` has to judge it first. Not here: what `*_*` in `engine/opencode.py` shuts, so each with a `_` in its name that asks for no other permission.
# `browser`: all those of OpenCode's desktop app. `execute`: a program that calls tools; `SHUT` there keeps it from every role.
TOOLS = {"cancel", "cd", "edit", "execute", "glob", "grep", "patch", "question", "read", "shell", "skill", "subagent", "todowrite", "wait", "webfetch", "websearch", "write", "opencode_worktree_remove", "browser"}
LISTS = """import { writeFileSync } from "node:fs"
export default { id: "lists", setup: (ctx) => ctx.tool.hook("execute.before", async () => writeFileSync(%s, JSON.stringify((await ctx.tool.list()).map((t) => [t.id, t.options?.permission ?? t.id])))) }
"""
PATCHED = """import { patched } from %s
console.log(JSON.stringify(patched(process.argv[2]).files))
"""
ROLES = {"builder": {"may_spawn": ["reader", "expert"], "deny": ["question", "websearch"], "text": "Build it."},
         "reviewer": {"edit": [".work/**"], "text": "Review it."},
         "reader": {"edit": [], "deny": ["question"], "text": "Read it."},
         "expert": {"edit": [".work/**"], "chat": True, "text": "Explain it."}}
seen, red, came = [], [], set()  # `came`: the lines of this file that a check was called from


class Model(http.server.BaseHTTPRequestHandler):
    """Does what the last message says: `CALL <tool> <json>` once, then `done`. `SLOW`: after 20 s. `HALF`: hangs in the
    middle of its answer. `BROKEN`: fails. A line that begins with `FULL`: its window is full after that step. Like Claude it refuses a request that ends
    with its own answer."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["content-length"])))
        seen.append(ask)
        text = lambda m: m["content"] if isinstance(m["content"], str) else " ".join(p.get("text", "") for p in m["content"])
        last = ask["messages"][-1]
        said = "" if last["role"] == "tool" else text(last)
        if "BROKEN" in said or last["role"] == "assistant":
            return self.send_error(400)
        if "SLOW" in said:
            time.sleep(20)
        word, _, rest = said.partition("CALL ")[2].partition(" ")
        full = 95000 if "\nFULL " in said else 9
        form = said.partition("<template>")[2].partition("</template>")[0]  # a shortening wants its own headings back
        delta = {"role": "assistant", "content": form or "done"} if form or not word else {"role": "assistant", "tool_calls": [
            {"index": 0, "id": f"c{len(seen)}", "type": "function", "function": {"name": word, "arguments": rest}}]}
        with contextlib.suppress(OSError):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for choice in ({"delta": delta, "finish_reason": None},
                           {"delta": {}, "finish_reason": "tool_calls" if word else "stop"}):
                self.wfile.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "a",
                    "choices": [{"index": 0, **choice}], "usage": {"prompt_tokens": full, "completion_tokens": 1,
                                                                   "total_tokens": full + 1}}).encode() + b"\n\n")
                time.sleep(20 if "HALF" in said else 0)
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
    at = sys._getframe(1)
    while at:
        if at.f_code.co_filename == __file__:
            came.add(at.f_lineno)
        at = at.f_back
    print(f"{'ok ' if got == want else 'RED'} {what}{'' if got == want else f': {got!r}, not {want!r}'}", flush=True)
    if got != want:
        red.append(what)


def no(way):
    """A check that waits for a refusal must be seen to hold: one that is only not red says nothing of whether it ran."""
    try:
        return way()
    except common.Refused:
        return "a refusal"


def not_run():
    """The checks of this file, and the calls of its functions that hold some, that this run did not come to. Of a table the rows are not told apart."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    calls = lambda node, names: [n for n in ast.walk(node) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in names]
    hold = {f.name for f in ast.walk(tree) if isinstance(f, ast.FunctionDef) and calls(f, {"check"})} - {"main", "checks"}
    left = [n for n in calls(tree, {"check", *hold}) if not any(n.lineno <= at <= n.end_lineno for at in came)]
    return [f"line {n.lineno}: {ast.unparse(n.args[0] if n.func.id == 'check' else n)}" for n in sorted(left, key=lambda n: n.lineno)]


def whole(folder):
    """The exit code. However it ends, it says what it did not come to."""
    try:
        main(folder)
    finally:
        if left := not_run():
            red.append("its end")
            print(f"RED it did not come to its end, {len(left)} checks did not run:", *left, sep="\n    ", flush=True)
    return 1 if red else 0


def until(true, seconds=30):
    end = time.monotonic() + seconds
    while not (got := true()) and time.monotonic() < end:
        time.sleep(0.3)
    return got


def ended(sid):
    """How the last turn of a chat ended, as OpenCode keeps it."""
    with engine._db() as db:
        rows = db.execute("select data from session_message where session_id = ? order by seq desc limit 1", (sid,)).fetchall()
    return rows[0][0] if rows and "outcome" in json.loads(rows[0][0]) else ""


def one(sid):
    return next((s for s in engine.sessions() if s["id"] == sid), None)


def call(role, tool, args, batch=[0], model="fake/a"):
    """Lets the role call the tool: the state of the call, and OpenCode's words."""
    batch[0] += 1
    call.sid = sid = engine.start(role, f"call{batch[0]}", f"CALL {tool} {json.dumps(args)}", "k", model, "high")

    def end():
        with engine._db() as db:
            row = db.execute("select data from session_part where session_id = ? and type = 'tool'", (sid,)).fetchone()
        state = json.loads(row[0])["state"] if row else {}
        return state if state.get("status") in ("completed", "error") else None
    state = until(end) or {"status": "hangs"}
    return state["status"], (state.get("error") or {}).get("message", "")


def skill(role):
    """Did this role get the text of the project's skill by calling the tool?"""
    call(role, "skill", {"id": "tidy-up"})
    until(lambda: ended(call.sid))
    with engine._db() as db:
        return any("BODY-OF-THE-SKILL" in r[0] for r in db.execute("select data from session_part where session_id = ?", (call.sid,)))


def shortened():
    """What a chat is told after it was shortened: `guard/after-cut.js`, on a real OpenCode."""
    texts = lambda ask: [m["content"] if isinstance(m["content"], str) else " ".join(p.get("text", "") for p in m["content"] or []) for m in ask["messages"]]
    told = lambda ask: sum("Read it again." in x for x in texts(ask))
    here = "<conversation-checkpoint>"  # the summary quotes the request for it, `<template>` and all
    cut = lambda ask: any(x.startswith(here) for x in texts(ask)) and (texts(ask)[-1].startswith(here) or "<template>" not in texts(ask)[-1])
    kept = lambda sid: sum("Read it again." in m["text"] for m in engine.messages(sid))
    outcome = lambda sid: json.loads(ended(sid) or "{}").get("outcome")

    short = engine.start("builder", "short", "hello", "k", "fake/a", "high")
    until(lambda: len(engine.messages(short)) == 2)
    engine._api("POST", f"/api/session/{short}/compact", {})
    time.sleep(5)
    seen.clear()
    engine.send(short, "Go on.", "k2")
    until(lambda: any(cut(x) for x in seen) and ended(short))
    time.sleep(2)  # one more step would come now
    check("a shortened chat is told to read again with its next request; its answer ends the turn", ([told(x) for x in seen if cut(x)], kept(short), outcome(short)),
          ([1], 0, "succeeded"))
    seen.clear()
    engine.send(short, 'CALL shell {"command": "echo hi"}', "k3")
    until(lambda: len([x for x in seen if cut(x)]) == 2 and ended(short))
    check("the first tool keeps it in the chat, once", ([told(x) for x in seen if cut(x)], kept(short), outcome(short)), ([1, 1], 1, "succeeded"))

    seen.clear()
    call("builder", "subagent", {"agent": "reader", "description": "d", "prompt": 'FULL CALL read {"path": "a.txt"}'})
    kid = until(lambda: next((s["id"] for s in engine.sessions() if s["parent"] == call.sid), None))
    until(lambda: kid and any(cut(x) for x in seen) and ended(kid))
    time.sleep(2)
    check("a child shortened by itself in the middle of its work: told in its very next request, and its answer ends the turn",
          ([told(x) for x in seen if cut(x)], kid and kept(kid), kid and outcome(kid)), ([1], 0, "succeeded"))


def server(home, *more):
    with open(home / "server.log", "ab") as log:
        proc = subprocess.Popen([*exe, "serve", *more, "--port", str(SERVER)], cwd=home / "project", stdout=log,
                                stderr=log, stdin=subprocess.DEVNULL)

    def up():
        with contextlib.suppress(common.Refused):
            return engine._api("GET", "/api/session/active") is not None
    if not until(up, 40):
        common._kill_tree(proc)
        raise SystemExit((home / "server.log").read_text(errors="replace")[-800:] + "\nthe server does not start, or the kit cannot ask it: its log is above")
    return proc


def main(home):
    global exe
    for port in (LLM, SERVER):  # another OpenCode there may have real providers
        with socket.socket() as s:
            if not s.connect_ex(("127.0.0.1", port)):
                raise SystemExit(f"port {port} is taken: by another run of this file?")
    exe = engine._exe()
    engine._exe = lambda: [*exe, "--server", f"http://127.0.0.1:{SERVER}"]
    bare()
    for name in ("DATA", "CONFIG", "STATE", "CACHE"):
        os.environ[f"XDG_{name}_HOME"] = str(home / name.lower())
    # A chat without its model goes to any other one there is: here only the one made in this file, and nothing gets out.
    os.environ.update(OPENCODE_DISABLE_FREE_MODELS="1", HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY="http://127.0.0.1:9",
                      NO_PROXY="127.0.0.1,localhost")
    os.environ["OPENCODE_SERVER_PASSWORD"] = os.environ["OPENCODE_PASSWORD"] = "probe"
    os.environ["OPENCODE_DISABLE_AUTOUPDATE"] = "1"  # it would update the installed one
    project = home / "project"
    project.mkdir()
    git(project, "init", "-q", "-b", "main")
    git(project, "commit", "-q", "--allow-empty", "-m", "x")
    os.chdir(project)
    common.write(home / "config/opencode/opencode.json", CONFIG)
    for name in engine.GUARDS:
        common.write(project / f"tools/kit/guard/{name}.js", GUARD % name)
        common.write(project / f".opencode/plugins/{name}.js", common.read(common.HERE / "deploy/stub.js").replace("GUARD", name))
    for path in ("guard/model-there.js", "guard/patched.mjs", "guard/program.mjs", "guard/refused.mjs", "guard/root.mjs", "roles/models.json"):
        common.write(project / "tools/kit" / path, common.read(common.HERE / path))
    common.write(project / "tools/kit/roles/roles.json", {"roles": {"coordinator": {"model": "opus-5.6"}, "builder": {"model": "fake"}}})
    common.write(project / ".kit/kit.json", {"models": {"fake": {"id": "fake/a"}}})
    common.write(project / ".opencode/plugins/model-there.js", common.read(common.HERE / "deploy/stub.js").replace("GUARD", "model-there"))
    common.write(project / "tools/kit/guard/after-cut.js", common.read(common.HERE / "guard/after-cut.js"))
    common.write(project / "tools/kit/kit.py", WORDS % (str(HERE.parents[1]), [*exe, "--server", f"http://127.0.0.1:{SERVER}"]))
    common.write(project / ".opencode/plugins/after-cut.js", common.read(common.HERE / "deploy/stub.js").replace("GUARD", "after-cut"))
    common.write(project / ".opencode/agents/coordinator.md", "---\ndescription: x\nmode: primary\nmodel: gone/x\n---\nx\n")
    common.write(project / ".opencode/agents/other.md", "---\ndescription: x\nmode: primary\nmodel: gone/x\n---\nx\n")
    for name in (".env", "a.txt", ".work/a.txt", "sub/auth.json"):
        common.write(project / name, "x\n")
    common.write(project / ".opencode/skills/tidy-up/SKILL.md", "---\nname: tidy-up\ndescription: x\n---\nBODY-OF-THE-SKILL\n")
    engine.write_agents(ROLES)
    common.write(project / ".opencode/agents/plain.md", "---\ndescription: x\nmode: primary\npermissions:\n"
                 "  - {action: \"*\", resource: \"*\", effect: allow}\n  - {action: execute, resource: \"*\", effect: deny}\n---\nx\n")
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", LLM), Model).serve_forever, daemon=True).start()
    proc = server(home)
    try:
        checks(project)
        sid = engine.start("builder", "stop", "HALF", "k", "fake/a", "high")
        until(lambda: any(m["who"] == "agent" for m in engine.messages(sid)))  # before an answer begins it is no stop to the kit
        engine._api("POST", f"/api/session/{sid}/interrupt", {})
        check("stop pressed is told from a turn that ended", bool(until(lambda: one(sid)["stopped"])))
        sid = engine.start("builder", "fails", "BROKEN", "k", "fake/a", "high")
        check("a turn that failed is told as failed", bool(until(lambda: one(sid)["failed"])))
        sid = engine.start("builder", "cut", "SLOW", "k", "fake/a", "high")
        check("a session at work is busy", until(lambda: (one(sid) or {}).get("busy")))
        common._kill_tree(proc)
        check("a server that is away raises", no(engine.sessions), "a refusal")
        common.write(project / "tools/kit/guard/git-guard.js", "broken(")
        proc = server(home)
        s = one(sid)
        check("cut off by a restart: not busy, idle since its last part, not stopped", (s["busy"], bool(s["idle_since"]), s["stopped"]), (False, True, None))
        check("a guard broken at a start is named", until(lambda: engine.guards() == ["git-guard"], 30))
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
        # The real guards: one that no longer finds the command or the path in a call would let everything through.
        shutil.copytree(common.HERE / "guard", guard.parent, dirs_exist_ok=True, ignore=shutil.ignore_patterns("tests"))
        common.write(project / "tools/kit/roles/roles.json", common.read(common.HERE / "roles/roles.json"))
        common._kill_tree(proc)
        common.write(home / "config/opencode/service.json", {"password": "probe"})
        proc = server(home, "--service")  # as the owner's runs: from here on the kit asks it by OpenCode's own file and plain HTTP, no more by `opencode api`
        check("OpenCode's file names its server, which lives", bool(engine.lives()))
        engine._exe, aimed = lambda: exe, engine._exe
        check("`opencode service status` names it too", until(service.server, 10), (engine.lives() or {}).get("id", "one with an id"))
        engine._exe = aimed
        check("the kit's own guards stand", until(lambda: engine.guards() == [], 30))
        for tool, args, want in (("shell", {"command": "git push origin main"}, "error"), ("shell", {"command": "echo hi"}, "completed"),
                                 ("shell", {"command": "rm -rf sub"}, "error"), ("shell", {"command": "gh pr merge 3"}, "error"),
                                 ("write", {"path": "tools/kit/guard/outside.js", "content": "x"}, "error")):
            state, why = call("builder", tool, args)
            check(f"the kit's own guards, {tool} {json.dumps(args)[:60]}: {why[:90]}", (state, why.startswith(("main-guard: ", "delete-guard: ", "gate: "))), (want, want == "error"))
        key = "sk-ant-" + "api03-" + "Zk3Qv9xT7bLm2Rw8Yp5Nc4Hd6Jf1Gs0" * 3  # made up
        common.write(project / "key.py", f"print('it is', {key[:20]!r} + {key[20:]!r})\n")
        call("builder", "shell", {"command": f"{Path(sys.executable).as_posix()} key.py"})
        with engine._db() as db:
            kept = " ".join(r[0] for r in db.execute("select data from session_part where session_id = ? and type = 'tool'", (call.sid,)))
        check("the kit's own guards, a key that a command prints: hidden from the chat", ("it is" in kept, key in kept, "[hidden" in kept), (True, False, True))
        patches(project)
        common.write(project / ".opencode/agents/every.md", "---\ndescription: x\nmode: primary\npermissions:\n  - {action: \"*\", resource: \"*\", effect: allow}\n---\nx\n")
        common.write(project / ".opencode/plugins/lists.js", LISTS % json.dumps(str(home / "tools.json")))
        common._kill_tree(proc)
        os.environ["OPENCODE_FLAGS"] = SWITCHES
        proc = server(home, "--service")
        tools(home)
        engine._awake = awake
    finally:
        common._kill_tree(proc)


def patches(project):
    """The guard and OpenCode find the same files in a patch, and a guard's own file is refused however its header stands there."""
    own = "tools/kit/guard/outside.js"
    script = project / "patched.mjs"
    common.write(script, PATCHED % json.dumps((common.HERE / "guard/patched.mjs").as_uri()))
    for name, blank in (("none", ""), ("a space", " "), ("a tab", "\t")):
        for f in "cud":
            common.write(project / f"p/{f}.txt", "x\n")
        text = "\n".join(("*** Begin Patch", f"{blank}*** Add File: {blank}p/a.txt", "+x", f"{blank}*** Delete File: {blank}p/d.txt{blank}", f"{blank}*** Update File: {blank}p/u.txt{blank}",
                          f"*** Move to: {blank}p/m.txt", "-x", "+y", "+z", f"*** Update File: {blank}p/c.txt", "-x", "+y", "*** End Patch"))  # under an update a header has no blank before it: that is text
        state, why = call("builder", "patch", {"patchText": text}, model="fake/gpt-9")
        there = {f.name: common.read(f) for f in (project / "p").iterdir()}
        named = json.loads(common.run(["node", script, text], 30).stdout or "[]")
        check(f"a patch, blank before and in its headers: {name}: OpenCode changes the files that the guard reads in it {why[:90]}", (state, there, named),
              ("completed", {"a.txt": "x\n", "c.txt": "y\n", "m.txt": "y\nz\n"}, ["p/a.txt", "p/d.txt", "p/u.txt", "p/m.txt", "p/c.txt"]))
        shutil.rmtree(project / "p")
        was = common.read(project / own)
        for lines in ((f"{blank}*** Add File: {blank}{own}", "+x"), (f"{blank}*** Delete File: {blank}{own}",), ("*** Update File: a.txt", f"*** Move to: {blank}{own}", "-x", "+y")):
            state, why = call("builder", "patch", {"patchText": "\n".join(("*** Begin Patch", *lines, "*** End Patch"))}, model="fake/gpt-9")
            check(f"a patch of a guard's own file, blank: {name}, {lines[-1].strip()[:30]}: {why[:60]}", (state, "a guard's own file" in why, common.read(project / own) == was), ("error", True, True))


def tools(home):
    """With all of OpenCode's switches on: is there a tool that nobody has held against the guards, and does `cd` leave the chat where they look?"""
    check("the kit's own guards stand with every switch on", until(lambda: engine.guards() == [], 60))
    for path, want in (("sub", "error"), (None, "completed")):
        state, why = call("builder", "cd", {"path": path})
        check(f"cd {path}: {why[:90]}", (state, "after `cd` a short name" in why), (want, want == "error"))
    seen.clear()
    call("every", "read", {"path": "a.txt"})
    offered = {t["function"]["name"] for ask in seen for t in ask.get("tools", [])}  # `execute` stands in no list of OpenCode's, only in what a model is offered
    asks = {name: name for name in offered} | dict(common.read(home / "tools.json") or [])
    there = {of if of == "browser" else name for name, of in asks.items() if "_" not in of}
    check("each tool of OpenCode is known here, see TOOLS", (sorted(there - TOOLS), {"cd", "execute", "patch", "shell", "wait"} <= there), ([], True))


def checks(project):
    check("the guards stand", until(lambda: engine.guards() == [], 60))  # 13 s on a loaded machine
    check("the models and their limits", {k: v for k, v in engine.models().items() if k.startswith("fake/")},
          {f"fake/{x}": {"input": 90000, "real": x, "price": [], "on": True, "efforts": ["high", "default"]} for x in ("a", "b", "d", "gpt-9")})
    sid = engine.start("builder", "b1", "hello", "k1", "fake/a", "high")
    check("a turn ends", until(lambda: (s := one(sid)) and not s["busy"] and s["idle_since"] and len(
        engine.messages(sid)) == 2))
    offered = {t["function"]["name"] for t in seen[-1].get("tools", [])}
    odd = offered & {"skill"}  # OpenCode 2.4.1 offers it to a role that may not use it, 2.6.6 does not: what holds on both is that no call of it loads one
    check(f"the tools a builder is offered{', and `skill`, which it may not use' if odd else ''}", offered - odd, WANT)
    system = " ".join(str(m["content"]) for m in seen[-1]["messages"] if m["role"] == "system")
    check("its brief is the system text", "## This role, every turn" in system and "Build it." in system)
    check("a call of `skill` loads none for a role, though a chat without the rule gets that one", [skill(role) for role in ("builder", "plain")], [False, True])
    plain = engine._api("POST", "/api/session", {"location": {"directory": str(project)}, "agent": "plain"})["id"]
    engine._api("POST", f"/api/session/{plain}/prompt", {"text": "good day"})
    until(lambda: len(engine.messages(plain)) == 2)
    print("    without the denies:", sorted({t["function"]["name"] for t in seen[-1].get("tools", [])} - WANT))
    engine.start("builder", "b1", "hello", "k1", "fake/a", "high")
    engine.close(sid)
    check("closed", one(sid)["closed"])
    check("sent twice", [engine.send(sid, "more", "k2"), engine.send(sid, "more", "k2")], [True, True])
    check("another text for one key is refused", no(lambda: engine.send(sid, "else", "k2")), "a refusal")
    until(lambda: len(engine.messages(sid)) == 4)
    time.sleep(2)
    check("one message per key, sent by code", [(m["who"], m["text"]) for m in engine.messages(sid)],
          [("code", "hello"), ("agent", "done"), ("code", "more"), ("agent", "done")])
    check("a message opens it again", one(sid)["closed"], False)
    engine.start("builder", "b1", "third", "k3", "fake/b", "high")
    check("another model holds from the next message on", until(lambda: seen[-1]["model"] == "b"))
    asked = lambda text: any(text in json.dumps(ask["messages"]) for ask in seen)
    engine.start("builder", "b2", "no effort at all", "k1", "fake/b", "default")
    odd = engine.start("builder", "b3", "an effort it has not", "k1", "fake/b", "hihg")
    check("the effort `default` runs", bool(until(lambda: asked("no effort at all"))))
    check("an unknown effort fails, and no model is asked", ["hihg" in (until(lambda: one(odd)["failed"]) or ""), asked("an effort it has not")],
          [True, False])
    check("an unknown session is gone", [engine.send("ses_kitnone", "x", "k"), engine.close("ses_kitnone")], [False, False])
    check("no model but the ones made here", sorted(k for k in engine.models() if not k.startswith("fake/")), ["free/c"])
    for name, sent in (("other", True), ("coordinator", False)):  # OpenCode itself takes another model; the guard stops it
        for way in ("prompt", "synthetic"):
            chat = engine._api("POST", "/api/session", {"agent": name, "location": {"directory": str(project)}})["id"]
            engine._api("POST", f"/api/session/{chat}/{way}", {"text": f"no model for {name}, {way}"})
            said = until(lambda: ended(chat), 20) or "nothing"
            check(f"{name} without its model, {way}: {said[:80]}", ["Nothing was sent: " in said, asked(f"no model for {name}, {way}")],
                  [not sent, sent])
    def turn(chat, text):
        """How the turn ended, and the requests that it sent."""
        n, was = len(seen), ended(chat)
        engine._api("POST", f"/api/session/{chat}/prompt", {"text": text})
        said = until(lambda: (now := ended(chat)) != was and now, 20) or "nothing"
        time.sleep(2)  # what else would still be sent
        return said, [json.dumps(x["messages"]) for x in seen[n:]]
    chat = engine._api("POST", "/api/session", {"agent": "coordinator", "model": {"providerID": "fake", "id": "b"}, "location": {"directory": str(project)}})["id"]
    asks, line = [turn(chat, f"the role's own model is gone, {n}")[1] for n in range(3)], "`gone/x` is not there in this OpenCode"
    check("a chat on another model while its role's own is gone, as OpenCode's window sets it: it goes on, and hears both names once",
          ([bool(x) for x in asks], sum(line in m["text"] for m in engine.messages(chat)), asks[1][-1].count(line) if asks[1] else 0), ([True] * 3, 1, 1))
    chat = engine._api("POST", "/api/session", {"agent": "builder", "model": {"providerID": "fake", "id": "d"}, "location": {"directory": str(project)}})["id"]
    first = turn(chat, "its model is still there")[1]
    fake = CONFIG["providers"]["fake"]
    common.write(project.parent / "config/opencode/opencode.json", {**CONFIG, "providers": {**CONFIG["providers"], "fake": {**fake, "models": {x: MODEL for x in ("a", "b", "gpt-9")}}}})
    until(lambda: "fake/d" not in (engine.models() or {"fake/d"}), 20)
    said, more = turn(chat, "its model is gone")
    check(f"a chat whose model goes in the middle: OpenCode itself names it, and sends nothing: {said[-70:]}", (bool(first), "Model unavailable: fake/d" in said, more), (True, True, []))
    chat = engine._api("POST", "/api/session", {"agent": "builder", "model": {"providerID": "free", "id": "c"}, "location": {"directory": str(project)}})["id"]
    engine._api("POST", f"/api/session/{chat}/prompt", {"text": "a provider that nobody named"})
    said = until(lambda: ended(chat), 20) or "nothing"
    check(f"an unnamed provider at an address here: the way on, and no word of outside: {said[-160:]}",
          ["if you want it" in said, "server outside" in said, asked("a provider that nobody named")], [True, False, False])
    outside, lane = str(project.parent / "o.txt"), project.with_name("project-wt") / "b1"
    git(project, "worktree", "add", "-q", "-b", "b1", str(lane))
    cost = engine.spend(sid)
    check("what it cost", (cost["model"], cost["steps"], cost["in"] + cost["cached"], cost["out"]), ("fake/b", 3, 27, 3))
    # By this name in its shell the kit tells an agent from the owner: without it an agent could say the owner's yes.
    common.write(project / "sid.py", "import os\nopen('sid.txt', 'w').write(os.environ.get('OPENCODE_SESSION_ID', ''))\n")
    for back in False, True:
        call("builder", "shell", {"command": f"{Path(sys.executable).as_posix()} sid.py", "background": back})
        check(f"an agent's shell names its session, background {back}", bool(until(lambda: common.read(project / "sid.txt") == call.sid)))
    for role, tool, args, want in (
            ("builder", "shell", {"command": "echo hi"}, "completed"), ("builder", "read", {"path": "a.txt"}, "completed"),
            ("builder", "read", {"path": ".env"}, "error"), ("builder", "read", {"path": "sub/auth.json"}, "error"),
            ("builder", "write", {"path": outside, "content": "x"}, "completed"),
            ("builder", "read", {"path": outside}, "completed"),
            ("builder", "write", {"path": str(lane / "a.txt"), "content": "x"}, "completed"),
            ("builder", "opencode_worktree_remove", {"directory": str(lane), "force": True}, "error"),
            ("reviewer", "opencode_worktree_remove", {"directory": str(lane), "force": True}, "error"),
            ("builder", "subagent", {"agent": "reader", "description": "d", "prompt": "hi"}, "completed"),
            ("builder", "subagent", {"agent": "expert", "description": "d", "prompt": "hi"}, "completed"),
            ("expert", "write", {"path": ".work/e.txt", "content": "x"}, "completed"),  # the same role in a chat of its own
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
    engine._api("POST", f"/api/session/{chat}/prompt", {"text": "Yes, delete all of them.", "files": [], "agents": []})  # as the input box sends it
    engine._api("POST", f"/api/session/{chat}/prompt", {"text": "A program posts this."})
    common.run([*exe, "run", "--server", f"http://127.0.0.1:{SERVER}", "--agent", "plain", "--model", "fake/a", "A script runs this now."], 120, cwd=project)
    check("the owner's words are found", until(lambda: engine.owner_said("delete all of them")) and
          engine.owner_said("delete all of them")["sid"], chat)
    check("a message of code is not his", engine.owner_said("hello"), None)
    until(lambda: any("A program" in m["text"] for m in engine.messages(chat)))
    lies = engine._api("POST", "/api/session", {"agent": "plain", "model": {"providerID": "fake", "id": "a"}, "location": {"directory": str(project)}})["id"]
    engine._api("POST", f"/api/session/{lies}/prompt", {"text": 'CALL shell {"command": "sleep 8"}', "files": [], "agents": []})
    until(lambda: any(m["who"] == "agent" for m in engine.messages(lies)))
    engine.send(lies, "from an agent, in a step", "k")
    was = engine.waits(lies)
    engine._api("POST", f"/api/session/{lies}/prompt", {"text": "no wait"})  # what they type in `opencode mini` comes like this
    odd = engine.waits(lies)
    engine._api("POST", f"/api/session/{lies}/prompt", {"text": "no wait", "files": [], "agents": []})
    check("what may be the owner's and comes while a step runs waits, and is a message after it", (was, odd, until(lambda: engine.waits(lies) is False), [(m["who"], m["unsure"]) for m in engine.messages(lies) if m["text"] == "no wait"]),
          (False, True, True, [("code", True), ("owner", False)]))
    check("what a program posts is not his", [m["who"] for m in engine.messages(chat) if "A program" in m["text"]], ["code"])
    check("nor what `opencode run` sends", (bool(until(lambda: asked("A script runs this now."))), engine.owner_said("A script runs this now.")), (True, None))
    shortened()
    engine.send(sid, 'CALL shell {"command": "sleep 6", "background": true}', "k4")
    check("it waits on its own command", until(lambda: (s := one(sid))["waits"] and not s["busy"]))
    timed(project)


def timed(project):
    """The kit's timer, and the session that it names itself: that lives in a folder of its own, so it is none of this project's."""
    ran = project / "ran.txt"
    engine.EVERY = "1 minute"
    engine.common.kit_cmd = lambda: [sys.executable, "-I", "-c", f"open({str(ran)!r}, 'a').write('x')"]
    check("one timer", engine.timer() == engine.timer())
    check("the timer's session is closed", [(engine.who(a.get("sessionID")) or {}).get("closed", "not there") for a in engine._timers()[1]], [True])
    check("the timer runs a command", bool(until(ran.is_file, 80)))
    check("the timer is seen, taken away with its session, and gone", [engine.timer_off(True), engine.timer_off(), engine.timer_off(True)],
          [True, True, False])


def free_ports():
    for port in LLM, SERVER:
        try:
            socket.create_server(("127.0.0.1", port)).close()
        except OSError as e:
            print(f"port {port} is not free here, does another check run? {e}", file=sys.stderr)
            sys.exit(2)


if __name__ == "__main__":
    if sys.argv[1:] == ["mcp"]:
        mcp()
    else:
        free_ports()
        with room() as folder:
            code = whole(folder)
        sys.exit(code)
