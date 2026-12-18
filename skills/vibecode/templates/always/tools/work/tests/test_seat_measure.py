"""tools/work/seat_measure.py: a Claude Code transcript and a pi session read to the same row (prompts, calls, tools,
tool errors, cache-read share); a Claude Code call split over lines counts once; an id is found under a scratch home.
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_seat_measure.py`."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1] / "seat_measure.py"
CLAUDE = [
    {"type": "user", "message": {"role": "user", "content": "do it"}},
    {"type": "user", "isMeta": True, "message": {"role": "user", "content": "<system-reminder>x"}},
    {"type": "assistant", "message": {"id": "m1", "content": [{"type": "text", "text": "ok"}],
                                      "usage": {"input_tokens": 10, "cache_creation_input_tokens": 90}}},
    {"type": "assistant", "message": {"id": "m1", "content": [{"type": "tool_use", "name": "Bash"}],
                                      "usage": {"input_tokens": 10, "cache_creation_input_tokens": 90}}},
    {"type": "user", "message": {"content": [{"type": "tool_result", "is_error": True, "content": "no"}]}},
    {"type": "assistant", "message": {"id": "m2", "content": [{"type": "text", "text": "done"}],
                                      "usage": {"input_tokens": 5, "cache_read_input_tokens": 95, "output_tokens": 7}}},
]
PI = [
    {"type": "session", "id": "p1"},
    {"type": "message", "message": {"role": "user", "content": "do it"}},
    {"type": "message", "message": {"role": "assistant", "content": [{"type": "toolCall", "name": "bash"}],
                                    "usage": {"input": 10, "cacheWrite": 90}}},
    {"type": "message", "message": {"role": "toolResult", "isError": True, "content": []}},
    {"type": "message", "message": {"role": "assistant", "content": [{"type": "text", "text": "done"}],
                                    "usage": {"input": 5, "cacheRead": 95, "output": 7}}},
]


class Measure(unittest.TestCase):
    def test_both_seats_read_to_the_same_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            (t / "cc/projects/C--x").mkdir(parents=True)
            (t / "pi/sessions/--x--").mkdir(parents=True)
            cc = t / "cc/projects/C--x/1a2b.jsonl"
            pi = t / "pi/sessions/--x--/2026-12-18_9f9f.jsonl"
            for path, rows in ((cc, CLAUDE), (pi, PI)):
                path.write_text("\n".join(map(json.dumps, rows)) + "\nnot json\n", encoding="utf-8")
            env = {**os.environ, "CLAUDE_CONFIG_DIR": str(t / "cc"), "PI_CODING_AGENT_DIR": str(t / "pi")}
            run = lambda *a: subprocess.run([sys.executable, "-I", "-X", "utf8", str(TOOL), *a], capture_output=True,
                                            text=True, encoding="utf-8", env=env, timeout=60)
            r = run("1a2b", "9f9f", "--json")
            self.assertEqual(r.returncode, 0, r.stderr)
            rows = json.loads(r.stdout)
            want = {"prompts": 1, "calls": 2, "tools": 1, "tool_errors": 1, "input": 15, "cache_read": 95,
                    "cache_write": 90, "output": 7, "cache_share": 0.475}
            for row in rows:
                self.assertEqual({k: row[k] for k in want}, want, row["file"])
            r = run(str(cc), "nope")
            self.assertEqual(r.returncode, 2)
            self.assertIn("nope: no such session", r.stderr)
            self.assertIn("47.5%", r.stdout)


if __name__ == "__main__":
    unittest.main()
