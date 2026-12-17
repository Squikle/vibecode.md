"""`merge_vault.py`: integrate.py's VAULT MISS run before the merge, by `flow.py ready-check` (its `vault` row) and by
a watch (`watch_refusal`: one build a run, nothing cached on a raise)."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import kit_tree

sys.path.insert(0, str(kit_tree.WORK))
import ready_check  # noqa: E402

ENV = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "t",
       "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
# a stand-in vaultify.py: each .md holding BAD is a miss, printed as the real one prints them
VAULTIFY = '''import json, pathlib, sys
src = pathlib.Path(sys.argv[sys.argv.index("--src") + 1])
bad = sorted(p.relative_to(src).as_posix() for p in src.rglob("*.md") if "BAD" in p.read_text(encoding="utf-8"))
for b in bad:
    print(f"miss: BAD in {b}", file=sys.stderr)
print(json.dumps({"misses": len(bad)}))
sys.exit(1 if bad else 0)
'''


def git(root: Path, *a: str) -> str:
    return subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True, check=True, env=ENV).stdout.strip()


def commit(root: Path, files: dict, msg: str) -> str:
    for rel, body in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(body, encoding="utf-8")
    git(root, "add", "-A")
    git(root, "commit", "-qm", msg)
    return git(root, "rev-parse", "HEAD")


class VaultRow(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        git(self.root, "init", "-q", "-b", "main")
        commit(self.root, {"tools/vault/vaultify.py": VAULTIFY, "docs/a.md": "# A\n", "docs/HANDOVER.md": "# H\n",
                           "docs/specs/x.md": "# x\n", "tools/a.py": ""}, "base")
        self.base = git(self.root, "rev-parse", "HEAD")
        self.old = ready_check.ROOT
        ready_check.ROOT = self.root

    def tearDown(self):
        ready_check.ROOT = self.old
        self.tmp.cleanup()

    def lane(self, files: dict, main: dict | None = None) -> str:
        git(self.root, "checkout", "-q", "-b", "lane", self.base)
        head = commit(self.root, files, "lane")
        git(self.root, "checkout", "-q", "main")
        if main:
            commit(self.root, main, "main")
        return head

    def test_the_vault_row_by_what_the_branch_touches(self):
        cases = [  # (lane's files, main's files after the fork, the row's start)
            ({"docs/a.md": "# A\nBAD\n"}, None, "FAIL VAULT MISS: BAD in docs/a.md"),
            ({"tools/a.py": "x = 1\n"}, None, "PASS"),
            ({"docs/a.md": "# A\nfine\n"}, None, "PASS"),
            ({"docs/specs/x.md": "# lane\n"}, {"docs/specs/x.md": "# main\n"}, "TODO not yet"),
            ({"docs/HANDOVER.md": "# H\nBAD lane\n"}, {"docs/HANDOVER.md": "# H\nmain\n"}, "PASS"),  # main's side kept
        ]
        for files, main, want in cases:
            with self.subTest(files=files):
                head = self.lane(files, main)
                said = ready_check.vault(head, self.root)
                self.assertTrue(said.startswith(want), said)
                self.assertEqual(ready_check.verdict([("vault", said, "fix")]), int(want.startswith("FAIL")))
                git(self.root, "reset", "-q", "--hard", self.base)
                git(self.root, "branch", "-q", "-D", "lane")

    def test_a_miss_main_already_holds_is_marked_and_still_a_fail(self):
        head = self.lane({"docs/a.md": "# A\nBAD\n"})
        work = self.root / ".work"
        work.mkdir()
        (work / "vault-alert.json").write_text(json.dumps({"misses": ["BAD in docs/a.md"]}), encoding="utf-8")
        said = ready_check.vault(head, self.root)
        self.assertEqual(said, "FAIL VAULT MISS: BAD in docs/a.md (on main: .work/vault-alert.json)")

    def test_a_build_that_raises_is_a_todo_and_never_the_watchs_crash(self):
        mv = ready_check.merge_vault
        for error in (subprocess.TimeoutExpired("vaultify.py", 120), subprocess.CalledProcessError(128, "git")):
            with self.subTest(error=type(error).__name__):
                def boom(*a, **k):
                    raise error
                saved = mv.branch_misses, mv.changed_vault
                mv.branch_misses, mv.changed_vault = boom, lambda root, head, main_ref="main": ["docs/a.md"]
                try:
                    self.assertEqual(ready_check.vault("abc", self.root),
                                     f"TODO the vault check failed: {type(error).__name__}")
                    state = {"built": 0, "dirty": False, "cache": None, "docs": None}
                    sha = type("Done", (), {"stdout": "f" * 40})()
                    self.assertEqual(mv.watch_refusal(self.root / ".work", "abc", lambda *a: sha, state), "")
                    self.assertEqual((state["built"], state["cache"], state["dirty"]), (1, {}, False))
                finally:
                    mv.branch_misses, mv.changed_vault = saved


if __name__ == "__main__":
    unittest.main()
