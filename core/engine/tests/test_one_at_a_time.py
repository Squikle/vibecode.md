"""`one-at-a-time/index.js`: what waits longer, for whom, and what happens when it cannot look. OpenCode here is a stand-in, its server too; that the real one
does the rest was tried with `by_hand_one.py`."""
import ast
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import common

PLUGIN = common.HERE / "engine/one-at-a-time/index.js"
RUN = """import { createServer } from "node:http"
import { existsSync, readFileSync, rmSync, writeFileSync } from "node:fs"
const { plugin } = await import(process.argv[2])
const { steps, chats, file, off, says, server: how } = JSON.parse(readFileSync(0, "utf8"))
const calls = [], hooks = {}, asked = []
let inbox = []
const server = createServer((ask, answer) => {
  let body = ""
  ask.on("data", (x) => { body += x }).on("end", () => {
    calls.push([ask.method, ask.url, ask.headers.authorization, body])
    const id = ask.url.split("/inbox/")[1], [status, text] = how[id ?? "list"] ?? [200]
    if (status === 0) return // it never answers
    if (id && status < 300) inbox = inbox.map((x) => (x.id === id ? { ...x, ...JSON.parse(body) } : x))
    answer.writeHead(status, status === 302 ? { location: "/elsewhere" } : {}).end(text ?? (id ? "" : JSON.stringify({ data: inbox })))
  })
})
await new Promise((ok) => server.listen(0, "127.0.0.1", ok))
if (says !== null) writeFileSync(file, says.replace("PORT", server.address().port).replace("PID", process.pid))
const get = async ({ sessionID }) => { asked.push(sessionID); if (!chats[sessionID]) throw new Error("no such chat"); return chats[sessionID] }
await plugin({ file, off }).setup({ tool: { hook: async (name, f) => { hooks[name] = f } }, session: { get, hook: async (name, f) => { hooks[name] = f } } })
const out = [], began = Date.now()
for (const { chat, note, waits, switched } of steps) {
  switched ? writeFileSync(off, "") : rmSync(off, { force: true })
  inbox = waits ?? inbox
  for (const x of note ?? []) await hooks["execute.before"]({ sessionID: x, tool: "read", input: {} })
  await hooks["experimental.step"]({ sessionID: chat, first: false, messages: [] })
  out.push(inbox.filter((x) => x.delivery === "queue").map((x) => x.id))
}
server.closeAllConnections(), server.close()
console.log(JSON.stringify({ out, calls, asked, hooks: Object.keys(hooks), took: Date.now() - began }))"""
LOGIN = "made-up-pass" + "word-7413"
FILE = '{"id": "x", "url": "http://127.0.0.1:PORT", "pid": PID, "password": "%s"}' % LOGIN
CHATS = {"main": {"agent": "coordinator"}, "wrapped": {"data": {"agent": "coordinator"}}, "child": {"agent": "coordinator", "parentID": "ses_1"}, "product": {"agent": "product"}}


def item(name, delivery="steer"):
    """`r..`: a result of an agent; `u..`: the user's; `n..`: a notice of a program; `p..`: a page of the kit, which names no source; `t..`: the user's, and its text says it is a result."""
    kind, more = {"r": ("synthetic", {"metadata": {"source": "subagent"}}), "u": ("user", {}), "n": ("synthetic", {"metadata": {"source": "kit"}}), "p": ("synthetic", {}),
                  "t": ("user", {"metadata": {"source": "subagent"}})}[name[0]]
    return {"id": name, "type": kind, "delivery": delivery, "payload": {"text": "source: subagent", **more}}


def waits(names):
    """`r1 (r2)`: in brackets what stands in the queue already."""
    return [item(x.strip("()"), "queue" if x[0] == "(" else "steer") for x in names.split()]


