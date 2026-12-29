"""No test writes into the project it was started in: not into its settings, its git index or its files, also where nobody started it by
`kit selftest`. Here stand the set-ups that many tests share, and each test that once left something there."""
import concurrent.futures
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

import common

# As a script of somebody's own does it: `common` first, so nothing in there can see that a test follows. A class without tests is a shared
# set-up, and runs around a test that does nothing.
START = """import importlib, os, sys, unittest
core, folder, module, name = sys.argv[1:]
sys.path[:0] = [os.path.join(core, folder, "tests"), core]
import common
made = getattr(importlib.import_module(module), name)
tests = unittest.defaultTestLoader.loadTestsFromTestCase(made)
if not tests.countTestCases():
    tests.addTest(type(name, (made,), {"runTest": lambda self: None})())
done = unittest.TextTestRunner().run(tests)
sys.exit(not (done.testsRun and done.wasSuccessful()))
"""
STARTED = [("branch", "scratch", "Project"), ("branch", "scratch", "Working"), ("engine", "scratch", "Project"), ("lookup", "project", "Base"),
           ("pack", "one_job", "Project"), ("roles", "world", "Project"), ("tick", "world", "World"), ("tick", "project", "Project"),
           ("view", "shop", "Shop"), ("", "project", "Project"), ("guard", "test_git_argv", "ConfigElsewhere")]


def held(top) -> dict:
    """Every file below it, git's own too, byte for byte."""
    return {x.relative_to(top).as_posix(): x.read_bytes() for x in top.rglob("*") if x.is_file()}


class Started(unittest.TestCase):
    def project(self, top):
        """One with settings of its own, a record, a staged file and one that git does not know yet."""
        ours = top / common.HIDDEN
        for path, text in ((top / "page.txt", "page\n"), (top / ".gitignore", f"/{common.HIDDEN}/\n"), (ours / ".gitignore", "/.work/\n/jobs/\n"),
                           (ours / ".kit/kit.json", '{"builders": 2}\n'), (ours / ".work/a/batch.json", '{"id": "a"}\n')):
            common.write(path, text)
        for at in top, ours:
            common.run(["git", "init", "-q", "-b", "main", at], 60)
            common.git("add", "-A", cwd=at), common.git("commit", "-q", "-m", "x", cwd=at)
            common.write(at / "staged.txt", "staged\n"), common.git("add", "staged.txt", cwd=at)
            common.write(at / "open.txt", "nobody committed it\n")

    def test_what_a_test_sets_up_leaves_the_project_it_was_started_in_as_it_was(self):
        """On 2026-12-28 the settings of a set-up went over a project's own, and into its index with six files nobody had committed: from then
        on its kit saw no chat and woke no agent."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as box:
            box = Path(box).resolve()
            self.project(box / "shop")

            def started(n):
                shop = box / str(n) / "shop"
                shutil.copytree(box / "shop", shop)
                was = held(shop)
                done = common.run([sys.executable, "-I", "-X", "utf8", "-c", START, common.HERE, *STARTED[n]], 300, cwd=shop)
                return was, held(shop), done
            with concurrent.futures.ThreadPoolExecutor(min(4, os.cpu_count() or 4)) as pool:
                for row, (was, now, done) in zip(STARTED, pool.map(started, range(len(STARTED)))):
                    with self.subTest("/".join(row)):
                        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                        self.assertEqual(now.get(f"{common.HIDDEN}/.kit/kit.json"), was[f"{common.HIDDEN}/.kit/kit.json"], "its settings")
                        self.assertEqual(sorted(x for x in {*was, *now} if was.get(x) != now.get(x)), [], "its files and git's")


if __name__ == "__main__":
    unittest.main()
