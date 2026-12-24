"""new_entries.py: the kit's new registry entries come in, and nothing of the project's changes.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import importlib.util
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "new_entries.py"
spec = importlib.util.spec_from_file_location("new_entries", SCRIPT)
new_entries = importlib.util.module_from_spec(spec)
spec.loader.exec_module(new_entries)


class NewEntries(unittest.TestCase):
    def test_only_what_is_missing_comes_in(self):
        """(the project's, the kit's, what stands afterwards, a word of the SHOWN line or "")."""
        for mine, kit, after, shown in (
                ({"a": 1}, {"a": 1, "b": 2}, {"a": 1, "b": 2}, ""),
                ({"a": 1}, {"a": 2}, {"a": 1}, "the kit: 2"),
                ({"own": 1}, {}, {"own": 1}, ""),
                ({"word_deny": ["x", "own"]}, {"word_deny": ["x", "y"]}, {"word_deny": ["x", "own", "y"]}, ""),
                ({"allow": ["x"]}, {"allow": ["x", "y"]}, {"allow": ["x"]}, "allow"),
                ({}, {"outward_allow": ["send"]}, {}, "a leave"),
                ({}, {"npx_tools": {"_doc": "d", "tsc": "typescript"}}, {}, "a leave"),
                ({}, {"npx_tools": {"_doc": "d"}, "outward_allow": []}, {"npx_tools": {"_doc": "d"}, "outward_allow": []}, ""),
                ({"agent": {}}, {"agent": {"subagent": ["helper"]}}, {"agent": {}}, "a leave"),
                ({"protect": {"edit": ["x"]}}, {"protect": {"edit": ["x"], "may_edit": ["builder"]}}, {"protect": {"edit": ["x"]}}, "a leave"),
                ({}, {"protect": {"edit": ["x"], "may_edit": ["builder"]}}, {"protect": {"edit": ["x"]}}, "a leave"),
                *[({"agent": {}}, {"agent": {k: v}}, {"agent": {}}, "a leave") for k, v in (
                    ("subagent_deny", ["general"]), ("keep", ["automation*"]), ("question", True), ("websearch", True),
                    ("shell_rules", [["x", "why", "allow"]]))],
                ({"allowlist": {}}, {"allowlist": {"launchers": ["python3"]}}, {"allowlist": {}}, "a leave"),
                ({"model": "mine"}, {"alt": {"hard": "{{M_EXEC_HARD}}"}}, {"model": "mine"}, "none"),
                ({"model": "mine"}, {"model": "{{M_COORD}}", "effort": "{{E}}"}, {"model": "mine"}, ""),
                ({"roles": {"builder": {"n": 1}}}, {"roles": {"builder": {"n": 2, "m": 3}, "extra": {"n": 1}}},
                 {"roles": {"builder": {"n": 1, "m": 3}}}, "roles.extra: a role")):
            with self.subTest(mine=mine, kit=kit):
                got, _, seen = new_entries.merge(mine, kit)
                self.assertEqual(got, after)
                self.assertIn(shown, "\n".join(seen))
                self.assertEqual(bool(shown), bool(seen))

    def test_a_plan_writes_nothing_and_apply_adds(self):
        with tempfile.TemporaryDirectory() as tmp:
            reg = Path(tmp) / "tools" / "work" / "roles.json"
            reg.parent.mkdir(parents=True)
            reg.write_text('{"min_free_gb": 3}\n', encoding="utf-8")
            run = lambda *a: subprocess.run([sys.executable, "-I", "-X", "utf8", str(SCRIPT), tmp, *a],
                                            capture_output=True, text=True, encoding="utf-8")
            self.assertIn("nothing written", run().stdout)
            self.assertEqual(reg.read_text(encoding="utf-8"), '{"min_free_gb": 3}\n')
            self.assertEqual(run("--apply").returncode, 0)
            got = json.loads(reg.read_text(encoding="utf-8"))
            self.assertEqual(got["min_free_gb"], 3)
            self.assertIn("npx_tools", got)
            self.assertIn("NEW none", run().stdout)


if __name__ == "__main__":
    unittest.main()