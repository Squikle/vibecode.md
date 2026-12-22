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
]


class Alarm(unittest.TestCase):
    def test_table(self):
        for name, over, want in CASES:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                c = {"state": STATE, "batch": 30, "closed": False, "parent": "", "sid": "ses_x", "said": None, **over}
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
                call = [NODE, str(Path(tmp) / "run.mjs"), (GUARD / "alarm.js").as_uri(), tmp, c["sid"], c["parent"]]
                first, second = [subprocess.run(call, capture_output=True, text=True, encoding="utf-8", timeout=60) for _ in "12"]
                self.assertEqual(first.stderr, "")
                (self.assertEqual if want.startswith("hi") else self.assertIn)(*((first.stdout, want) if want.startswith("hi") else (want, first.stdout)))
                self.assertEqual(second.stdout, "hi", "once an hour")


if __name__ == "__main__":
    unittest.main()
