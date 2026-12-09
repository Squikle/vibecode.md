"""Parity with EnIde, the project the kit is cut from: each workflow piece EnIde has is either shipped (PORTED, checked
in a deployed tree) or listed here with its reason and the row that would port it (NOT_PORTED). Porting one moves it
from the second table to the first; a NOT_PORTED name found in the templates fails, so the tables cannot go stale.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1].parent
ANSWERS = {"PROJECT": "demo", "VAULT": False, "USAGE": "tokens", "M_PRODUCT": "p/top", "M_COORD": "p/top",
           "M_EXEC": "p/mid", "M_EXEC_HARD": "p/top", "M_REVIEW": "p/top", "M_REVIEW_DELTA": "p/mid",
           "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small", "M_BUILDER": "p/mid"}
# deployed path: the setups that get it (EnIde's source in the comment)
PORTED = {
    ".opencode/commands/digest.md": ("solo", "team-2"),  # .opencode/commands/digest.md
    "tools/work/digest.py": ("solo", "team-2"),  # tools/coordinate/digest.py
    "tools/work/digest_data.py": ("solo", "team-2"),  # tools/coordinate/digest_data.py
    "tools/work/tests/test_digest.py": ("solo", "team-2"),
    ".opencode/plugins/relpath-guard.js": ("team-2",),  # .opencode/plugins/relpath-guard.ts
    "tools/work/relpath.mjs": ("team-2",),
    "tools/work/tests/test_relpath_guard.py": ("team-2",),
    "tools/work/sessions.py": ("team-2",),  # tools/flow/sessions.py
    "tools/work/prune.py": ("team-2",),  # tools/flow/prune.py
    "tools/work/cold.py": ("team-2",),  # tools/flow/cold.py
    "tools/work/backlog_stale.py": ("team-2",),  # tools/flow/backlog_stale.py
    "tools/work/tests/test_flow_sessions.py": ("team-2",),
    "tools/work/tests/test_flow_prune.py": ("team-2",),
    "tools/work/tests/test_flow_cold.py": ("team-2",),
    "tools/work/tests/test_flow_backlog_stale.py": ("team-2",),
    "tools/work/restart_oc.py": ("team-2",),  # tools/flow/restart_oc.py
    "tools/work/tests/test_flow_restart_oc.py": ("team-2",),
    "tools/work/precommit.py": ("solo", "team-2"),  # tools/docs/precommit.py
    "tools/work/tests/test_precommit.py": ("solo", "team-2"),
    "tools/work/lk_ci.py": ("solo", "team-2"),  # tools/lane/lk.py's status, reds
    "tools/work/lk_test.py": ("solo", "team-2"),  # tools/lane/lk.py's test
    "tools/work/tests/test_lk_ci.py": ("solo", "team-2"),
    "docs/workflow/tools.md": ("solo", "team-2"),
    "tools/work/merge_text.py": ("solo", "team-2"),  # tools/coordinate/merge_text.py (kit-port-merge)
}
# EnIde file: (row, why the kit has none yet)
NOT_PORTED = {
    "guards_owed.py": ("kit-flow-more",
                      "the owed-guard sweep; the kit's coord-audit.py check_lessons already flags a lesson with no guard"),
    "ready_check.py": ("kit-flow-more", "needs merge_text.py and EnIde's gate records (.work/ci/<sha8>.json)"),
    "ready.py": ("kit-flow-more",
                "a READY no reviewer took, read from the coordinator's children: ports with sessions.py"),
    "alive.py": ("kit-flow-more",
                "the Python `beat` of a run; the kit ships the plugin side only (alive.mjs, alive-alarm.js)"),
    "eta.py": ("kit-flow-more", "portable, not built in kit-coord-fix (cut to its 4 gaps)"),
    "ledger.py": ("kit-flow-more", "portable, not built in kit-coord-fix (cut to its 4 gaps)"),
    "lane-start.py": ("kit-flow-more", "portable, not built in kit-coord-fix (cut to its 4 gaps)"),
    "watchdog.py": ("kit-flow-more",
                   "a `shell` automation runs it every 5 min; the kit's agents deny automation*, so a jobs.py job first"),
    "python_stub.py": ("kit-flow-more",
                      "a WATCH for the Windows Store python.exe stub on PATH; coord-watch.py would need the WATCH"),
    "audit_prompts.py": ("kit-docs-hook", "coord-audit's checks of EnIde's own prompt lessons (370, row 317)"),
    "vault_landed.py": ("kit-docs-hook", "portable, not built in kit-coord-fix (cut to its 4 gaps)"),
}


def deploy(tmp: Path, setup: str) -> Path:
    (tmp / "a.json").write_text(json.dumps({**ANSWERS, "SETUP": setup}), encoding="utf-8")
    done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", tmp / setup, tmp / "a.json"],
                          capture_output=True, text=True, encoding="utf-8", timeout=180)
    assert done.returncode == 0, done.stdout + done.stderr
    return tmp / setup


class Parity(unittest.TestCase):
    def test_each_ported_piece_lands_in_the_setups_that_get_it(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        for setup in ("solo", "team-2"):
            tree = deploy(tmp, setup)
            for path, setups in PORTED.items():
                with self.subTest(setup=setup, path=path):
                    self.assertEqual((tree / path).is_file(), setup in setups)

    def test_no_listed_gap_is_already_shipped_and_each_says_why(self):
        shipped = {f.name for f in (SKILL / "templates").rglob("*") if f.is_file()}
        self.assertEqual(sorted(set(NOT_PORTED) & shipped), [])
        for name, (row, why) in NOT_PORTED.items():
            with self.subTest(name=name):
                self.assertRegex(row, r"^kit-[a-z-]+$")
                self.assertGreater(len(why), 40)


if __name__ == "__main__":
    unittest.main()
