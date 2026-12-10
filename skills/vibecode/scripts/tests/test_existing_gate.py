"""An existing project's gate at deploy: the set-up's commands fill `tools/ci/ci.json`, and the first row fits."""
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_deploy import deploy  # noqa: E402


class ExistingGate(unittest.TestCase):
    """The re-smoke of 2026-12-10: on an existing project every builder stopped at `no cmd in tools/ci/ci.json`. The
    set-up's `GATE_TYPES`/`GATE_UNIT` fill the gate; an existing project gets no `bootstrap`, and a `gate` row only
    when a command is missing. (Telling an existing folder from a new one: `test_trial.py`, on the seed.)"""

    def test_the_gate_and_the_first_row_by_project(self):
        cmd = 'pytest -q -k "a or b" tests\\unit'  # quotes and a backslash stay valid JSON
        for name, extra, unit, junit, row in (
                ("new", {}, "", ".work/junit/unit*.xml", "`bootstrap`"),
                ("existing, no commands", {"EXISTING": True}, "", ".work/junit/unit*.xml", "`gate`"),
                ("existing, its commands", {"EXISTING": True, "GATE_TYPES": "ruff check .", "GATE_UNIT": cmd},
                 cmd, "", None)):
            def seen(p):
                ci = json.loads((p / "tools/ci/ci.json").read_text(encoding="utf-8"))
                parts = {x["name"]: x for x in ci["parts"]}
                backlog = (p / "docs/BACKLOG.md").read_text(encoding="utf-8")
                rows = [r for r in ("`bootstrap`", "`gate`") if f"| 1 | {r}" in backlog]
                planning = (p / "docs/PLANNING.md").read_text(encoding="utf-8")
                return (parts["unit"]["cmd"], parts["unit"]["junit"], rows,
                        "**Batch 1 is always `bootstrap`:**" in planning, "{{" in backlog + planning)
            with self.subTest(name):
                self.assertEqual(deploy(seen, **extra), (unit, junit, [row] if row else [], name == "new", False))