class OneAtATime(unittest.TestCase):
    def run_it(self, *steps, says=FILE, server=None):
        """Each step: {"chat", "note": the chats a tool was called in before it, "waits", "switched": is it off}."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            done = subprocess.run([shutil.which("node"), "--input-type=module", "-e", RUN, "x", PLUGIN.as_uri()], capture_output=True, text=True, encoding="utf-8", timeout=60, input=json.dumps(
                {"steps": [{"chat": "main", **x} for x in steps], "chats": CHATS, "says": says, "server": server or {}, "file": str(Path(folder) / "service.json"), "off": str(Path(folder) / "x.off")}))
        self.assertEqual(done.returncode, 0, done.stderr)  # a hook that throws ends the turn
        self.assertNotIn(LOGIN[:8], done.stderr)
        return {**json.loads(done.stdout), "log": done.stderr.strip().splitlines()}

    def test_what_waits_longer(self):
        for what, names, goes_on, want in (
                ("the turn goes on: each result", "r1 r2", True, "r1 r2"), ("the turn goes on: one", "r1", True, "r1"),
                ("the turn goes on: the user's goes in", "u1 r1 u2", True, "r1"), ("the turn goes on: what else a program says goes in", "n1 p1 r1", True, "r1"),
                ("a turn begins with a result", "r1", False, ""), ("with several: the oldest starts it", "r1 r2 r3", False, "r2 r3"),
                ("with the user's message: that alone", "r1 u1 r2", False, "r1 r2"), ("with a notice: that alone", "n1 r1", False, "r1"),
                ("with several of the user's: all of them", "u1 u2", False, ""), ("nothing waits", "", True, ""),
                ("what is in the queue stays there", "(r1) r2", True, "r1 r2"), ("and lets a new one start the turn", "(r1) r2 r3", False, "r1 r3"), ("and starts none itself here", "(r1)", False, "r1"),
                ("a user's message that looks like a result", "t1 r1", True, "r1")):
            with self.subTest(what):
                got = self.run_it({"waits": waits(names), "note": ["main"] * goes_on})
                self.assertEqual((" ".join(got["out"][0]), got["log"]), (want, []))
                self.assertLessEqual({x[0] for x in got["calls"]}, {"GET", "PATCH"})

    def test_whose_chat_and_when(self):
        two = waits("r1 r2")
        got = self.run_it({"chat": "wrapped", "note": ["wrapped"], "waits": two}, {"chat": "child", "note": ["child"], "waits": two}, {"chat": "product", "note": ["product"], "waits": two},
                          {"note": ["product"], "waits": two},  # a tool of another chat says nothing of this one
                          {"note": ["main"], "waits": two, "switched": True}, {"waits": two}, {"note": ["main"], "waits": two}, {"waits": two})
        self.assertEqual(got["out"], [["r1", "r2"], [], [], ["r2"], [], ["r2"], ["r1", "r2"], ["r2"]])
        self.assertEqual(got["asked"], ["wrapped", "child", "product", "main"])  # once for each chat
        self.assertEqual(set(got["hooks"]), {"execute.before", "experimental.step"})  # one on `context` could speak to a role

    def test_where_the_password_goes(self):
        got = self.run_it({"note": ["main"], "waits": waits("r1")})
        login = "Basic b3BlbmNvZGU6bWFkZS11cC1wYXNzd29yZC03NDEz"
        self.assertEqual(got["calls"], [["GET", "/api/session/main/inbox", login, ""], ["PATCH", "/api/session/main/inbox/r1", login, '{"delivery":"queue"}']])

    def test_what_cannot_be_looked_at_goes_in_as_before(self):
        both = ["r1", "r2"]
        for what, says, server, moved, word in (
                ("no file", None, {}, [], "server-file"), ("a half-written one", FILE[:-3], {}, [], "server-file"), ("one that is no object", "null", {}, [], "other-server"),
                ("another server's", FILE.replace("PID", "1"), {}, [], "other-server"), ("no address", FILE.replace("http://127.0.0.1:PORT", ""), {}, [], "server-address"),
                ("another machine", FILE.replace("127.0.0.1", "192.0.2.1"), {}, [], "server-address"), ("a name that begins like this one", FILE.replace("127.0.0.1", "127.0.0.1.example.invalid"), {}, [], "server-address"),
                ("a name that every object has", FILE.replace("127.0.0.1", "constructor"), {}, [], "server-address"),
                ("another way to it", FILE.replace("http:", "https:"), {}, [], "server-address"), ("nobody there", FILE.replace("PORT", "1"), {}, [], "no-answer"),
                ("an error", FILE, {"list": [500]}, [], "refused 500"), ("a redirect", FILE, {"list": [302]}, [], "refused 302"), ("no JSON", FILE, {"list": [200, LOGIN]}, [], "odd-answer"),
                ("no answer in time", FILE, {"list": [0]}, [], "no-answer"), ("the first one cannot be moved", FILE, {"r1": [500]}, [], "refused 500"),
                ("the first one went in meanwhile", FILE, {"r1": [404]}, ["r2"], None), ("or was moved", FILE, {"r1": [409]}, ["r2"], None), ("all is well", FILE, {}, both, None)):
            with self.subTest(what):
                got = self.run_it(*[{"note": ["main"], "waits": waits("r1 r2")}] * (1 if server.get("list") == [0] else 2), says=says, server=server)
                self.assertEqual(got["out"][0], moved)
                self.assertEqual(got["log"], [f"[one-at-a-time] main: {word}; what waits goes in at once"] if word else [])  # once, though it happened twice
                self.assertNotIn("/elsewhere", [x[1] for x in got["calls"]])
                self.assertLess(got["took"], 4000)
        got = self.run_it({"chat": "unknown", "note": ["unknown"], "waits": waits("r1")})
        self.assertEqual((got["out"], got["log"]), ([[]], ["[one-at-a-time] unknown: chat; what waits goes in at once"]))


class Senders(unittest.TestCase):
    def test_every_sender_says_whether_its_news_waits(self):
        """A new one that forgets it would go into the middle of the coordinator's work."""
        found = {}
        for path in sorted(common.HERE.rglob("*.py")):
            if "tests" in path.parts:
                continue
            for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and call.func.attr == "send" and re.search(r"engine(\(\))?$", ast.unparse(call.func.value)):
                    said = next((ast.unparse(x.value) for x in call.keywords if x.arg == "later"), "at once")
                    found.setdefault(path.relative_to(common.HERE).as_posix(), []).append("at once" if said == "at once" else "waits")
        self.assertEqual(found, {
            "branch/say.py": ["waits"], "owed/answers.py": ["waits"], "owed/look.py": ["waits"], "pulls/look.py": ["waits"], "restart/tool.py": ["waits"], "tick/run.py": ["waits"],
            "view/ask.py": ["waits", "at once"],  # that a question waits on the page; the user's own answer
            "branch/tell.py": ["at once"]})  # to builders and reviewers alone


if __name__ == "__main__":
    unittest.main()
