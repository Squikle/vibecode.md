"""kit.py: a command reaches its part, a lane is judged by main's copy, every end has its exit code."""
import os
import re
import shutil
import sys

import common
from scratch import CORE, Project

CLI = '''import common
def main(argv):
    print("WHO", argv)
    word = argv[1] if argv[1:] else ""
    if word == "refuse": common.refuse("no", "yes")
    if word == "held": raise common.Held("x", "wait", 3)
    if word == "crash": 1 / 0
    if word.isdigit(): return int(word)
    return 0
'''


class Kit(Project):
    def setUp(self):
        super().setUp()
        for top, who in ((self.main, "main"), (self.lane, "lane")):
            for name in ("kit.py", "common.py", "selftest.py"):
                self.put(top / "tools/kit" / name, (CORE / name).read_text(encoding="utf-8"))
            self.put(top / "tools/kit/tick/cli.py", CLI.replace("WHO", who))

    def kit(self, top, *argv, cwd=None):
        return common.run([sys.executable, "-I", "-X", "utf8", top / "tools/kit/kit.py", *argv], 60, cwd=cwd or top)

    def test_each_end_has_its_exit_code(self):
        for argv, code, out, err in (
                (("tick", "once"), 0, "main ['tick', 'once']", ""), (("tick", "1"), 1, "main", ""),
                (("tick", "refuse"), 1, "", "gate: no; fix: yes\n"), (("tick", "held"), 3, "", "gate: x; fix: wait\n"),
                (("tick", "crash"), 2, "", "ZeroDivisionError"), (("tick", "6"), 6, "main", ""),
                (("start", "x"), 2, "", "not built"), (("nope",), 2, "", "no command 'nope'"), ((), 2, "", ""),
                (("find", "x"), 2, "", "gate: kit find: not built; fix: add find/cli.py\n"),
                (("--help",), 0, "selftest", "")):
            with self.subTest(argv=argv):
                done = self.kit(self.main, *argv)
                self.assertEqual(done.returncode, code, done.stderr)
                self.assertIn(out, done.stdout)
                self.assertIn(err, done.stderr)

    def test_a_lane_runs_mains_copy_and_its_own_only_when_main_has_none(self):
        for cwd in (self.lane, self.main):
            done = self.kit(self.lane, "tick", "3", cwd=cwd)
            self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "main ['tick', '3']\n", ""))
        shutil.rmtree(self.main / "tools")
        done = self.kit(self.lane, "tick")
        self.assertEqual((done.returncode, done.stdout), (0, "lane ['tick']\n"))
        self.assertIn("own copy", done.stderr)

    def test_selftest_runs_the_code_beside_it_and_counts(self):
        test = "import unittest, os, common\nclass T(unittest.TestCase):\n def test_a(self): self.assertTrue(%s)\n"
        home = f"os.path.expanduser('~') != {os.path.expanduser('~')!r} and os.path.isfile(os.path.expanduser('~/.gitconfig'))"
        self.put(self.lane / "tools/kit/tick/tests/test_a.py", test % home)
        self.assertRegex(self.kit(self.lane, "selftest", "tick").stdout, r"^TESTS ok 1 \d+s\n$")
        self.put(self.lane / "tools/kit/find/tests/test_a.py", test.replace(" def", " @unittest.skip('x')\n def") % 1)
        self.assertRegex(self.kit(self.lane, "selftest", "find").stdout, r"^TESTS ok 1, 1 skipped \d+s\n$")
        shutil.rmtree(self.lane / "tools/kit/find")
        self.put(self.lane / "tools/kit/view/tests/test_a.py", test % "False")
        self.put(self.lane / "tools/kit/view/tests/test_b.py", "import nothing_here\n")
        done = self.kit(self.lane, "selftest")
        self.assertEqual(done.returncode, 1)
        self.assertRegex(done.stdout, r"^TESTS RED 2/2 \d+s\n$")
        self.assertIn("nothing_here", done.stderr)
        self.assertEqual(self.kit(self.lane, "selftest", "gate").returncode, 2)
        self.put(self.lane / "tools/kit/tick/tests/test_b.py", "import os\n")
        done = self.kit(self.lane, "selftest", "tick")
        self.assertRegex(done.stdout, r"^TESTS RED 1/1 \d+s\n$")
        self.assertRegex(done.stderr, r"test_b\.py(.|\n)*no test")

    def test_selftest_says_where_a_stopped_file_stood(self):
        code = (CORE / "selftest.py").read_text(encoding="utf-8")
        self.put(self.lane / "tools/kit/selftest.py", re.sub(r"(?m)^FILE_S = \d+", "FILE_S = 5", code))
        self.put(self.lane / "tools/kit/tick/tests/test_a.py", "import unittest, time\nclass T(unittest.TestCase):\n"
                 " def test_a(self): pass\n def test_b(self): print('its own words')\n def test_c(self): time.sleep(60)\n")
        done = self.kit(self.lane, "selftest", "tick")
        self.assertRegex(done.stdout, r"^TESTS RED 1/3 \d+s\n$")
        self.assertRegex(done.stderr, r"(?m)^== .*test_a\.py: stopped after 5 s, 2 tests had finished, test_a\.T\.test_c was running$")
        self.assertIn("its own words", done.stderr)
        self.assertNotIn("KIT-", done.stderr)
