"""session-audit.py with no `opencode` on PATH: a session id is refused with the fix, a saved export still reads
(`python3 -I -X utf8 -m unittest discover -s tools/work/tests`)."""
import json
import os
import shutil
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
        env = {**os.environ, "PATH": str(tmp / "bin")}  # an empty folder: no opencode
        for args, rc, out, err in (
                (["a=ses_x"], 2, "", "session-audit.py: no `opencode` on PATH to export ses_x: install opencode"),
                (["--peek", "a=ses_x"], 2, "", "session-audit.py: no `opencode` on PATH to export ses_x"),
                ([f"a={tmp / 's.json'}", "b=ses_y"], 2, "", "to export ses_y"),
                ([f"a={tmp / 's.json'}"], 0, "a", ""),
                (["--peek", f"a={tmp / 's.json'}"], 0, "a ", "")):
            with self.subTest(args=args[:-1] + [Path(args[-1]).name]):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *args], env=env,
                                      capture_output=True, text=True, encoding="utf-8", timeout=60)
                self.assertEqual(done.returncode, rc, done.stderr)
                self.assertIn(out, done.stdout)
                if err:
                    self.assertEqual(len(done.stderr.splitlines()), 1, done.stderr)  # one line, no traceback
                    self.assertIn(err, done.stderr)
                else:
                    self.assertNotIn("no export", done.stdout)


if __name__ == "__main__":
    unittest.main()
