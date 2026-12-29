"""`shares.py`: a part's test files cut among hosts by their rate, one part per host; a split it cannot make refuses
with its fix."""
import os
import shutil
import sys
import unittest
from pathlib import Path

from test_gate import Base, Repo, core, gate, gate_reds
from test_hosts import SH

hosts, shares, skips = sys.modules["hosts"], sys.modules["shares"], sys.modules["skips"]
BOX = {"name": "box", "ssh": "box", "folder": "ci/a", "os": "linux", "tests_per_min": 2}
BOX2 = {"name": "box2", "ssh": "box2", "folder": "ci/b", "os": "linux"}
UNIT = {"name": "unit", "cmd": "x", "paths": ["*"], "files_cmd": "run {files}", "match": ["tests/*.py"],
        "junit": "u.xml", "split": ["box", "box2"], "suite": "unit"}


class Cut(unittest.TestCase):
    def test_heaviest_first_to_the_host_that_ends_it_soonest(self):
        for name, among, want in (
                ("rates 2 and 1", [BOX, {**BOX2, "tests_per_min": 1}], [["a", "c"], ["b"]]),
                ("one with no rate: the mean of those given", [BOX, BOX2], [["a"], ["b", "c"]]),
                ("no rate at all: alike", [{**BOX, "tests_per_min": None}, BOX2], [["a"], ["b", "c"]]),
                ("one host: every file", [BOX], [["a", "b", "c"]])):
            with self.subTest(name):
                self.assertEqual(shares.cut({"a": 30, "b": 20, "c": 10}, among), want)
        self.assertEqual(shares.rate(BOX2, [BOX, {**BOX2, "tests_per_min": 4}]), 3.0)

    def test_a_split_it_cannot_make_refuses_with_its_fix(self):
        config = {"hosts": [BOX, BOX2]}
        for name, part, conf, want in (
                ("not a list", {**UNIT, "split": "box"}, config, "split 'box': a list of distinct host names"),
                ("a host twice", {**UNIT, "split": ["box", "box"]}, config, "a list of distinct host names"),
                ("no files_cmd", {**UNIT, "files_cmd": ""}, config, "split needs `files_cmd`, `match` and `junit`"),
                ("no hosts set", UNIT, {}, "host 'box' is not in hosts (hosts: none): the owner, or their `build` chat when they ask there, adds it to `hosts` in "
                                           ".git/vibecode/machine.json"),
                ("a rate of no number", UNIT, {"hosts": [{**BOX, "tests_per_min": "fast"}, BOX2]},
                 "host box has tests_per_min 'fast': a number over 0")):
            with self.subTest(name), self.assertRaises(SystemExit) as e:
                shares.targets(part, conf)
            self.assertIn("part unit: split", str(e.exception))
            self.assertIn(want, str(e.exception))

    def test_known_reds_and_blind_tests_read_a_share_as_its_part(self):
        item = {"id": "t::a", "name": "a", "classname": "t", "file": "tests/t_a.py"}
        known = [{"part": "unit", "test": "t::a"}]
        share = {"name": "unit-box", "of": "unit", "machine": "box"}
        self.assertIs(core.listed(item, share, known), known[0])
        self.assertIsNone(core.listed(item, {**share, "of": None}, known))
        skip = {"id": "t::a", "file": "tests/t_a.py", "reason": "no gpu"}
        ran = [{"name": "unit-box", "of": "unit", "skipped_ids": [skip]}, {"name": "unit-box2", "of": "unit",
                                                                           "skipped_ids": []}]
        got = skips.blind(ran + [{"name": "unit-dev", "skipped_ids": [skip]}],
                          [{"name": "unit", "suite": "u"}, {"name": "unit-dev", "suite": "u"}], set(), list)
        self.assertEqual((got["count"], got["unsure"], got["ids"][0]["reasons"]),
                         (1, [], {"unit": "no gpu", "unit-dev": "no gpu"}))
        got = skips.blind([ran[0], {**ran[1], "error": "x"}, {"name": "unit-dev", "skipped_ids": [skip]}],
                          [{"name": "unit", "suite": "u"}, {"name": "unit-dev", "suite": "u"}], set(), list)
        self.assertEqual((got["count"], got["unsure"]), (0, ["u"]))  # a share that broke: the suite cannot tell


