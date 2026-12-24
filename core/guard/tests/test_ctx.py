"""`ctx.js`: a table of what the tick told and what `kit warm` answers, and which call goes through. `kit warm` is a stand-in here;
what the real one answers has its tables in `tick/tests/test_chats.py` and `warm/tests/test_warm.py`."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE

RUN = """const { plugin } = await import(process.argv[2])
const [root, kit, python, calls] = process.argv.slice(3), said = []
let hook
await plugin({ root, kit, python }).setup({ tool: { hook: async (_, f) => { hook = f } } })
for (const [tool, input, sessionID] of JSON.parse(calls)) said.push(await hook({ tool, input, sessionID: sessionID ?? "ses_a", agent: "builder" }).then(() => "", (e) => e.message))
process.stdout.write(JSON.stringify(said))"""
KIT = """import pathlib, sys
here = pathlib.Path(__file__).parent
with open(here / "asked", "a") as f: f.write(sys.argv[2] + " ")
answer = (here / sys.argv[2].strip("-")).read_text()
if answer == "crash": raise SystemExit(2)
print(answer); sys.exit(answer[:4] in ("FULL", "COLD"))"""
FULL, COLD = "FULL: over the limit", "COLD: about $1.00"
SEARCH, EDIT = ["grep", {"pattern": "x"}], ["edit", {"path": "x"}]
CASES = [  # name, was the chat told, what `kit warm --check` and `--resume` answer, the calls, their refusals, what was asked
    ("told: no new work", True, FULL, "", [SEARCH, ["websearch", {}], ["webfetch", {}], ["glob", {}], ["subagent", {"agent": "helper"}]], [FULL] * 5, 5),
    ("told: what finishes the work goes on", True, FULL, "", [EDIT, ["read", {}], ["write", {}], ["shell", {"command": "git commit"}], ["question", {}]], [""] * 5, 0),
    ("nobody told it: no process", False, FULL, "", [SEARCH, EDIT], ["", ""], 0),
    ("another chat was told", True, FULL, "", [[*SEARCH, "ses_b"]], [""], 0),
    ("freed by the owner's word, asked once", True, "FREE", "", [SEARCH, SEARCH], ["", ""], 1),
    ("small again", True, "", "", [SEARCH, SEARCH], ["", ""], 2),
    ("no answer", True, "crash", "crash", [SEARCH, ["subagent", {"sessionID": "ses_c"}]], ["", ""], 3),
    ("on with a cold one: the price once, then it goes", False, "", COLD, [["subagent", {"sessionID": "ses_c"}]] * 3, [COLD, "", COLD], 2),
    ("on with a warm one", False, "", "", [["subagent", {"sessionID": "ses_c"}]], [""], 1),
    ("a new one", False, "", COLD, [["subagent", {"agent": "helper"}]], [""], 0),
]


class Ctx(unittest.TestCase):
    def test_table(self):
        for name, told, check, resume, calls, want, asked in CASES:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                top = Path(tmp)
                (top / ".git").mkdir()
                (top / ".work/kit").mkdir(parents=True)
                acts = {"chats:ses_a:long:page": {"at": "2026-01-01T10:00:00", "done": told}}
                for file, text in ((".work/kit/state.json", json.dumps({"acts": acts})), ("run.mjs", RUN), ("kit.py", KIT), ("check", check), ("resume", resume), ("asked", "")):
                    (top / file).write_text(text, encoding="utf-8")
                done = subprocess.run([NODE, str(top / "run.mjs"), (GUARD / "ctx.js").as_uri(), tmp, str(top / "kit.py"), sys.executable, json.dumps(calls)],
                                      capture_output=True, text=True, encoding="utf-8", timeout=120)
                self.assertEqual((json.loads(done.stdout or "null"), done.stderr), (want, ""))
                self.assertEqual(len((top / "asked").read_text().split()), asked)
                log = top / ".work/kit/refused.jsonl"
                self.assertEqual(len(log.read_text().splitlines()) if log.exists() else 0, sum(map(bool, want)))

    def test_no_record_and_a_torn_one(self):
        for text in (None, "{"):
            with self.subTest(text), tempfile.TemporaryDirectory() as tmp:
                (Path(tmp) / ".git").mkdir()
                (Path(tmp) / ".work/kit").mkdir(parents=True)
                (Path(tmp) / "run.mjs").write_text(RUN, encoding="utf-8")
                if text:
                    (Path(tmp) / ".work/kit/state.json").write_text(text, encoding="utf-8")
                done = subprocess.run([NODE, str(Path(tmp) / "run.mjs"), (GUARD / "ctx.js").as_uri(), tmp, "none.py", sys.executable, json.dumps([SEARCH])],
                                      capture_output=True, text=True, encoding="utf-8", timeout=120)
                self.assertEqual((done.stdout, done.stderr), ('[""]', ""))


if __name__ == "__main__":
    unittest.main()