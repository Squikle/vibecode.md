"""The kit is deployed onto itself (`docs/ARCHITECTURE.md` "Layout", the root copy): its roles, docs and tools at the
repository's top, rendered from `templates/` by the answers in the record `tools/work/kit.json`. Red when a template
changed and the copy was not upgraded, when the copy was edited by hand, when it lacks an upgrade step's fix by hand
(`kit_fixes.py`), when a role file no longer matches the
registry, or when a role's start read is missing at the top: a session started there would read a file that is not
there, or an old one. Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_portable import REPO  # noqa: E402

sys.path.insert(0, str(REPO / "skills" / "vibecode" / "scripts"))
import kit_fixes  # noqa: E402
import kit_upgrade  # noqa: E402

FIX = ("the root copy is generated: edit skills/vibecode/templates/<group>/<path> instead, then run"
       " `python3 -I -X utf8 skills/vibecode/scripts/deploy.py upgrade . --apply` at the top and commit both")
# what the doc check reads besides the docs: copied with them into a temp top for the red case
CHECK_READS = ("AGENTS.md", "docs", ".opencode/agents", "tools/work/helper.md", "tools/work/check-docs.py")
# the registry's agent keys a plugin reads to refuse a call (git-guard.js `guarded`, git_argv.mjs `kitSets`)
GUARDS = ("delete_guard", "git_argv", "git_deny", "main_commit", "main_merge_ff_only")


def run(*args: str, cwd: Path) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-I", "-X", "utf8", *args], cwd=cwd, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")


class SelfDeploy(unittest.TestCase):
    def test_the_root_copy_equals_its_templates(self):
        rows = kit_upgrade.plan(REPO)[0]
        off = [f"{word} {path}" + (f" ({note})" if note else "") for word, path, note in rows if word != "SAME"]
        self.assertEqual(off, [], FIX)

    def test_the_root_copy_lacks_no_upgrade_fix(self):
        """A fix in a file the upgrade never writes (the registry): `plan` is SAME, `roles.py check` green, the fix
        still missing; its CHANGELOG upgrade step says what to merge by hand."""
        self.assertEqual(kit_fixes.missing(REPO, kit_upgrade.plan(REPO)[3]), [])

    def test_the_root_registry_keeps_each_guard_its_template_sets(self):
        """A guard key the template's registry sets on a role, the root's sets alike: a key other roles hold already
        passes `kit_fixes` (70efe0a's `delete_guard` on the planning roles missed the root; only the root's
        tools/work tests ran red, and no merge runs them)."""
        read = lambda p: json.loads(p.read_text(encoding="utf-8"))["roles"]
        mine, kit = read(REPO / "tools/work/roles.json"), read(REPO / "skills/vibecode/templates/always/tools/work/roles.json")
        off = [f"{role}.agent.{key}: {mine.get(role, {}).get('agent', {}).get(key)!r}, the template's {r['agent'][key]!r}"
               for role, r in kit.items() for key in GUARDS if key in r.get("agent", {})
               and mine.get(role, {}).get("agent", {}).get(key) != r["agent"][key]]
        self.assertEqual(off, [], "merge each into tools/work/roles.json (`roles.py set` or by hand)")

    def test_the_root_registry_keeps_the_template_s_helper_block(self):
        """`helper_block` is kit text each agent file and `tools/work/helper.md` carry: the root's is the template's
        (a line added to the template's alone never reached the root's agents)."""
        read = lambda p: json.loads(p.read_text(encoding="utf-8"))["helper_block"]
        self.assertEqual(read(REPO / "tools/work/roles.json"),
                         read(REPO / "skills/vibecode/templates/always/tools/work/roles.json"),
                         "copy the template's `helper_block` into tools/work/roles.json, then `tools/work/roles.py gen`")

    def test_the_root_role_files_match_the_registry(self):
        done = run("tools/work/roles.py", "check", cwd=REPO)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-600:])

    def test_every_start_read_is_at_the_top(self):
        done = run("tools/work/check-docs.py", cwd=REPO)
        self.assertEqual(done.returncode, 0, (done.stdout + done.stderr)[-600:])

    def test_a_missing_start_read_is_red(self):
        for role, gone in (("product", "docs/VISION.md"), ("architect", "docs/ARCHITECTURE.md"),
                           ("librarian", "docs/workflow/librarian.md")):
            with self.subTest(role=role), tempfile.TemporaryDirectory() as tmp:
                top = Path(tmp)
                for rel in CHECK_READS:
                    src, dst = REPO / rel, top / rel
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    (shutil.copytree if src.is_dir() else shutil.copyfile)(src, dst)
                (top / gone).unlink()
                done = run("tools/work/check-docs.py", cwd=top)
                self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
                self.assertIn(gone, done.stdout + done.stderr)


if __name__ == "__main__":
    unittest.main()
