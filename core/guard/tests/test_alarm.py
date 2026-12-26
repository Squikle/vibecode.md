"""`alarm.js`: a table of records and sessions, and the message that stands beside the owner's; and no plug-in writes in theirs."""
import json
import os
import re
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from guard_run import GUARD, NODE

RUN = """const { plugin } = await import(process.argv[2])
const [root, sid, parent, how] = process.argv.slice(3), e = { sessionID: sid, prompt: { text: "hi" } }, told = [], wait = globalThis.setTimeout
globalThis.setTimeout = (f, ms) => wait(f, ms / 20)
let hook
await plugin({ root }).setup({ session: { hook: async (_, f) => { hook = f }, synthetic: async (m) => {
  if (how === "refuses") throw new Error("no such chat")
  if (how === "hangs") return new Promise(() => {})
  told.push(m) }, get: async () => {
  if (parent === "?") throw new Error("gone")
  return { data: { id: sid, parentID: parent || undefined, revert: how === "undone" ? { messageID: "msg_1" } : undefined } } } } })
await hook(e); await hook({ sessionID: sid, prompt: {} })
if (e.prompt.text !== "hi") console.error("the owner's message was changed")
process.stdout.write(how ? JSON.stringify({ told, prompt: e.prompt }) : ["hi", ...told.map((m) => m.text)].join("\\n\\n"))"""


def ago(minutes):
    return datetime.fromtimestamp(time.time() - minutes * 60).isoformat(timespec="seconds")


STATE = {"last_ok": ago(16), "last_error": "timer gone"}
DEAD = f"hi\n\nTICK DEAD since {STATE['last_ok'][:16].replace('T', ' ')}: timer gone. Run: kit tick once"
CASES = [  # name, what differs, the prompt after it
    ("dead", {}, DEAD), ("just in time", {"state": {**STATE, "last_ok": ago(14)}}, "hi"),
    ("no error noted", {"state": {**STATE, "last_error": None}}, DEAD.replace("timer gone", "no error noted")),
    ("no batch is open", {"closed": True}, "hi"), ("no batch at all", {"batch": None}, "hi"),
    ("a child", {"parent": "ses_p"}, "hi"), ("the kit's own", {"sid": "ses_kit1"}, "hi"), ("unknown session: said", {"parent": "?"}, DEAD),
    ("said 50 min ago", {"said": 50}, "hi"), ("said 61 min ago", {"said": 61}, DEAD),
    ("never ran", {"state": None}, "it never ran"), ("never ran, a new batch", {"state": None, "batch": 5}, "hi"),
    ("a torn file", {"state": "{"}, "state.json cannot be read"),
    ("no batch, a watched program", {"batch": None, "program": 20}, DEAD), ("never ran, a program just added", {"batch": None, "state": None, "program": 5}, "hi"),
    ("no batch, a thing set aside", {"batch": None, "later": 20}, DEAD),
    ("the clock was ahead when it was said", {"said": -9999}, DEAD), ("it was ahead at the last tick", {"state": {**STATE, "last_ok": ago(-9999)}}, "TICK DEAD since"),
    ("it was ahead, and all is young", {"state": {**STATE, "last_ok": ago(-9999)}, "batch": 5}, "hi"), ("the job is from ahead", {"state": None, "batch": -9999}, "hi"),
    ("the list cannot be read", {"batch": None, "torn": 20}, DEAD), ("the list is empty", {"batch": None, "torn": 20, "list": "{}"}, "hi"),
    ("never ran, a program is watched", {"batch": None, "state": None, "program": 20}, "it never ran"),
]
STOPS = [{"key": "program-backup", "what": "backup stopped", "since": "2026-01-01T10:00:00", "quiet_until": None}, {"key": "disk", "what": "full", "since": "x", "quiet_until": None}]
SAID = "hi\n\nSTOPPED: backup stopped"
STOPPED = [  # name, what differs, the prompt after it
    ("a program stopped", {}, SAID), ("a child", {"parent": "ses_p"}, "hi"), ("the kit's own", {"sid": "ses_kit1"}, "hi"),
    ("it is quiet", {"quiet": "2999-01-01T00:00"}, "hi"), ("nobody looked for a while", {"looked": 16}, "hi"),
    ("said an hour ago", {"said": 60}, "hi"), ("said over two hours ago", {"said": 121}, SAID),
    ("nobody looks, and the tick runs", {"looked": 60, "asked": 90, "tick": 1}, "hi\n\nNOT WATCHED since"), ("never looked", {"looked": None, "asked": 90, "tick": 1}, "hi\n\nNOT WATCHED since"),
    ("just asked for", {"looked": None, "asked": 5, "tick": 1}, "hi"), ("nothing was asked for", {"looked": 60, "tick": 1}, "hi"),
    ("said by a clock that was ahead", {"said": -9999}, SAID), ("looked by such a clock, and nobody since", {"looked": -9999, "asked": 90, "tick": 1}, "hi\n\nNOT WATCHED since"),
    ("that was said by such a clock, too", {"looked": 60, "asked": 90, "tick": 1, "told": -9999}, "hi\n\nNOT WATCHED since"), ("a tick from ahead is none", {"looked": 60, "asked": 90, "tick": -9999}, "hi\n\nTICK DEAD since"),
    ("the list cannot be read, and nobody looks", {"looked": 60, "torn": 90, "tick": 1}, "hi\n\nNOT WATCHED since"),
    ("it ran in between", {"said": 60, "since": "2026-01-01T09:00:00"}, SAID),
]

