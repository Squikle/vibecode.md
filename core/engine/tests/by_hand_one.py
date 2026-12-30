"""`one-at-a-time/index.js`, and what the kit's own senders do (`turns.py`), in a second OpenCode with its own home and a model made here: `python3 -I -X utf8 <this file>`, no cost. Exit as `by_hand.py`.
`update_check.py` runs it on the next OpenCode: that hook is marked experimental there. The owner's OpenCode is not touched. Behind the file's name:
`without`, the same with no plug-in and nothing sent as waiting, to see what it cures; the names of scenes, for those alone.
A chat is told as a row: what went in, `a` for a step that called a tool, `A` for the answer that ended a turn."""
import base64
import contextlib
import http.server
import json
import os
import re
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parents[1]), str(HERE)]
import by_hand as b  # noqa: E402
import by_hand_own as own  # noqa: E402
import common  # noqa: E402
from branch import say  # noqa: E402
from engine import opencode as engine  # noqa: E402
from tick import run  # noqa: E402

b.LLM, b.SERVER = 4278, 4279  # its own, so that it runs beside the other checks
STEP_S = 0.6  # the made-up model thinks so long
CUT_S = 3  # and so long over a summary
PLUGIN = "tools/kit/engine/one-at-a-time"
OFF = ".work/one-at-a-time.off"
CONFIG = {"model": "fake/a", "small_model": "fake/a", "permissions": [{"action": "*", "resource": "*", "effect": "allow"}],
          "providers": {"fake": {**b.PROVIDER, "settings": {**b.PROVIDER["settings"], "baseURL": "http://model.example/v1"}, "models": {"a": b.MODEL}}}}
MARKS = re.compile(r"WORK \d+|USER-\w+|RESULT-\w+|SAY-\w+")
SECRET = "made-up-pass" + "word-7413"
passed = []  # what the proxy was asked for: (address, login)
did = {}  # {an order: how many of its tools were through when the model was last asked}
cuts = []  # of each summary: when it was asked for, then when it was there


def text(message):
    said = message.get("content")
    return said if isinstance(said, str) else " ".join(p.get("text", "") for p in said or [])


