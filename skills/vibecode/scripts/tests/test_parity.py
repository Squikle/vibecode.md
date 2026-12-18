"""Parity with the source project, the one the kit is cut from: each workflow piece the source has is either shipped
(PORTED, checked in a deployed tree) or listed here with its reason and the row that would port it (NOT_PORTED). Porting one moves it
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
# deployed path: the setups that get it (the source project's file in the comment)
PORTED = {
    ".opencode/commands/digest.md": ("solo", "team-2"),  # .opencode/commands/digest.md
    "tools/work/digest.py": ("solo", "team-2"),  # tools/coordinate/digest.py
    "tools/work/digest_data.py": ("solo", "team-2"),  # tools/coordinate/digest_data.py
    "tools/work/tests/test_digest.py": ("solo", "team-2"),
    ".opencode/plugins/relpath-guard.js": ("team-2",),  # .opencode/plugins/relpath-guard.ts
    "tools/work/relpath.mjs": ("team-2",),
    "tools/work/tests/test_relpath_guard.py": ("team-2",),
    "tools/work/role_gate.py": ("solo", "team-2"),  # tools/coordinate/role_gate.py
    "tools/work/tests/test_role_gate.py": ("solo", "team-2"),
    "tools/work/tests/test_role_ctx.py": ("solo", "team-2"),  # test_role_gate.py's, split at 400 lines
    "tools/work/tests/test_spawn_gate_check.py": ("solo", "team-2"),
    "tools/work/role_ctx.py": ("solo", "team-2"),
    "tools/work/gate_log.py": ("solo", "team-2"),  # role_gate.py's log and --stats
    "tools/work/gate_coord.py": ("solo", "team-2"),
    "tools/work/tests/test_gate_coord.py": ("solo", "team-2"),
    "tools/work/spawn_check.py": ("solo", "team-2"),  # tools/coordinate/spawn_check.py
    "tools/work/row_ledger.py": ("solo", "team-2"),  # tools/coordinate/row_ledger.py
    "tools/work/lane-start.py": ("team-2",),  # tools/coordinate/lane-start.py
    "tools/work/tests/test_lane_start.py": ("team-2",),
    "tools/work/audit_prompts.py": ("solo", "team-2"),  # tools/coordinate/audit_prompts.py
    "tools/work/tests/test_audit_prompts.py": ("solo", "team-2"),
    # tools/coordinate/ledger.py: covered by `flow.py note` (team-2), the coordinator log's one clock-stamped writer;
    # its test's cases are test_flow.py's test_the_log_line_never_joins_the_last_one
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
    "tools/vault/vault_build.py": (),  # tools/vault/vault_build.py (kit-port-vault-2)
    "tools/vault/vault_views.py": (),  # tools/vault/vault_views.py (kit-port-vault-2)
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
    # kit-port-watch
    "tools/work/alive.py": ("team-2",),  # tools/coordinate/alive.py, its systems() with the jobs
    "tools/work/tests/test_alive.py": ("team-2",),
    "tools/work/guards_owed.py": ("team-2",),  # tools/coordinate/guards_owed.py, on guard-debt.py's lessons
    "tools/work/python_stub.py": ("team-2",),  # tools/coordinate/python_stub.py
    "tools/work/tests/test_guards_owed.py": ("team-2",),
    "tools/work/ready.py": ("team-2",),  # tools/coordinate/ready.py, the log `.work/coordinator-log.md`
    "tools/work/tests/test_coord_watch_ready.py": ("team-2",),  # api/tests/test_coord_watch_ready.py, test_coord_ready.py
    "tools/work/watchdog.py": ("team-2",),  # tools/coordinate/watchdog.py, run by jobs.json's `watchdog` job
    "tools/work/tests/test_watchdog.py": ("team-2",),
    "tools/work/eta.py": ("team-2",),  # tools/coordinate/eta.py, the kit's `Waits on` column
    "tools/work/tests/test_eta.py": ("team-2",),  # api/tests/test_coord_pace.py's eta part
    "tools/work/news_pins.py": ("team-2",),  # tools/coordinate/news_pins.py, pins by worktree, not by project key
    "tools/work/tree_watch.py": ("team-2",),  # tools/coordinate/tree_watch.py, its web/node_modules line cut
    "tools/work/tests/test_news_pins.py": ("team-2",),  # api/tests/test_news_pins.py, test_tree_watch.py
    # kit-providers
    "tools/work/provider.py": ("solo", "team-2"),  # tools/coordinate/provider.py, its agy adapter and PROFILES
    "tools/work/roles.json": ("solo", "team-2"),  # tools/coordinate/roles.json, a role's `models` per provider
    "tools/work/tests/test_provider.py": ("solo", "team-2"),
    "tools/work/ext_lane.py": ("team-2",),  # tools/coordinate/gemini_lane.py, any adapter's CLI
    "tools/work/tests/test_ext_lane.py": ("team-2",),  # api/tests/test_gemini_lane.py
}
# The kit-port batches of the source's kit-parity plan (section 5, 2026-12-09): each id and the source files it ports;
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
    "kit-port-vault-2": ("vault_build.py", "vault_views.py"),
    "kit-providers": ("gemini_lane.py", "provider.py", "roles.json", "roles.py", "digest.py", "digest_data.py"),
}
# source file: (the plan row that ports it, why the kit has none yet: a real dependency, never "optional")
NOT_PORTED = {
}
# doc_source.py is in neither table: the kit's find.py:55-167 holds its reader (Docs, headings, toc, section); the
# source's later doc_source commits (785a8df83, 1dac97278) serve the source's own docs only
# source files the kit never ships, with why: source-only, a product's own code
SOURCE_ONLY = {
    "ci_mac_only.py": "`gate.py run`'s second-machine-only flag: the source project runs every part on a second machine, its first "
                      "only orchestrating, and refuses its GPU-only part there (the product's own app's tests); a "
                      "kit part names its own machine with `host` (tools/ci/hosts.py)",
    "lts_fix.py": "`flow.py lts-fix` settles a refused `lts` push by merging `origin/lts` into main's tip with `-s "
                  "ours` and pushing that: it decides for the person what lts held, which the kit's push_lts.py leaves "
                  "to a person (its `refused(..)` word), and also rebuilds the product's own app on a second machine",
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
        self.assertEqual(sorted((set(NOT_PORTED) | set(SOURCE_ONLY)) & shipped), [])
        for name, (row, why) in NOT_PORTED.items():
            with self.subTest(name=name):
                self.assertIn(name, PLAN.get(row, ()), f"{row} is not the plan row that ports {name}")
                self.assertGreater(len(why), 40)
                self.assertNotRegex(why, NO_REASON)
        for name, why in SOURCE_ONLY.items():
            with self.subTest(name=name):
                self.assertNotIn(name, [f for files in PLAN.values() for f in files])
                self.assertGreater(len(why), 40)
                self.assertNotRegex(why, NO_REASON)


if __name__ == "__main__":
    unittest.main()
