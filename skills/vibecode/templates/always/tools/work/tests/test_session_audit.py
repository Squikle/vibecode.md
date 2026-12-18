"""session-audit.py with no `opencode` on PATH: a session id is read from OpenCode's database, one it lacks is refused
with the fix, a database it cannot open (here a relative `XDG_DATA_HOME`) is one it lacks, a saved export still reads
(`python3 -I -X utf8 -m unittest discover -s tools/work/tests`)."""
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "session-audit.py"
EXPORT = {"messages": [{"type": "assistant", "finish": "stop", "time": {"created": 1, "completed": 2},
                        "tokens": {"input": 1000, "output": 10, "cache": {"read": 0, "write": 0}},
                        "content": [{"type": "text", "text": "done"}]}]}


class NoOpencode(unittest.TestCase):
    def test_an_id_is_refused_with_the_fix_and_an_export_still_reads(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "bin").mkdir()
        (tmp / "s.json").write_text(json.dumps(EXPORT), encoding="utf-8")
        (tmp / "opencode").mkdir()
        db = sqlite3.connect(tmp / "opencode" / "opencode.db")  # the database's shape: a message's parts apart
        db.execute("create table session_message (id, session_id, type, seq, data)")
        db.execute("create table session_part (message_id, session_id, ordinal, type, data)")
        m = {**EXPORT["messages"][0], "content": []}
        db.execute("insert into session_message values ('m1', 'ses_db', 'assistant', 1, ?)", (json.dumps(m),))
        db.execute("insert into session_part values ('m1', 'ses_db', 0, 'tool', ?)", (json.dumps(
            {"type": "tool", "name": "shell", "state": {"input": {"command": "git status"}, "output": "x" * 99}}),))
        db.commit()
        db.close()
        env = {**os.environ, "PATH": str(tmp / "bin"), "XDG_DATA_HOME": str(tmp)}  # an empty folder: no opencode
        for args, rc, out, err, *more in (
                (["a=ses_x"], 2, "", "session-audit.py: no `opencode` on PATH to export ses_x: install opencode"),
                (["--peek", "a=ses_x"], 2, "", "session-audit.py: no `opencode` on PATH to export ses_x"),
                ([f"a={tmp / 's.json'}", "b=ses_y"], 2, "", "to export ses_y"),
                ([f"a={tmp / 's.json'}"], 0, "a", ""),
                (["--peek", f"a={tmp / 's.json'}"], 0, "a ", ""),
                (["a=ses_db"], 0, "sh:git       calls=   1", ""),
                (["--peek", "a=ses_db"], 0, "turns=  1", ""),
                (["a=ses_db"], 2, "", "to export ses_db", {"XDG_DATA_HOME": "."})):  # no file URI: not read
            with self.subTest(args=args[:-1] + [Path(args[-1]).name], env=more):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args], env={**env, **dict(*more)},
                                      cwd=tmp, capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, rc, done.stderr)
                self.assertIn(out, done.stdout)
                if err:
                    self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)  # one line, no traceback
                    self.assertIn(err, done.stderr)
                else:
                    self.assertNotIn("no export", done.stdout)


def turn(calls, ctx=1000, cmd="git status"):
    """An assistant turn with `calls` shell calls running `cmd` at `ctx` prompt tokens."""
    return {"type": "assistant", "tokens": {"input": ctx, "cache": {"read": 0, "write": 0}},
            "content": [{"type": "tool", "name": "shell", "state": {"input": {"command": cmd}}}] * calls}


class Habits(unittest.TestCase):
    """`habits`: the counts the SMELLS line and the coordinator's watchdog judge a session by, over its last turns."""

    def test_counts_over_the_last_turns(self):
        spec = importlib.util.spec_from_file_location("session_audit", TOOL)
        sa = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sa)
        old = [turn(1, 9000, "sleep 30")] * 4
        o = {"messages": [{"type": "user"}, *old, turn(1), turn(0, 3000), turn(2), turn(1), turn(1), turn(3, 5000)]}
        for window, want in [(None, {"turns": 10, "steps": 9, "one": 7, "polls": 4, "avg_ctx": 4800, "run": 5}),
                             (6, {"turns": 6, "steps": 5, "one": 3, "polls": 0, "avg_ctx": 2000, "run": 2}),
                             (99, {"turns": 10, "steps": 9, "one": 7, "polls": 4, "avg_ctx": 4800, "run": 5})]:
            with self.subTest(window=window):
                self.assertEqual(sa.habits(o, window), want)
        self.assertEqual(sa.habits({"messages": []}), {"turns": 0, "steps": 0, "one": 0, "polls": 0, "avg_ctx": 0,
                                                       "run": 0})


if __name__ == "__main__":
    unittest.main()
