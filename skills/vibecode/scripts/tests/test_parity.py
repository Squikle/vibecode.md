"""Parity with the source project, the one the kit is cut from: each workflow piece ported from it lands in the
setups that get it (PORTED, checked in a deployed tree).
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1].parent
ANSWERS = {"PROJECT": "demo", "VAULT": False, "KMAP": True, "CI_FARM": True, "OPS_WATCH": True, "WIN_COMPAT": True,
           "USAGE": "tokens", "M_PRODUCT": "p/top", "M_COORD": "p/top",
           "M_EXEC": "p/mid", "M_EXEC_HARD": "p/top", "M_REVIEW": "p/top", "M_REVIEW_DELTA": "p/mid",
           "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small", "M_BUILDER": "p/mid"}
# deployed path: the setups that get it (the source project's file in the comment)
PORTED = {
    ".opencode/commands/digest.md": ("solo", "team-2"),  # .opencode/commands/digest.md
    "tools/work/digest.py": ("solo", "team-2"),  # tools/coordinate/digest.py
    "tools/work/digest_data.py": ("solo", "team-2"),  # tools/coordinate/digest_data.py
    ".opencode/plugins/relpath-guard.js": ("team-2",),  # .opencode/plugins/relpath-guard.ts
    "tools/work/relpath.mjs": ("team-2",),
    "tools/work/role_gate.py": ("solo", "team-2"),  # tools/coordinate/role_gate.py
    "tools/work/role_ctx.py": ("solo", "team-2"),
    "tools/work/gate_log.py": ("solo", "team-2"),  # role_gate.py's log and --stats
    "tools/work/gate_coord.py": ("solo", "team-2"),
    "tools/work/spawn_check.py": ("solo", "team-2"),  # tools/coordinate/spawn_check.py
    "tools/work/row_ledger.py": ("solo", "team-2"),  # tools/coordinate/row_ledger.py
    "tools/work/lane-start.py": ("team-2",),  # tools/coordinate/lane-start.py
    # tools/coordinate/ledger.py: covered by `flow.py note` (team-2), the coordinator log's one clock-stamped writer;
    # its test's cases are test_flow.py's test_the_log_line_never_joins_the_last_one
    "tools/work/sessions.py": ("team-2",),  # tools/flow/sessions.py
    "tools/work/prune.py": ("team-2",),  # tools/flow/prune.py
    "tools/work/cold.py": ("team-2",),  # tools/flow/cold.py
    "tools/work/backlog_stale.py": ("team-2",),  # tools/flow/backlog_stale.py
    "tools/work/restart_oc.py": ("team-2",),  # tools/flow/restart_oc.py
    "tools/work/precommit.py": ("solo", "team-2"),  # tools/docs/precommit.py
    "tools/work/lk_ci.py": ("solo", "team-2"),  # tools/lane/lk.py's status, reds
    "tools/work/lk_test.py": ("solo", "team-2"),  # tools/lane/lk.py's test
    "docs/workflow/tools.md": ("solo", "team-2"),
    "tools/work/merge_text.py": ("solo", "team-2"),  # tools/coordinate/merge_text.py (kit-port-merge)
    # kit-port-kmap-vault; ANSWERS has the vault off and the other packs on, so only its two doc readers land (kmap's)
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
    "tools/work/python_stub.py": ("team-2",),  # tools/coordinate/python_stub.py
    "tools/work/ready.py": ("team-2",),  # tools/coordinate/ready.py, the log `.work/coordinator-log.md`
    "tools/work/watchdog.py": ("team-2",),  # tools/coordinate/watchdog.py, run by jobs.json's `watchdog` job
    "tools/work/eta.py": ("team-2",),  # tools/coordinate/eta.py, the kit's `Waits on` column
    "tools/work/news_pins.py": ("team-2",),  # tools/coordinate/news_pins.py, pins by worktree, not by project key
    "tools/work/tree_watch.py": ("team-2",),  # tools/coordinate/tree_watch.py, its web/node_modules line cut
    # kit-providers
    "tools/work/provider.py": ("solo", "team-2"),  # tools/coordinate/provider.py, its agy adapter and PROFILES
    "tools/work/roles.json": ("solo", "team-2"),  # tools/coordinate/roles.json, a role's `models` per provider
    "tools/work/ext_lane.py": ("team-2",),  # tools/coordinate/gemini_lane.py, any adapter's CLI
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


if __name__ == "__main__":
    unittest.main()
