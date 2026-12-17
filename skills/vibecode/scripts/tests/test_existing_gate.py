"""An existing project's gate at deploy: the set-up's commands fill `tools/ci/ci.json`, and the first row fits."""
import json
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from test_deploy import DEPLOY, deploy, run  # noqa: E402

CMD = 'pytest -q -k "a or b" tests\\unit'  # quotes and a backslash stay valid JSON
ANSWERS = {"PROJECT": "demo", "SCALE": "solo", "REVIEWERS": "none", "TESTS": "unit", "VAULT": False,
           "M_REVIEW": "top/model", "M_INTEG": "mid/model", "M_HELPER": "small/model"}


def seen(p):
    """unit's cmd and junit, row 1, and where the docs say `bootstrap` or the project's own commands."""
    ci = json.loads((p / "tools/ci/ci.json").read_text(encoding="utf-8"))
    unit = {x["name"]: x for x in ci["parts"]}["unit"]
    backlog, planning, roadmap, handover, arch, vision = (
        (p / "docs" / f).read_text(encoding="utf-8") for f in
        ("BACKLOG.md", "PLANNING.md", "ROADMAP.md", "HANDOVER.md", "ARCHITECTURE.md", "VISION.md"))
    return (unit["cmd"], unit["junit"], [r for r in ("`bootstrap`", "`gate`") if f"| 1 | {r}" in backlog],
            "**Batch 1 is always `bootstrap`:**" in planning, "`bootstrap` [#1]" in roadmap,
            # kit-trial-fixes-2 4.2: the first session maps the code here, fills HANDOVER 4 and asks only what is open
            all(("The product lead's first session fills this section" in handover,
                 "maps the code already here" in planning, "ask only what they leave open" in planning,
                 "Nothing else exists yet" not in planning, "from the code already here" in arch)),
            "\n\n| What | Command |" in handover and "\n\n<!-- How to write this file" in roadmap,
            "{{" in backlog + planning + roadmap + vision + arch)


class ExistingGate(unittest.TestCase):
    """The re-smoke of 2026-12-10: on an existing project every builder stopped at `no cmd in tools/ci/ci.json`. The
    set-up's `GATE_TYPES`/`GATE_UNIT` fill the gate; an existing project gets no `bootstrap`, and a `gate` row only
    when a command is missing."""

    def test_the_gate_and_the_first_row_by_project(self):
        junit = ".work/junit/unit*.xml"
        for name, extra, unit, unit_junit, row in (
                ("new", {}, "", junit, "`bootstrap`"),
                ("the string false", {"EXISTING": "false"}, "", junit, "`bootstrap`"),
                ("existing, no commands", {"EXISTING": True}, "", junit, "`gate`"),
                ("existing, types only", {"EXISTING": True, "GATE_TYPES": "ruff check ."}, "", junit, "`gate`"),
                ("existing, its commands", {"EXISTING": True, "GATE_TYPES": "ruff check .", "GATE_UNIT": CMD},
                 CMD, "", None)):
            new = row == "`bootstrap`"
            with self.subTest(name):  # the blank lines around the if-blocks stay in both
                self.assertEqual(deploy(seen, **extra),
                                 (unit, unit_junit, [row] if row else [], new, new, not new, True, False))

    def test_with_no_answer_a_folder_with_code_is_existing(self):
        """A new repository's README and LICENSE, or a lone document, is not code (review of kit-existing-ci, 1)."""
        for names, existing in (((), False), (("README.md", "LICENSE"), False), (("idea.pdf",), False),
                                (("src/",), True), (("package.json",), True), (("Makefile",), True),
                                (("go.mod",), True)):
            with self.subTest(names):
                tmp = Path(tempfile.mkdtemp())
                self.addCleanup(shutil.rmtree, tmp, ignore_errors=True)
                (tmp / "p").mkdir()
                for n in names:
                    (tmp / "p" / n).mkdir() if n.endswith("/") else (tmp / "p" / n).write_text("x\n", encoding="utf-8")
                (tmp / "a.json").write_text(json.dumps(ANSWERS), encoding="utf-8")
                rc, out = run(DEPLOY, tmp / "p", tmp / "a.json")
                self.assertEqual(rc, 0, out)
                self.assertEqual(seen(tmp / "p")[2], ["`gate`" if existing else "`bootstrap`"])
                left = [f"{f.relative_to(tmp / 'p')}: {m}" for f in (tmp / "p").rglob("*.md")  # these answers lack them
                        for m in re.findall(r"\{\{(?:DATE|IDEA|OWNER)\}\}", f.read_text(encoding="utf-8"))]
                self.assertEqual(left, [])

    def test_two_upgrades_leave_the_gate_commands_as_answered(self):
        """The record keeps the raw answers: an escaped one would be escaped again at each upgrade."""
        def twice(p):
            runs = [run(DEPLOY, "upgrade", p, "--apply") for _ in range(2)] + [run(DEPLOY, "status", p)]
            parts = json.loads((p / "tools/ci/ci.json").read_text(encoding="utf-8"))["parts"]
            rec = json.loads((p / "tools/work/kit.json").read_text(encoding="utf-8"))["answers"]
            cmds = [x["cmd"] for x in parts if x["name"] in ("types", "unit")]
            return cmds + [rec["GATE_TYPES"], rec["GATE_UNIT"]], runs[-1][1]
        cmds, status = deploy(twice, EXISTING=True, GATE_TYPES='ruff check "src"', GATE_UNIT=CMD)
        self.assertEqual(cmds, ['ruff check "src"', CMD] * 2)
        self.assertIn("0 behind", status)
