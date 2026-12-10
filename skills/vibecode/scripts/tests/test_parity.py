"""Parity with EnIde, the project the kit is cut from: each workflow piece EnIde has is either shipped (PORTED, checked
in a deployed tree) or listed here with its reason and the row that would port it (NOT_PORTED). Porting one moves it
from the second table to the first; a NOT_PORTED name found in the templates fails, so the tables cannot go stale.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import re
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
    "tools/work/tests/test_merge_text.py": ("solo", "team-2"),
    # kit-port-kmap-vault; ANSWERS has the vault off, so only its two doc readers land (kmap and cause.py read them)
    "tools/vault/vault_parse.py": ("solo", "team-2"),  # tools/vault/vault_parse.py
    "tools/vault/vault_text.py": ("solo", "team-2"),  # tools/vault/vault_text.py
    "tools/vault/hook.py": (),  # tools/vault/hook.py
    "tools/vault/vault_now.py": (),  # tools/vault/vault_now.py
    "tools/vault/vault_landed.py": (),  # tools/vault/vault_landed.py
    "tools/vault/vault_app.py": (),  # tools/vault/vault_app.py
    "tools/vault/vault_props.py": (),  # tools/vault/vault_props.py
    "tools/kmap/kmap_recall.py": ("solo", "team-2"),  # tools/kmap/kmap_recall.py
    "tools/work/map.py": ("solo", "team-2"),  # tools/map.py
    "tools/work/tests/test_map.py": ("solo", "team-2"),
    "tools/jobs/jobs.py": ("solo", "team-2"),  # tools/jobs/jobs.py
    "tools/ci/gate_cache.py": ("solo", "team-2"),  # tools/ci/ci_cache.py, ci_cache_store.py, ci_carry.py
    "tools/ci/gate_pick.py": ("solo", "team-2"),  # tools/ci/ci_pytest_pick.py, specs.json
    "tools/ci/gate_hold.py": ("solo", "team-2"),  # tools/ci/ci_hold.py
    "tools/ci/gate_line.py": ("solo", "team-2"),  # tools/ci/ci_pipeline.py
    "tools/ci/gate_flow.py": ("solo", "team-2"),  # tools/ci/ci_flow.py
    "tools/ci/nightly.py": ("solo", "team-2"),  # tools/ci/nightly.py
    "tools/ci/hosts.py": ("solo", "team-2"),  # tools/ci/ci_helper.py, ci_helper_files.py, ci_place.py, helper/*
    "tools/ci/skips.py": ("solo", "team-2"),  # tools/ci/ci_skips.py, blind-ok.json
    "tools/ci/shares.py": ("solo", "team-2"),  # tools/ci/ci_devices.py
    "tools/ci/push_lts.py": ("solo", "team-2"),  # tools/ci/push_lts.py
}
# The kit-port batches of EnIde's kit-parity plan (section 5, 2026-12-09): each id and the EnIde files it ports;
# kit-port-flow also takes flow.py's two verbs no row named (section 7: the kit ships every adaptable tool)
PLAN = {
    "kit-port-watch": ("coord-watch.py", "watchdog.py", "ready.py", "ready_check.py", "guards_owed.py", "alive.py",
                       "python_stub.py", "eta.py", "reply.py"),
    "kit-port-merge": ("integrate.py", "merge-log.py", "merge_text.py", "cause.py"),
    "kit-port-spawn": ("role_gate.py", "spawn_check.py", "lane-start.py", "ledger.py", "row_ledger.py",
                       "audit_prompts.py"),
    "kit-port-flow": ("flow.py", "prune.py", "cold.py", "sessions.py", "backlog_stale.py", "precommit.py", "find.py",
                      "doc_source.py", "restart_oc.py"),
    "kit-port-kmap-vault": ("hook.py", "vault_now.py", "vault_landed.py", "map.py"),
    "kit-port-gate-2": ("ci_cache.py", "ci_cache_store.py", "ci_carry.py", "ci_pytest_pick.py", "specs.json",
                        "ci_hold.py", "ci_pipeline.py", "ci_flow.py", "nightly.py", "ci_helper.py",
                        "ci_helper_files.py", "ci_place.py", "ci_skips.py", "blind-ok.json",
                        "ci_devices.py", "push_lts.py"),
}
# EnIde file: (the plan row that ports it, why the kit has none yet: a real dependency, never "optional")
NOT_PORTED = {
    "guards_owed.py": ("kit-port-watch",
        "the owed-guard sweep; the kit's coord-audit.py check_lessons already flags a lesson with no guard"),
    "ready_check.py": ("kit-port-watch",
        "needs merge_text.py and EnIde's gate records (.work/ci/<sha8>.json)"),
    "ready.py": ("kit-port-watch",
        "a READY no reviewer took, read from the coordinator's children (sessions.py's data)"),
    "alive.py": ("kit-port-watch",
        "the Python `beat` of a run; the kit ships the plugin side only (alive.mjs, alive-alarm.js)"),
    "eta.py": ("kit-port-watch",
        "an estimate from measured merge times (the order, the gate's results, the pacer): a coordinator WATCH tool"),
    "watchdog.py": ("kit-port-watch",
        "a `shell` automation runs it every 5 min; the kit's agents deny automation*, so a jobs.py job first"),
    "python_stub.py": ("kit-port-watch",
        "a WATCH for the Windows Store python.exe stub on PATH; coord-watch.py would need the WATCH"),
    "lane-start.py": ("kit-port-spawn",
        "may a lane start: reads the pass that groomed its row (.work/plan/<pass>/pass.md); ports with spawn_check.py"),
    "ledger.py": ("kit-port-spawn",
        "adds one clock-stamped line to the coordinator's ledger; ports with row_ledger.py, its row-number twin"),
    "audit_prompts.py": ("kit-port-spawn",
        "coord-audit's checks of EnIde's own prompt lessons (370, row 317)"),
}
# doc_source.py is in neither table: the kit's find.py:55-167 holds its reader (Docs, headings, toc, section); EnIde's
# later doc_source commits (785a8df83, 1dac97278) serve EnIde's own docs only
# EnIde files the kit never ships, with why: EnIde-specific code only (its board, frames, Pixi, forge)
ENIDE_ONLY = {
    "ci_mac_only.py": "`gate.py run --mac-only`: every part on EnIde's Mac, its PC only orchestrating (EnIde "
                      "decision 401), refusing `--only frames` (EnIde's frame suite runs on the PC's GPU only); a "
                      "kit part names its own machine with `host` (tools/ci/hosts.py)",
    "lts_fix.py": "`flow.py lts-fix` settles a refused `lts` push by merging `origin/lts` into main's tip with `-s "
                  "ours` and pushing that: it decides for the person what lts held, which the kit's push_lts.py leaves "
                  "to a person (its `refused(..)` word), and it also rebuilds EnIde's board on its Mac",
}
NO_REASON = re.compile(r"optional|not every project|no project needs|not needed", re.I)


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
        self.assertEqual(sorted((set(NOT_PORTED) | set(ENIDE_ONLY)) & shipped), [])
        for name, (row, why) in NOT_PORTED.items():
            with self.subTest(name=name):
                self.assertIn(name, PLAN.get(row, ()), f"{row} is not the plan row that ports {name}")
                self.assertGreater(len(why), 40)
                self.assertNotRegex(why, NO_REASON)
        for name, why in ENIDE_ONLY.items():
            with self.subTest(name=name):
                self.assertNotIn(name, [f for files in PLAN.values() for f in files])
                self.assertGreater(len(why), 40)
                self.assertNotRegex(why, NO_REASON)


if __name__ == "__main__":
    unittest.main()