class Model(http.server.BaseHTTPRequestHandler):
    """`WORK <n>`: n steps that call a tool, then an answer. `kid=<name>`: the first steps start an agent, whose answer is `RESULT-<name>`.
    `full=<n>`: after n steps its window is full. All else is answered at once."""

    def log_message(self, *_):
        pass

    def do_POST(self):
        ask = json.loads(self.rfile.read(int(self.headers["content-length"])))
        messages = ask["messages"]
        last, call, say, used = text(messages[-1]), None, "done", 9
        begun = max((i for i, m in enumerate(messages) if m["role"] == "user" and "WORK " in text(m)), default=None)
        kid = next((m for m in messages if m["role"] == "user" and "KID-" in text(m)), None)
        if "You MUST summarize" in last and "<conversation-checkpoint>" not in last:  # not the chat that goes on: it begins with the summary
            cuts.append(time.monotonic())
            time.sleep(CUT_S)
            say = last.partition("<template>")[2].partition("</template>")[0] + "\nWAS-CUT WORK 3\n"  # it wants its own headings back; what is left to do stands in it
            cuts.append(time.monotonic())
        elif kid:
            time.sleep(STEP_S)
            say = "RESULT-" + re.search(r"KID-(\w+)", text(kid))[1]
        elif begun is not None and ask.get("tools"):
            order = text(messages[begun])
            n, kids = sum(m["role"] == "tool" for m in messages[begun:]), re.findall(r"kid=(\w+)", order)
            did[order] = n
            time.sleep(STEP_S)
            if (full := re.search(r"full=(\d+)", order)) and int(full[1]) == n and "WAS-CUT" not in order:
                used = 95000
            if n < len(kids):
                call = "subagent", {"agent": "reader", "description": kids[n], "prompt": f"KID-{kids[n]}"}
            elif n < int(re.findall(r"WORK (\d+)", order)[-1]):
                call = "read", {"path": "a.txt"}
        delta = {"content": say} if not call else {"tool_calls": [{"index": 0, "id": f"c{time.time_ns()}", "type": "function", "function": {"name": call[0], "arguments": json.dumps(call[1])}}]}
        usage = {"prompt_tokens": used, "completion_tokens": 1, "total_tokens": used + 1}
        with contextlib.suppress(OSError):
            self.send_response(200)
            self.send_header("content-type", "text/event-stream")
            self.end_headers()
            for choice in ({"delta": {"role": "assistant", **delta}, "finish_reason": None}, {"delta": {}, "finish_reason": "tool_calls" if call else "stop"}):
                self.wfile.write(b"data: " + json.dumps({"id": "x", "object": "chat.completion.chunk", "model": "a", "choices": [{"index": 0, **choice}], "usage": usage}).encode() + b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")


class Proxy(Model):
    """The surroundings name it for every address. The made-up model has one that only the proxy knows, so its calls show that it is used."""

    def do_POST(self):
        passed.append((self.path, self.headers.get("authorization")))
        super().do_POST()

    def do_GET(self):
        passed.append((self.path, self.headers.get("authorization")))
        self.send_error(502)

    do_PATCH = do_CONNECT = do_GET


class World:
    """The made-up project and its server."""

    def __init__(self, home, plugin):
        self.home, self.project, self.proc, self.at = home, home / "project", None, None
        self.file = home / "state/opencode/service.json"
        self.passwords = {SECRET}  # of each server that ran here
        common.write(home / "config/opencode/opencode.json", CONFIG)
        for path, said in {"a.txt": "x\n", **{f".opencode/agents/{name}.md": f"---\ndescription: x\nmode: {mode}\nmodel: fake/a\n---\nx\n" for name, mode in
                              (("coordinator", "primary"), ("product", "primary"), ("reader", "subagent"))}}.items():
            common.write(self.project / path, said)
        b.git(self.project, "init", "-q", "-b", "main")
        b.git(self.project, "commit", "-q", "--allow-empty", "-m", "x")
        os.chdir(self.project)
        if plugin:
            at = self.project / PLUGIN
            common.write(at / "index.js", common.read(common.HERE / "engine/one-at-a-time/index.js"))
            common.write(self.project / ".opencode/opencode.jsonc", {"plugins": [str(at)]})
        self.start()

    def start(self):
        self.proc = own.serve(self.home)  # a service, as the owner's runs: only such a one takes a cut turn up again
        self.at = engine.lives()
        self.passwords.add(self.at["password"])

    def start_unlisted(self):
        """A server that OpenCode's own file does not name. One that it names ends by itself once that file is broken."""
        self.at = {"url": f"http://127.0.0.1:{b.SERVER}", "password": SECRET}
        with open(self.home / "server.log", "ab") as log:
            self.proc = subprocess.Popen([*engine._exe(), "serve", "--port", str(b.SERVER)], cwd=self.project, stdout=log, stderr=log, stdin=subprocess.DEVNULL,
                                         env={**os.environ, "OPENCODE_SERVER_PASSWORD": SECRET, "OPENCODE_PASSWORD": SECRET})

        def up():
            with contextlib.suppress(common.Refused):
                return engine._ask(self.at, "GET", "/api/session/active", None).returncode == 0
        b.until(up, 40)

    def ask(self, method, path, body=None):
        done = engine._ask(self.at, method, path, None if body is None else json.dumps(body))
        if done.returncode:
            raise SystemExit(f"{method} {path}: {done.stdout[:300]}{done.stderr}")
        return json.loads(done.stdout or "{}").get("data")

    def chat(self, words, agent="coordinator"):
        sid = self.ask("POST", "/api/session", {"title": "x", "agent": agent, "location": {"directory": str(self.project)}})["id"]
        self.user(sid, words)
        return sid

    def user(self, sid, words):
        self.ask("POST", f"/api/session/{sid}/prompt", {"text": words, "files": [], "agents": []})

    def result(self, sid, *names):
        """In the form in which OpenCode hands one in: the scene `mix` has two real ones."""
        for name in names:
            self.ask("POST", f"/api/session/{sid}/synthetic", {"text": f"RESULT-{name}", "description": name, "metadata": {"source": "subagent", "agent": "reader", "childID": f"ses_{name}", "state": "completed"}})

    def stop(self, sid):
        self.ask("POST", f"/api/session/{sid}/interrupt", {})

    def row(self, sid):
        with engine.database() as db:
            kept = db.execute("select type, data from session_message where session_id = ? and type in ('user', 'synthetic', 'assistant') order by seq", (sid,)).fetchall()
        return [("A" if json.loads(data).get("finish") == "stop" else "a") if kind == "assistant" else " ".join(MARKS.findall(json.loads(data).get("text") or "")) or kind for kind, data in kept]

    def steps(self, sid, n):
        """Waits until that many steps with a tool are through or run."""
        b.until(lambda: self.row(sid).count("a") >= n, 30)

    def waiting(self, sid):
        with engine.database() as db:
            return db.execute("select count(*) from session_inbox where session_id = ?", (sid,)).fetchone()[0]

    def rests(self, sid, still=1.5):
        """The whole row, once nothing went on in that chat for so long."""
        since = [None]

        def quiet():
            busy = sid in (self.ask("GET", "/api/session/active") or {})
            since[0] = None if busy else since[0] or time.monotonic()
            return since[0] and time.monotonic() - since[0] > still
        b.until(quiet, 60)
        return self.row(sid)

    def log(self):
        return "\n".join(p.read_text(encoding="utf-8", errors="replace") for p in self.home.rglob("*.log"))


def each_alone(row, *names):
    """Each of these results is there once, behind an answer that ended a turn, with nothing beside it."""
    return [name for name in names if row.count(f"RESULT-{name}") != 1 or row[row.index(f"RESULT-{name}") - 1] != "A" or row[row.index(f"RESULT-{name}") + 1:][:1] not in (["a"], ["A"])] == []


def told(row):
    return " ".join(row)


def agent_says(by, sid, words, *more):
    """`kit say`, from the chat `by`."""
    with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": by}), contextlib.redirect_stdout(None):
        say.say(sid, words, *more)


def program_says(sid, key, words):
    """A tick tells it, by the key that its rule gives it."""
    done = run.Tick().do(types.SimpleNamespace(engine=engine, chat=sid), ("tell", words), f"{key}@{time.time_ns()}", words)
    if done != (0, ""):
        raise SystemExit(f"{key}: {done}")


def senders(w):
    """Each kind of news in one turn of 9 steps, by the code that sends it, and the user's words."""
    by = w.chat("hello", "product")
    w.rests(by)
    sid = w.chat("WORK 9")
    for step, act in enumerate((lambda: agent_says(by, sid, "SAY-agent"), lambda: program_says(sid, "watch:x:1", "SAY-program"), lambda: w.result(sid, "one"), lambda: program_says(sid, "breaker:a:c0de:idle", "SAY-stopped"),
                                lambda: agent_says(by, sid, "SAY-fyi", True), lambda: w.user(sid, "USER-b")), 1):
        w.steps(sid, step)
        act()
    b.check("what waits is counted, with who it is from, the oldest first", [x["by"] for x in engine.waiting(sid) or ()], ["product", "watch", "reader", "breaker", "product"])
    row = w.rests(sid)
    turn, after = row[:row.index("A")], row[row.index("A"):]
    b.check(f"news of agents and programs in a turn: only the user's words go into it: {told(row)}", [x for x in turn if x != "a"], ["WORK 9", "USER-b"])
    b.check("each of the others has a turn of its own behind it, the oldest first", after, ["A", "SAY-agent", "A", "SAY-program", "A", "RESULT-one", "A", "SAY-stopped", "A", "SAY-fyi", "A"])
    b.check("and nothing waits any more", engine.waiting(sid), [])
    program_says(sid, "watch:x:2", "SAY-rest")
    b.check("news wakes a chat that rests", w.rests(sid)[-2:], ["SAY-rest", "A"])


def main_broke(w):
    sid = w.chat("WORK 5")
    w.steps(sid, 1)
    program_says(sid, "watch:x:1", "SAY-held")
    program_says(sid, "breaker:main:c0de:red:1", "SAY-main")
    row = w.rests(sid)
    b.check(f"a broken main goes into the turn, what came before it waits on: {told(row)}", ("SAY-main" in row[:row.index("A")], row[row.index("A"):]), (True, ["A", "SAY-held", "A"]))


def mix(w):
    """Two agents that OpenCode itself starts and reports, and a message of the user, in one turn of 8 steps."""
    sid = w.chat("WORK 8 kid=one kid=two")
    w.steps(sid, 5)
    w.user(sid, "USER-b")
    row = w.rests(sid)
    b.check(f"two agents end in the middle of a turn: each result has a turn of its own: {told(row)}", (each_alone(row, "one", "two"), w.waiting(sid)), (True, 0))
    b.check("and the user's message went in at the next step", row.index("USER-b") < row.index("A"))


def rest(w):
    sid = w.chat("hello")
    w.rests(sid)
    w.result(sid, "late")
    row = w.rests(sid)
    b.check(f"a result wakes a chat that rests: {told(row)}", row[-2:], ["RESULT-late", "A"])


def answering(w, steps, act, early=()):
    """`act` while the last answer is being written."""
    order = f"WORK {steps} in chat {time.time_ns()}"
    sid = w.chat(order)
    if early:
        w.steps(sid, 1)
        w.result(sid, *early)
    b.until(lambda: did.get(order) == steps)
    act(sid)
    return w.rests(sid)


def tail(w):
    row = answering(w, 2, lambda sid: w.result(sid, "p", "q"))
    b.check(f"two results while the last answer is written: a turn each: {told(row)}", each_alone(row, "p", "q"))
    row = answering(w, 2, lambda sid: (w.result(sid, "p"), w.user(sid, "USER-b")))
    b.check(f"a result and the user's message there: the message alone, then the result: {told(row)}", (each_alone(row, "p"), row[-4:]), (True, ["USER-b", "A", "RESULT-p", "A"]))
    row = answering(w, 3, lambda sid: w.result(sid, "p", "q"), ["early"])
    b.check(f"one waits already, two more come there: a turn each, the oldest of the new ones first: {told(row)}", (each_alone(row, "early", "p", "q"), row.index("RESULT-p") < row.index("RESULT-early") < row.index("RESULT-q")), (True, True))


def halt(w):
    sid = w.chat("WORK 30")
    w.steps(sid, 1)
    w.result(sid, "one", "two")
    w.steps(sid, 4)
    w.stop(sid)
    row = w.rests(sid)
    b.check(f"stop while two wait: both still wait: {told(row)}", ("RESULT-one" in row, w.waiting(sid)), (False, 2))
    w.result(sid, "third")  # the stopped work stands in the chat, so the made-up model goes on with it
    b.until(lambda: w.row(sid).count("a") > 6, 20)
    w.user(sid, "WORK 1")
    row = w.rests(sid)
    b.check(f"a third one wakes the chat, and none is lost or comes twice: {told(row)}", ([row.count(f"RESULT-{x}") for x in ("one", "two", "third")], w.waiting(sid)), ([1, 1, 1], 0))
    b.check("and no two came together", not re.search(r"RESULT-\w+ (RESULT|USER)", told(row)))


def edge(w):
    """Results that land in the last step with a tool, in the last answer and behind it, in twelve chats at once: never an empty step."""
    some = [w.chat("WORK 2") for _ in range(12)]

    def one(n):
        w.steps(some[n], 1)
        time.sleep(STEP_S * n / 5)
        w.result(some[n], f"e{n}")
    threads = [threading.Thread(target=one, args=(n,)) for n in range(12)]
    [x.start() for x in threads], [x.join() for x in threads]
    rows = [w.rests(sid) for sid in some]
    b.check("twelve results around the end of a turn: each has a turn of its own", [told(row) for n, row in enumerate(rows) if not each_alone(row, f"e{n}")], [])
    b.check("and there was no step with nothing new", [told(row) for row in rows if re.search(r"A A", told(row))], [])


def cut(w):
    cuts.clear()
    sid = w.chat("WORK 6 full=3")
    w.steps(sid, 1)
    w.result(sid, "before")
    b.until(lambda: cuts, 30)
    w.result(sid, "during")
    b.check("a result comes while the summary is written", len(cuts), 1)
    b.until(lambda: len(cuts) == 2, 30)
    w.result(sid, "behind")
    row = w.rests(sid, 3)
    b.check(f"the chat is shortened in the middle of a turn: the work goes on to its end, 4 steps and 3 more: {told(row)}", ("compaction" in kinds(sid), row[:row.index("A")]), (True, ["WORK 6", *"a" * 7]))
    b.check("and each of the three results has a turn of its own behind it", each_alone(row, "before", "during", "behind"))


def kinds(sid):
    with engine.database() as db:
        return [r[0] for r in db.execute("select type from session_message where session_id = ? order by seq", (sid,))]


def switch(w):
    sid = w.chat("WORK 12")
    w.steps(sid, 1)
    w.result(sid, "held")
    w.steps(sid, 3)
    common.write(w.project / OFF, "")
    w.result(sid, "free")
    program_says(sid, "watch:x:1", "SAY-free")
    w.steps(sid, 6)
    (w.project / OFF).unlink()
    w.result(sid, "again")
    row = w.rests(sid)
    b.check(f"switched off between two steps, then on: only what came between goes in at once: {told(row)}", ([x in told(row[:row.index("A")]) for x in ("RESULT-free", "SAY-free")], each_alone(row, "held", "again")), ([True, True], True))


def other(w):
    sid = w.chat("WORK 5", "product")
    w.steps(sid, 1)
    w.result(sid, "one")
    row = w.rests(sid)
    b.check(f"another role is left alone: {told(row)}", row.index("RESULT-one") < row.index("A"))


def broken(w):
    common._kill_tree(w.proc)
    w.file.unlink(missing_ok=True)
    w.start_unlisted()
    for what, said, word in (("is not there", None, "server-file"), ("is half written", '{"password": "%s", "pid"' % SECRET, "server-file"),
                             ("names another process", json.dumps({**w.at, "pid": 1}), "other-server")):
        if said:
            w.file.write_text(said, encoding="utf-8")
        sid = w.chat("WORK 5")
        w.steps(sid, 1)
        w.result(sid, "one")
        row = w.rests(sid)
        b.check(f"OpenCode's own file {what}: the result goes in at once: {told(row)}", (row.count("RESULT-one"), "RESULT-one" in row[:row.index("A")]), (1, True))
        b.check("and the log says why, once", len(re.findall(rf"\[one-at-a-time\] {sid}: {word}", w.log())), 1)
    b.check("no piece of the password in the log", [x for x in (SECRET, SECRET[:12]) if x in w.log()], [])
    common._kill_tree(w.proc)
    w.file.unlink()
    w.start()


def killed(w):
    sid = w.chat("WORK 9")
    w.steps(sid, 1)
    w.result(sid, "one", "two")
    program_says(sid, "watch:x:1", "SAY-kept")
    w.steps(sid, 4)
    common._kill_tree(w.proc)
    time.sleep(1)
    w.start()
    row = w.rests(sid, 4)
    b.check(f"the server is killed while three wait: the turn is taken up again, then each has its own: {told(row)}", (each_alone(row, "one", "two"), told(row).count("A SAY-kept A"), w.waiting(sid)), (True, 1, 0))


SCENES = {f.__name__: f for f in (senders, main_broke, mix, rest, tail, halt, edge, cut, switch, other, broken, killed)}


def main(home, *words):
    b.bare()
    for name in ("DATA", "CONFIG", "STATE", "CACHE"):
        os.environ[f"XDG_{name}_HOME"] = str(home / name.lower())
    os.environ.update(OPENCODE_DISABLE_FREE_MODELS="1", OPENCODE_DISABLE_AUTOUPDATE="1", HTTPS_PROXY="http://127.0.0.1:9", HTTP_PROXY=f"http://127.0.0.1:{b.LLM}", NO_PROXY="")
    threading.Thread(target=http.server.ThreadingHTTPServer(("127.0.0.1", b.LLM), Proxy).serve_forever, daemon=True).start()
    engine._awake = lambda: None  # no guards in this home, and nothing here is about them
    if "without" in words:
        engine.holds = lambda sid: False
    world = World(home, "without" not in words)
    try:
        for name in [x for x in words if x in SCENES] or SCENES:
            began = time.monotonic()
            SCENES[name](world)
            print(f"    {name}: {time.monotonic() - began:.0f} s", flush=True)
        ours = [path for path, login in passed if f":{b.SERVER}" in path or "/api/" in path or (login or "").startswith("Basic")]
        b.check(f"a proxy in the surroundings, which saw {len(passed)} calls, saw none to OpenCode's server", (len(passed) > 0, ours), (True, []))
        said = world.log()
        b.check("no login of a server that ran here in the log, neither plain nor as it is sent",
                [any(x in said for x in (word, base64.b64encode(f"opencode:{word}".encode()).decode())) for word in world.passwords if word], [False] * len(world.passwords))
    finally:
        common._kill_tree(world.proc)
        print(*[x for x in world.log().splitlines() if "one-at-a-time" in x][:20], sep="\n")


if __name__ == "__main__":
    b.free_ports()
    with b.room() as folder:
        main(folder, *sys.argv[1:])
    sys.exit(1 if b.red else 0)
