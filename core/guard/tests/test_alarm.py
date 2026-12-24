"""`alarm.js`: a table of records and sessions, and the line the prompt gets."""
import json
import os
import subprocess
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

from guard_run import GUARD, NODE

RUN = """const { plugin } = await import(process.argv[2])
const [root, sid, parent] = process.argv.slice(3), e = { sessionID: sid, prompt: { text: "hi" } }
let hook
await plugin({ root }).setup({ session: { hook: async (_, f) => { hook = f }, get: async () => {
  if (parent === "?") throw new Error("gone")
  return { data: { id: sid, parentID: parent || undefined } } } } })
await hook(e); await hook({ sessionID: sid, prompt: {} })
process.stdout.write(e.prompt.text)"""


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


if __name__ == "__main__":
    unittest.main()
