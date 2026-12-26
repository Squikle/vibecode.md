"""A second OpenCode for the tests of `kit restart`: a home, a service and a port of its own, with a model made here. No cost, and
the owner's OpenCode is not touched: `opencode service` finds its server by the files of its home, and this home has none but these."""
import contextlib
import http.server
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE), str(CORE / "engine/tests")]
import common  # noqa: E402
import kit  # noqa: E402
from engine import opencode as engine  # noqa: E402
from scratch import bare, git  # noqa: E402

OWNERS = 4096
MODEL = {"name": "a", "capabilities": {"tools": True, "input": ["text"], "output": ["text"]}, "limit": {"context": 100000, "input": 90000, "output": 8000}}
# A command that runs for so many seconds. A restart leaves its program running, so it looks each second whether its home still stands.
SLEEPER = '''import pathlib, sys, time
end, home = time.time() + int(sys.argv[1]), pathlib.Path(__file__).parent
while time.time() < end and (home / "on").exists():
    (home / f"runs-{sys.argv[1]}").write_text(str(time.time()))
    time.sleep(0.5)
'''
asked = []  # (when, the last words of each question to the model)


class Model(http.server.BaseHTTPRequestHandler):
    """Does what the last message says: `CALL <tool> <json>`, then `done`. `SLOW`: answers after 40 s."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        last = json.loads(self.rfile.read(int(self.headers["content-length"])))["messages"][-1]
        said = last["content"] if isinstance(last["content"], str) else " ".join(p.get("text", "") for p in last["content"])
        asked.append((time.time(), said))
        if "SLOW" in said.splitlines()[-1:] or said.startswith("SLOW"):
            time.sleep(40)
        word, _, rest = said[5:].partition(" ") if said.startswith("CALL ") and last["role"] != "tool" else ("", "", "")
        delta = {"content": "done"} if not word else {"tool_calls": [{"index": 0, "id": f"c{len(asked)}", "type": "function", "function": {"name": word, "arguments": rest}}]}
        with contextlib.suppress(OSError):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for choice in ({"delta": {"role": "assistant", **delta}, "finish_reason": None}, {"delta": {}, "finish_reason": "tool_calls" if word else "stop"}):
                self.wfile.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "a", "choices": [{"index": 0, **choice}],
                                                         "usage": {"prompt_tokens": 9, "completion_tokens": 1, "total_tokens": 10}}).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")


def free():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def until(true, seconds=40):
    end = time.monotonic() + seconds
    while not (got := true()) and time.monotonic() < end:
        time.sleep(0.4)
    return got


class Second:
    """Two projects, `one` and `two`, and the service over them. `pid`: this OpenCode's, the only one that is ever ended here."""

    def __init__(self, home, prepare=lambda project: None):
        self.home, self.port, llm = home, free(), free()
        assert OWNERS not in (self.port, llm)
        kit.no_box()
        self.exe = engine._exe()
        bare()
        for name in ("DATA", "CONFIG", "STATE", "CACHE"):
            os.environ[f"XDG_{name}_HOME"] = str(home / name.lower())
        os.environ.update(OPENCODE_DISABLE_FREE_MODELS="1", OPENCODE_DISABLE_AUTOUPDATE="1", HTTPS_PROXY="http://127.0.0.1:9",
                          HTTP_PROXY="http://127.0.0.1:9", NO_PROXY="127.0.0.1,localhost")
        common.write(home / "config/opencode/opencode.json", {"model": "fake/a", "small_model": "fake/a", "providers": {"fake": {
            "package": "@opencode/ai/providers/openai-compatible", "settings": {"baseURL": f"http://127.0.0.1:{llm}/v1", "apiKey": "x"}, "models": {"a": MODEL}}},
            "permissions": [{"action": "*", "resource": "*", "effect": "allow"}]})
        for name in ("one", "two"):
            (home / name).mkdir()
            git(home / name, "init", "-q", "-b", "main")
            common.write(home / name / ".gitignore", ".work/\n")
            git(home / name, "add", "-A")
            git(home / name, "commit", "-q", "-m", "x")
        common.write(home / "sleeper.py", SLEEPER)
        common.write(home / "on", "")
        prepare(home / "one")
        os.chdir(home / "one")
        threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", llm), Model).serve_forever, daemon=True).start()
        assert self.oc("service", "status") == "stopped", "this home has a server: not mine"
        self.oc("service", "set", "port", str(self.port))
        said = self.oc("service", "start")
        assert said.endswith(f":{self.port}"), said
        print(f"second OpenCode: pid {self.pid()}, port {self.port}", flush=True)

    def oc(self, *args):
        assert os.environ["XDG_STATE_HOME"] == str(self.home / "state")
        done = common.run([*self.exe, *args], 90, cwd=self.home)
        return (done.stdout + done.stderr).strip()

    def server(self):
        return common.read(self.home / "state/opencode/service.json") or {}

    def pid(self):
        return self.server().get("pid")

    def new(self, sid, text, project="one", **more):
        engine._api("POST", "/api/session", {"id": sid, "title": sid[4:], "location": {"directory": str(self.home / project)}, "model": {"providerID": "fake", "id": "a"}, **more})
        self.types(sid, text)

    def types(self, sid, text):
        """The owner's own words, as the input box sends them: without `files` and `agents` they are a program's, and no yes."""
        engine._api("POST", f"/api/session/{sid}/prompt", {"text": text, "files": [], "agents": []})

    def rows(self, sql, *args):
        with engine.database() as db:
            return [dict(r) for r in db.execute(sql, args)]

    def told(self, sid):
        """What code said to this session, in order."""
        return [json.loads(r["data"]).get("text", "") for r in self.rows("select data from session_message where session_id = ? and type = 'synthetic' order by seq", sid)]

    def answered(self, sid):
        """What the last command of this session said."""
        rows = self.rows("select data from session_part where session_id = ? and type = 'tool' order by time_created desc limit 1", sid)
        return "\n".join(x.get("text", "") for x in json.loads(rows[0]["data"])["state"].get("content") or []) if rows else "nothing: no command ran"

    def sleep(self, seconds):
        return f'{"& " * common.WIN}"{Path(sys.executable).as_posix()}" "{(self.home / "sleeper.py").as_posix()}" {seconds}'

    def still_runs(self, seconds):
        time.sleep(1.5)
        return time.time() - (self.home / f"runs-{seconds}").stat().st_mtime < 1.4  # not its text: it is empty for a moment at each write

    def stop(self):
        self.oc("service", "stop")
        (self.home / "on").unlink()