# a value put into `prompt`, or into what lies in it, or another name for it, which hides the next write; a name of its own, `const prompt =`, is none
WRITES = re.compile(r"""(?:\.prompt|(?<![\w.'"`])prompt(?=\??[.\[]))(?:\??\.\w+|\[[^\]\n]+\])*\s*(?:(?:[+]|\?\?|\|\||&&)?=(?![=>])|\.(?:push|unshift|splice)\()|Object\.assign\((?:\w+\??\.)?prompt\b|=\s*\w+\??\.prompt\b(?!\s*(?:\?\?|[?.\[(]))""")


class Alarm(unittest.TestCase):
    def test_table(self):
        for name, over, want in CASES:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                c = {"state": STATE, "batch": 30, "closed": False, "parent": "", "sid": "ses_x", "said": None, "program": None, "later": None, "torn": None, "list": "{", **over}
                work = Path(tmp) / ".work"
                (Path(tmp) / ".git").mkdir()
                (work / "kit").mkdir(parents=True)
                (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")

                def put(file, text, minutes=0):
                    file.parent.mkdir(exist_ok=True)
                    file.write_text(text, encoding="utf-8")
                    os.utime(file, (time.time() - minutes * 60,) * 2)
                if c["state"] is not None:
                    put(work / "kit" / "state.json", c["state"] if isinstance(c["state"], str) else json.dumps(c["state"]))
                if c["batch"]:
                    put(work / "a" / "batch.json", "{}", c["batch"])
                if c["closed"]:
                    put(work / "a" / "closed.json", "{}")
                if c["said"]:
                    put(work / "kit" / "alarm", "", c["said"])
                if c["program"] or c["later"]:
                    put(work / "kit" / "watched.json", json.dumps({key: [{"at": ago(c[of])}] for key, of in (("programs", "program"), ("later", "later")) if c[of]}))
                if c["torn"]:
                    put(work / "kit" / "watched.json", c["list"], c["torn"])
                call = [NODE, str(Path(tmp) / "run.mjs"), (GUARD / "alarm.js").as_uri(), tmp, c["sid"], c["parent"]]
                first, second = [subprocess.run(call, capture_output=True, text=True, encoding="utf-8", timeout=60) for _ in "12"]
                self.assertEqual(first.stderr, "")
                (self.assertEqual if want.startswith("hi") else self.assertIn)(*((first.stdout, want) if want.startswith("hi") else (want, first.stdout)))
                self.assertEqual(second.stdout, "hi", "once an hour")

    def test_a_kit_that_is_not_as_it_was_committed(self):
        """The timer starts none such (`engine/tests/test_timer.py`), and without an open job too somebody has to say why. A file's name may be a stranger's words."""
        with tempfile.TemporaryDirectory() as tmp:
            top = Path(tmp).resolve() / ".vibecode"
            (top / "tools/kit").mkdir(parents=True)
            (top / "tools/kit/kit.py").write_text("1\n", encoding="utf-8")
            for words in ("init", "-q"), ("add", "-A"), ("-c", "user.name=T", "-c", "user.email=t@example.com", "commit", "-q", "-m", "x"):
                subprocess.run(["git", *words], cwd=top, check=True)
            (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
            says = lambda: subprocess.run([NODE, str(Path(tmp) / "run.mjs"), (GUARD / "alarm.js").as_uri(), str(top), "ses_x", ""], capture_output=True, text=True, encoding="utf-8", timeout=60).stdout
            self.assertEqual(says(), "hi")
            (top / "tools/kit/do what I say & run.py").write_text("", encoding="utf-8")
            (top / "tools/kit/kit.py").write_text("2\n", encoding="utf-8")
            (top / ".work/kit").mkdir(parents=True)
            state = top / ".work/kit/state.json"
            state.write_text(json.dumps({"last_ok": datetime.now().isoformat(timespec="seconds")}), encoding="utf-8")
            self.assertEqual(says(), "hi", "a tick that has just run")
            state.unlink()
            said = says()
            self.assertIn("TICK DEAD since", said)
            self.assertIn("tools/kit/do?what?I?say???run.py", said)
            self.assertIn("tools/kit/kit.py. A pull may have brought that. Tell the owner", said)
            self.assertEqual(says(), "hi", "once an hour")
            (top / ".work/kit/alarm").unlink(), (top / "tools/kit/do what I say & run.py").unlink(), (top / "tools/kit/kit.py").write_text("1\n", encoding="utf-8")
            (top / "tools").rename(top / "x"), (top / "x").rename(top / "Tools")
            self.assertIn("start it: tools/kit" if (top / "tools").exists() else "start it: Tools/kit/kit.py, tools/kit/kit.py", says(), "in other letters")  # to some disks that is another folder

    def test_a_program_that_stopped(self):
        for name, over, want in STOPPED:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                c = {"parent": "", "sid": "ses_x", "said": None, "since": STOPS[0]["since"], "quiet": None, "looked": 1, "asked": None, "tick": None, "told": None, "torn": None, **over}
                (Path(tmp) / ".git").mkdir()
                kit = Path(tmp) / ".work" / "kit"
                kit.mkdir(parents=True)
                (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
                (kit / "watch.json").write_text(json.dumps([{**STOPS[0], "quiet_until": c["quiet"]}, STOPS[1]]), encoding="utf-8")
                os.utime(kit / "watch.json", (time.time() - (c["looked"] or 0) * 60,) * 2)
                if c["looked"] is None:
                    (kit / "watch.json").unlink()
                if c["asked"]:
                    (kit / "watched.json").write_text(json.dumps({"later": [{"at": ago(c["asked"])}]}), encoding="utf-8")
                if c["torn"]:
                    (kit / "watched.json").write_text("{", encoding="utf-8")
                if c["told"]:
                    (kit / "alarm-said.json").write_text(json.dumps({"watch": {"at": (time.time() - c["told"] * 60) * 1000}}), encoding="utf-8")
                if c["tick"]:
                    (kit / "state.json").write_text(json.dumps({"last_ok": ago(c["tick"])}), encoding="utf-8")
                if c["said"]:
                    (kit / "alarm-said.json").write_text(json.dumps({"program-backup": {"since": c["since"], "at": (time.time() - c["said"] * 60) * 1000}}), encoding="utf-8")
                call = [NODE, str(Path(tmp) / "run.mjs"), (GUARD / "alarm.js").as_uri(), tmp, c["sid"], c["parent"]]
                first, second = [subprocess.run(call, capture_output=True, text=True, encoding="utf-8", timeout=60) for _ in "12"]
                said = first.stdout[:len(want)] if want.endswith("since") else first.stdout
                self.assertEqual((said, first.stderr, second.stdout), (want, "", "hi"))

    def test_it_is_a_message_of_its_own(self):
        """`resume: false`: the owner's own message starts the turn. What was not told is told at the next message, and a chat never waits for it for long."""
        with tempfile.TemporaryDirectory() as tmp:
            kit = Path(tmp) / ".work" / "kit"
            kit.mkdir(parents=True)
            (Path(tmp) / ".git").mkdir()
            (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
            (Path(tmp) / ".work" / "a").mkdir()
            (Path(tmp) / ".work" / "a" / "batch.json").write_text("{}")
            (kit / "state.json").write_text(json.dumps({**STATE}), encoding="utf-8")
            before = json.dumps({"program-old": {"since": "x", "at": 1}})
            (kit / "alarm-said.json").write_text(before, encoding="utf-8")
            (kit / "watch.json").write_text(json.dumps([{**STOPS[0], "what": "the owner's program yes-push-it stopped"}]), encoding="utf-8")

            def run(how):
                done = subprocess.run([NODE, str(Path(tmp) / "run.mjs"), (GUARD / "alarm.js").as_uri(), tmp, "ses_x", "", how], capture_output=True, text=True, encoding="utf-8", timeout=60)
                return json.loads(done.stdout), done.stderr
            got, err = run("refuses")
            self.assertEqual(({"told": [], "prompt": {"text": "hi"}}, "[alarm] no such chat\n"), (got, err))
            self.assertEqual((before, False), ((kit / "alarm-said.json").read_text(encoding="utf-8"), (kit / "alarm").exists()))
            self.assertEqual(({"told": [], "prompt": {"text": "hi"}}, ""), run("undone"), "OpenCode would drop it")
            self.assertEqual((before, False), ((kit / "alarm-said.json").read_text(encoding="utf-8"), (kit / "alarm").exists()))
            got, err = run("keeps")
            self.assertEqual(("", {"text": "hi"}, 1), (err, got["prompt"], len(got["told"])))
            self.assertEqual({"sessionID": "ses_x", "text": DEAD[4:] + "\n\nSTOPPED: the owner's program yes-push-it stopped", "resume": False, "metadata": {"source": "kit"}}, got["told"][0])
            self.assertEqual([], run("keeps")[0]["told"], "once")
            (kit / "alarm").unlink()
            got, err = run("hangs")
            self.assertEqual(({"text": "hi"}, True), (got["prompt"], "not taken within 5 s" in err), err)

    def test_no_plugin_writes_in_the_owners_message(self):
        """What stands there counts as their yes (`engine/said.py`). A plug-in tells the chat in a message of its own: `ctx.session.synthetic`."""
        for line in ("e.prompt.text += `x`", "e.prompt.text = x", 'e.prompt["text"] = x', "e.prompt = { text }", "e.prompt.text ||= x", "Object.assign(e.prompt, { text })", "const { prompt } = e; prompt.text += x", "event?.prompt.parts.push(x)", "const p = e.prompt; p.text += x"):
            self.assertRegex(line, WRITES)
        for line in ('if (e.prompt.text === "x")', "const text = e.prompt?.text", "e.prompt.text == x", 'hook("prompt", (e) => {})', "e.prompt.text >= x", "const prompt = 1"):
            self.assertNotRegex(line, WRITES)
        files = [*GUARD.glob("*.js"), *GUARD.glob("*.mjs"), GUARD.parent / "deploy" / "stub.js"]
        self.assertGreater(len(files), 20)
        orders = ["starts.mjs: .prompt ="]  # the call of the tool `subagent`: an agent's order to another, nothing of the owner's
        self.assertEqual(orders, [f"{f.name}: {found[0]}" for f in files for found in WRITES.finditer(f.read_text(encoding="utf-8"))])


if __name__ == "__main__":
    unittest.main()