RUN = """import sys
from pathlib import Path
who, files = sys.argv[1], sys.argv[2:]
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text("<testsuite>" + "".join(f'<testcase classname="{Path(f).stem}" name="{who}" file="{f}"/>' for f in files)
               + "</testsuite>")
"""


class Plan(Base):
    """The plan of a split part: one part per host, each with its share; the same files never run twice."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root", {"run.py": RUN, "tests/t_big.py": "x" * 300, "tests/t_mid.py": "x" * 200,
                                  "tests/t_low.py": "x" * 100})
        self.repo.git("checkout", "-q", "-b", "lane")
        py = Path(sys.executable).as_posix()
        self.boxes = [(self.main.parent / f"{self.main.name}-{n}").as_posix() for n in ("box", "box2")]
        self.config = {**self.config, "name": "dev", "remote": None, "stop_reds": 0, "cache": False,
                       "hosts": [{**BOX, "folder": self.boxes[0]}, {**BOX2, "folder": self.boxes[1]}],
                       "parts": [{**UNIT, "cmd": "never", "light": True, "timeout": 5, "junit": ".work/junit/u.xml",
                                  "files_cmd": f'"{py}" -I run.py share {{files}}'}]}
        self.here = os.getcwd()
        os.chdir(self.main)

    def tearDown(self):
        os.chdir(self.here)
        for box in self.boxes:
            shutil.rmtree(box, ignore_errors=True)
        super().tearDown()

    def test_one_part_per_host_with_its_share(self):
        sha = self.repo.commit("lane", {"tests/t_low.py": "y" * 100})
        plan = gate.build_plan(self.config, sha, "main", None, None)
        self.assertEqual([(p["name"], p["host"], p["remote"], p["runs"]) for p in plan["parts"]],
                         [("unit-box", "box", True, [["tests/t_big.py"]]),
                          ("unit-box2", "box2", True, [["tests/t_low.py", "tests/t_mid.py"]])])
        self.assertIn("  run  unit-box2 [box2]: ", gate.describe(plan))
        self.assertIn("2 of 3 files", gate.describe(plan))
        only = gate.build_plan(self.config, sha, "main", None, ["tests/t_mid.py", "tests/t_low.py"])
        self.assertEqual([(p["name"], p["files"]) for p in only["parts"]],
                         [("unit-box", ["tests/t_mid.py"]), ("unit-box2", ["tests/t_low.py"])])
        whole = gate.build_plan({**self.config, "no_remote": True, "hosts": []}, sha, "main", None, None)
        self.assertEqual([(p["name"], p.get("host"), p.get("runs")) for p in whole["parts"]], [("unit", None, None)])
        self.assertIn("split off (--no-remote): runs whole here", whole["why"]["unit"])
        self.config["parts"].append({"name": "unit-box", "cmd": "x", "paths": ["nothing/*"]})
        with self.assertRaises(SystemExit) as e:
            gate.build_plan(self.config, sha, "main", None, None)
        self.assertIn("split: unit-box is a part of .kit/ci.json already: rename one", str(e.exception))

    @unittest.skipIf(not SH, "no POSIX sh on this machine (the host side, `hosts.HOST`, is sh)")
    def test_each_host_runs_its_share_only(self):
        if any(" " in box for box in self.boxes):
            self.skipTest(f"a host folder takes no space: {self.boxes[0]}")
        hooks = gate_reds.load_known, hosts.carrier
        gate_reds.load_known, hosts.carrier = (lambda: []), (lambda host: [SH, "-c"])
        try:
            sha = self.repo.commit("lane", {"tests/t_low.py": "y" * 100})
            result = gate.do_run(self.config, gate.build_plan(self.config, sha, "main", None, None), False, False, "x")
        finally:
            gate_reds.load_known, hosts.carrier = hooks
        self.assertEqual([(p["name"], p["machine"], p["passed"], p.get("of"), p.get("error")) for p in result["parts"]],
                         [("unit-box", "box", 1, "unit", None), ("unit-box2", "box2", 2, "unit", None)])
        self.assertEqual(result["verdict"], "GREEN")


if __name__ == "__main__":
    unittest.main()
