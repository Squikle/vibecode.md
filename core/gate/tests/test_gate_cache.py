"""`gate_cache.py`: a part that ran whole and green on the same inputs is reused, never one red, capped or stale;
a lane's re-gate carries the green test files its fix did not touch."""
import json
import os
import shutil
import sys
import time
import unittest
from unittest import mock

from test_gate import Base, Repo, core, gate, gate_reds, gate_ship
import gate_history  # noqa: E402

gate_history = sys.modules["gate_history"]

gate_cache, gate_base = sys.modules["gate_cache"], sys.modules["gate_base"]

UNIT = """import sys
from pathlib import Path
ran = Path(sys.argv[1]) / "ran.txt"  # the test's main folder: the part runs in the sha's export
ran.write_text((ran.read_text() if ran.exists() else "") + "x")
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
red = (Path(sys.argv[1]) / "red.txt").exists()
out.write_text('<testsuite><testcase classname="t" name="a" file="t.py">' + ('<failure>boom</failure>' if red else '')
               + '</testcase></testsuite>')
sys.exit(1 if red else 0)
"""


RUN = """import sys
from pathlib import Path
files = sys.argv[2:] or sorted(f.as_posix() for f in Path("tests").glob("t_*.py"))
log = Path(sys.argv[1]) / "ran.txt"  # the test's main folder: one line a run, the files it ran
log.write_text((log.read_text() if log.exists() else "") + " ".join(files) + "\\n")
out = Path(".work/junit/u.xml")
out.parent.mkdir(parents=True, exist_ok=True)
bad = [f for f in files if "bad" in Path(f).read_text()]
out.write_text("<testsuite>" + "".join(f'<testcase classname="t" name="{f}" file="{f}">'
               + ("<failure>boom</failure>" if f in bad else "") + "</testcase>" for f in files) + "</testsuite>")
sys.exit(1 if bad else 0)
"""


class ReportFolder(Base):
    """A part's `junit` folder is there before its run: a trial's first gate went red on a runner that writes its report
    into `.work/junit/` but never makes it (kit-trial-fixes-2 4.3)."""

    def test_the_report_folder_is_made_before_the_run(self):
        repo = Repo(self.main)
        repo.commit("root", {"run.py": "from pathlib import Path\nPath('.work/junit/u.xml').write_text("
                             "'<testsuite><testcase classname=\"t\" name=\"a\" file=\"t.py\"/></testsuite>')\n"})
        repo.git("checkout", "-q", "-b", "lane")
        sha = repo.commit("lane", {"src/a.py": "1"})
        part = {"name": "unit", "cmd": f'"{sys.executable}" -I run.py', "junit": ".work/junit/u*.xml", "paths": ["*"],
                "light": True, "timeout": 5}
        config = {**self.config, "name": "dev", "parts": [part], "remote": None, "stop_reds": 0, "cache": False}
        hook, here = gate_reds.load_known, os.getcwd()
        gate_reds.load_known = lambda: []
        os.chdir(self.main)
        try:
            result = gate.do_run(config, gate.build_plan(config, sha, "main", None, None), False, False, "lane")
        finally:
            gate_reds.load_known = hook
            os.chdir(here)
        self.assertEqual(result["verdict"], "GREEN", result.get("line"))


class Carry(Base):
    """A lane's re-gate runs the test files its fix touched and carries the rest from an earlier gate of the lane."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root", {"run.py": RUN, "src/a.py": "1", "tests/t_a.py": "ok", "tests/t_b.py": "ok"})
        self.repo.git("checkout", "-q", "-b", "lane")
        run = f'"{sys.executable}" -I run.py "{self.main}"'
        self.part = {"name": "unit", "cmd": run, "files_cmd": run + " {files}", "match": ["tests/t_*.py"],
                     "junit": ".work/junit/u.xml", "paths": ["*"], "inputs": ["src/*", "tests/*", "run.py"],
                     "light": True, "timeout": 5}
        self.config = {**self.config, "name": "dev", "parts": [self.part], "remote": None, "stop_reds": 0}
        self.hook, self.here = gate_reds.load_known, os.getcwd()
        gate_reds.load_known = lambda: []
        os.chdir(self.main)  # the plan's git runs where `gate.py` runs: the main tree

    def tearDown(self):
        gate_reds.load_known = self.hook
        os.chdir(self.here)
        super().tearDown()

    def gate(self, sha: str) -> tuple[dict, dict]:
        plan = gate.build_plan(self.config, sha, "main", None, None)
        return plan, gate.do_run(self.config, plan, False, False, "lane")

    def ran(self) -> list[str]:
        return (self.main / "ran.txt").read_text().splitlines()

    def test_a_fix_regate_runs_only_what_it_touched(self):
        red = self.repo.commit("red", {"tests/t_b.py": "bad", "tests/t_c.py": "ok"})
        result = self.gate(red)[1]
        self.assertEqual((result["verdict"], self.ran()[-1]), ("NEW-RED", "tests/t_a.py tests/t_b.py tests/t_c.py"))
        fix = self.repo.commit("fix", {"tests/t_b.py": "ok"})
        plan, result = self.gate(fix)
        self.assertIn(f"carry=(1 run: tests/t_b.py; 2 carried from {red[:8]})", gate.describe(plan))
        self.assertEqual((result["verdict"], self.ran()[-1]), ("GREEN", "tests/t_b.py"))
        self.assertIn(f"| unit 1/0 (carried {red[:8]}, 2 files) |", result["line"])
        out = core.out_dir(self.config)
        at = json.loads((out / f"{fix[:8]}.json").read_text(encoding="utf-8"))["at"]
        for sha in (red, fix):  # both gates in one second, as fast ones are: `at` is rounded to it
            path = out / f"{sha[:8]}.json"
            path.write_text(json.dumps({**json.loads(path.read_text(encoding="utf-8")), "at": at}), encoding="utf-8")
        docs = self.repo.commit("docs", {"docs/x.md": "1"})
        runs, (plan, result) = len(self.ran()), self.gate(docs)
        part = result["parts"][0]
        # a red once seen under load (3 of 10 runs, never again in 88): say the part and the gates it read, each with what
        # `gate_cache.sources` skips a source for (its `carry` key against the docs gate's, a `CARRY_OFF` flag, `at`)
        read = [(r["sha"][:8], r.get("at"), r.get("verdict"), {k: p[k] for k in ("carry", "passed", *gate_cache.CARRY_OFF)
                                                               if k in p})
                for r in gate_history.gates(core.out_dir(self.config)) for p in r.get("parts", [])[:1] if isinstance(p, dict)]
        self.assertIn("reused", part, f"{part}\n{gate.describe(plan)}\n{read}")
        self.assertEqual((result["verdict"], len(self.ran()), part["reused"], part["carried_files"]),
                         ("GREEN", runs, f"carried {fix[:8]}, 3 files",
                          {"tests/t_a.py": red[:8], "tests/t_b.py": fix[:8], "tests/t_c.py": red[:8]}))
        for path in ("src/a.py", "tool.cfg"):  # an input, and a file that is no part's
            with self.subTest(path):
                runs, (plan, result) = len(self.ran()), self.gate(self.repo.commit(path, {path: "2"}))
                self.assertEqual(("carried" in plan["parts"][0], self.ran()[runs:]),
                                 (False, ["tests/t_a.py tests/t_b.py tests/t_c.py"]))

    def test_a_file_red_in_a_later_run_is_never_carried(self):
        """`flaky.txt` makes t_b.py red. The whole gate of `one` was green, or red elsewhere; then an `--only` run."""
        text = RUN.replace('if "bad" in Path(f).read_text()', 'if "bad" in Path(f).read_text() '
                                                             'or "t_b" in f and (Path(sys.argv[1]) / "flaky.txt").exists()')
        one = self.repo.commit("one", {"run.py": text, "tests/t_c.py": "ok"})
        flaky = self.main / "flaky.txt"
        self.assertEqual(self.gate(one)[1]["verdict"], "GREEN")
        docs = self.repo.commit("docs", {"tests/t_c.py": "ok 2"})
        flaky.touch()
        only = gate.do_run(self.config, gate.build_plan(self.config, docs, "main", None, ["tests/t_b.py"]), False)
        self.assertEqual(only["verdict"], "NEW-RED")
        for name, sha in (("the same commit", docs), ("one above it", self.repo.commit("next", {"docs/x.md": "1"}))):
            with self.subTest(name):
                plan, result = self.gate(sha)
                self.assertEqual((result["verdict"], "tests/t_b.py" in plan["parts"][0].get("carried_files", {})),
                                 ("NEW-RED", False), result["line"])
                self.assertEqual("tests/t_a.py" in plan["parts"][0].get("carried_files", {}), sha != docs)
        flaky.unlink()
        self.assertEqual(self.gate(docs)[1]["verdict"], "GREEN")

    def test_gates_of_one_second_are_newest_by_their_time(self):
        # Two sibling lanes merged into the head, both gated in one second (`at` ties): `at_ns` says which is newer,
        # whichever sha sorts first; an old record (no `at_ns`) is read by its `at`.
        root = self.repo.git("rev-parse", "HEAD")
        one = self.repo.commit("one", {"tests/t_b.py": "ok"})
        self.repo.git("checkout", "-q", "-b", "two", root)
        two = self.repo.commit("two", {"docs/two.md": "1"})
        self.repo.git("checkout", "-q", "lane")
        self.repo.git("-c", "user.name=t", "-c", "user.email=t@t", "merge", "-q", "--no-edit", "two")
        head = self.repo.git("rev-parse", "HEAD")
        out = core.out_dir(self.config)
        out.mkdir(parents=True, exist_ok=True)
        part = [{"name": "unit", "carry": "k", "passed": 1}]
        for newer in (one, two):
            with self.subTest(newer=newer[:8]):
                for p in out.glob("*.json"):
                    p.unlink()
                for sha, ns in ((one, 100_400_000_000), (two, 100_200_000_000)):
                    ns = ns if sha == newer else ns - 300_000_000
                    (out / f"{sha[:8]}.json").write_text(json.dumps({"sha": sha, "at": 100, "at_ns": ns, "parts": part}))
                (out / f"{root[:8]}.json").write_text(json.dumps({"sha": root, "at": 99, "parts": part}))
                found = gate_cache.sources(gate_history.gates(out), "unit", "k", head, self.main, 100.0)
                self.assertEqual([r["sha"] for r, _ in found], [newer, ({one, two} - {newer}).pop(), root])

    def test_what_never_carries(self):
        root = self.repo.git("rev-parse", "main")
        red = self.repo.commit("red", {"tests/t_b.py": "bad"})
        self.gate(red)
        fix = self.repo.commit("fix", {"tests/t_b.py": "fixed"})
        self.repo.git("checkout", "-q", "-b", "side", "main")
        side = self.repo.commit("side", {"tests/t_b.py": "side"})
        path = core.out_dir(self.config) / f"{red[:8]}.json"
        entry = json.loads(path.read_text(encoding="utf-8"))
        for name, sha, config, change, picked, only, want in (
                ("carries", fix, self.config, {}, None, None, True),
                ("its `at` rounded up", fix, self.config, {"at": time.time() + 0.5}, None, None, True),
                ("13 h old", fix, self.config, {"at": time.time() - 13 * 3600}, None, None, False),
                ("another config", fix, {**self.config, "parts": [{**self.part, "timeout": 6}]}, {}, None, None, False),
                ("--fresh", fix, {**self.config, "cache": "fresh"}, {}, None, None, False),
                ("cache off", fix, {**self.config, "cache": False}, {}, None, None, False),
                ("--only", fix, self.config, {}, None, ["unit"], False),
                ("not an ancestor", side, self.config, {}, None, None, False),
                ("a sha in the base", root, self.config, {}, ["unit"], None, False)):
            with self.subTest(name):
                path.write_text(json.dumps({**entry, **change}), encoding="utf-8")
                plan = gate.build_plan(config, sha, "main", picked, only)
                self.assertEqual("carried" in plan["parts"][0], want)


class OpenRed(Base):
    """A red ends only when a later run of its commit runs its part, with the files red in it, and that passes. Until then
    each gate of the commit runs the part whole, and no green counts. `red.txt`, or a `lib/b.py` that says BAD, makes
    `t_b.py` of `unit` red."""

    def setUp(self):
        super().setUp()
        self.repo, self.red, self.out = Repo(self.main), self.main / "red.txt", core.out_dir(self.config)
        text = RUN.replace('if "bad" in Path(f).read_text()', 'if "t_b" in f and ("BAD" in Path("lib/b.py").read_text() '
                           'or (Path(sys.argv[1]) / "red.txt").exists())').replace("<failure>boom", "<failure>tests/t_b.py:1 boom")
        self.repo.commit("root", {"run.py": text, "src/a.py": "1", "lib/b.py": "1", "tests/t_a.py": "", "tests/t_b.py": "",
                                  "map.json": '{"map": [{"paths": ["src/*"], "tests": ["tests/t_a.py"]}]}'})
        self.repo.git("checkout", "-q", "-b", "lane")
        run = f'"{sys.executable}" -I run.py "{self.main}"'
        self.unit = {"name": "unit", "cmd": run, "files_cmd": run + " {files}", "match": ["tests/t_*.py"], "pick": "map.json",
                     "junit": ".work/junit/u.xml", "paths": ["src/*"], "light": True, "timeout": 5}
        lint = {"name": "lint", "cmd": f'"{sys.executable}" -c ""', "paths": ["lib/*"], "light": True, "timeout": 5}
        self.config = {**self.config, "name": "dev", "parts": [self.unit, lint], "remote": None, "stop_reds": 0}
        self.hook, self.here = gate_reds.load_known, os.getcwd()
        gate_reds.load_known = lambda: []
        os.chdir(self.main)

    def tearDown(self):
        gate_reds.load_known = self.hook
        os.chdir(self.here)
        super().tearDown()

    def gate(self, sha: str, base: str = "main", parts=None, only=None) -> str:
        return gate.do_run(self.config, gate.build_plan(self.config, sha, base, parts, only), False)["verdict"]

    def passes(self, sha: str) -> bool:
        """What the merge asks; `status`, which asks as `ship` does, must say the same."""
        path = self.out / f"{sha[:8]}.json"
        result = json.loads(path.read_text(encoding="utf-8"))
        merge = result["verdict"] in core.SHIPPABLE and core.ended(self.out / sha[:8], path)
        self.assertEqual(merge, gate_ship.status(self.config, sha)[1] == 0 and result["verdict"] in core.SHIPPABLE)
        return merge

    def ran(self) -> list[str]:
        return (self.main / "ran.txt").read_text().splitlines()

    def whole(self) -> bool:
        return self.ran()[-1] == "tests/t_a.py tests/t_b.py"

    def test_no_gate_that_leaves_the_red_part_out_ends_it(self):
        everything = ["unit", "lint"]
        for name, files, runs in (
                ("the part is off in the plan", {"lib/b.py": "2"}, [({}, "GREEN"), ({"only": ["unit"]}, "NEW-RED")]),
                ("--all, then the plain gate", {"lib/b.py": "2"}, [({"parts": everything}, "NEW-RED")]),
                ("its red file is not in the pick", {"src/a.py": "2"},
                 [({}, "GREEN"), ({"only": ["tests/t_b.py"]}, "NEW-RED")]),
                ("a base inside the batch", {"lib/b.py": "2"}, [({"parts": everything}, "NEW-RED")])):
            with self.subTest(name):
                self.red.touch()
                shutil.rmtree(self.out / "cache", ignore_errors=True)
                self.repo.git("checkout", "-q", "-B", "lane", "main")
                below = self.repo.commit(name, files)
                sha = self.repo.commit("docs", {"docs/x.md": name})
                for how, said in runs:
                    self.assertEqual(self.gate(sha, **how), said)
                self.assertFalse(self.passes(sha))
                base = below if name == "a base inside the batch" else "main"
                for _ in "12":  # and the next one
                    self.assertEqual((self.gate(sha, base), self.whole()), ("NEW-RED", True))
                    self.assertFalse(self.passes(sha))
                self.red.unlink()
                self.assertEqual((self.gate(sha, base), self.whole(), self.passes(sha)), ("GREEN", True, True))
                plan = gate.build_plan(self.config, sha, base, None, None)  # it is over: the plan is the diff's again
                self.assertNotIn("open_red", str(plan["parts"]))

    def test_what_ends_a_red_and_what_does_not(self):
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        self.assertEqual((self.gate(sha), self.passes(sha)), ("GREEN", True))
        self.red.touch()
        self.assertEqual(self.gate(sha, only=["tests/t_b.py"]), "NEW-RED")
        self.red.unlink()
        is_open = lambda: bool(core.opened(self.config, sha))
        for name, how, still in (("another file", {"only": ["tests/t_a.py"]}, True), ("the file", {"only": ["tests/t_b.py"]}, False)):
            with self.subTest(name):
                self.assertEqual((self.gate(sha, **how), is_open(), self.passes(sha)), ("GREEN", still, False))
        self.assertEqual((self.gate(sha), self.passes(sha)), ("GREEN", True))  # the older green began before the red

    def test_an_old_red_passes_its_own_gate_and_ends_nothing(self):
        """Red at the base too: the merge takes that, and each later gate judges it again, at its own base. The commit below
        broke `unit` outside its `paths`, and is not in `origin/main` yet."""
        root, there = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main"
        self.unit["rerun"] = self.unit["cmd"] + " {file}"
        for name, before in (("its first gate", []), ("NEW in an `--only` run before", [("NEW-RED", {"only": ["unit"]})]),
                             ("in an `--only` run after a green", [("GREEN", {}), ("KNOWN-RED", {"only": ["unit"]})])):
            with self.subTest(name):
                self.repo.git("checkout", "-q", "-B", "main", root)
                self.repo.git("update-ref", there, root)
                below = self.repo.commit(f"breaks unit, {name}", {"lib/b.py": "BAD"})
                self.repo.git("checkout", "-q", "-B", "lane")
                sha = self.repo.commit("lane", {"lib/c.py": name})
                for said, how in before:
                    with mock.patch.object(gate_base, "unfit", lambda *a, said=said: "" if said != "NEW-RED" else "dear"):
                        self.assertEqual(self.gate(sha, **how), said)
                if before[1:]:
                    self.assertFalse(self.passes(sha))
                with mock.patch.object(gate_base, "unfit", lambda *a: ""):
                    self.assertEqual(self.gate(sha, parts=None if before else ["unit", "lint"]), "KNOWN-RED")
                self.assertTrue(self.passes(sha))  # from here on by the real `unfit`: each gate is shorter than its base check
                self.assertEqual((self.gate(sha, only=["unit"]), self.passes(sha)), ("KNOWN-RED", True))  # nothing new
                self.repo.git("checkout", "-q", "-B", "main", sha)
                self.assertEqual((self.gate(sha, there), self.passes(sha)), ("NEW-RED", False))
                self.repo.git("update-ref", there, below)  # the red is out: known, and no longer in the way
                self.assertEqual((self.gate(sha, there), self.passes(sha)), ("KNOWN-RED", True))
                result = json.loads((self.out / f"{sha[:8]}.json").read_text(encoding="utf-8"))
                self.assertEqual(gate_ship.not_ready(sha, self.main, result, self.config, None), "")

    def test_a_red_of_a_commit_below_is_looked_at_again(self):
        """What ships is a range: `unit` is red by `lib/b.py`, which its `paths` do not name, and that was noted one commit
        below. The result here decides; the line below stays as it is."""
        root, there, everything = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main", ["unit", "lint"]
        self.repo.git("update-ref", there, root)
        self.unit["rerun"] = self.unit["cmd"] + " {file}"
        self.repo.git("checkout", "-q", "main")
        self.repo.commit("breaks unit", {"lib/b.py": "BAD"})
        self.repo.git("checkout", "-q", "-B", "lane")
        below = self.repo.commit("lane", {"lib/c.py": "1"})
        with mock.patch.object(gate_base, "unfit", lambda *a: ""):
            self.assertEqual(self.gate(below, parts=everything), "KNOWN-RED")  # an old red: the merge takes it
        path = self.out / f"{below[:8]}.red"
        noted = path.read_bytes()
        self.repo.git("checkout", "-q", "-B", "beside", root)  # a green `unit` on the same inputs, stored after that red
        self.assertEqual(self.gate(self.repo.commit("beside", {"docs/y.md": "1"}), parts=everything), "GREEN")
        self.repo.git("checkout", "-q", "main")
        self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
        merge = self.repo.git("rev-parse", "HEAD")
        self.repo.git("checkout", "-q", "-B", "top", below)
        top, mended = self.repo.commit("on top", {"docs/x.md": "1"}), self.repo.commit("mended", {"lib/b.py": "2"})
        for name, sha, how, want in (("the merge of its lane", merge, {}, "NEW-RED"), ("a commit on top", top, {}, "NEW-RED"),
                                     ("by --all", top, {"parts": everything}, "NEW-RED"),
                                     ("mended by the next one", mended, {}, "GREEN")):
            with self.subTest(name):
                if sha != merge:  # else `below` is on `main`, and its red an old one there
                    self.repo.git("branch", "-q", "-f", "main", root)
                ran = len(self.ran())
                self.assertEqual((self.gate(sha, there, **how), self.passes(sha)), (want, want == "GREEN"))
                self.assertEqual("tests/t_a.py tests/t_b.py" in self.ran()[ran:], True)
                self.assertEqual(path.read_bytes(), noted)
        self.assertEqual(len(self.ran()) - ran, 1)
        off = {"name": "unit", "off": True, "reason": core.UNTOUCHED}
        for name, change, line, runs, skips in (
                ("the part has another name now", {"parts": [{**self.unit, "name": "unit2"}, self.config["parts"][1]]}, noted,
                 ["lint"], [{**off, "name": "unit2"}]),
                ("a line that cannot be read: every part that this machine can run",
                 {"parts": [*self.config["parts"], {**self.unit, "name": "far", "remote": True},
                            {**self.unit, "name": "box", "host": "box"}]}, noted[:20], ["unit", "lint"],
                 [{**off, "name": "far"}, {**off, "name": "box"}])):
            with self.subTest(name):
                for other in self.out.glob("*.red"):
                    other.unlink()
                path.write_bytes(line)
                plan = gate.build_plan({**self.config, **change}, mended, there, None, None)
                self.assertEqual(([p["name"] for p in plan["parts"]], plan["skipped"], plan["blocked"]), (runs, skips, ""))

    def test_a_part_that_runs_anyway_looks_at_the_red_below(self):
        """Its `paths` run `unit` at the merge, but a pick, a stored green or a carry would leave out `t_b.py`, noted as red
        in the lane."""
        root, there, everything = self.repo.git("rev-parse", "main"), "refs/remotes/origin/main", ["unit", "lint"]
        self.repo.git("update-ref", there, root)
        whole = {**self.unit, "pick": None, "paths": ["src/*", "tests/*"]}
        for n, (name, unit, change, green) in enumerate((
                ("a pick", self.unit, "src/a.py", ""), ("a green of the same inputs", self.unit, "src/a.py", "beside"),
                ("a carry from below it, gated after it", whole, "tests/t_a.py", "root"))):
            with self.subTest(name):
                self.config["parts"][0] = unit
                self.repo.git("checkout", "-q", "-B", "main", root)
                beside = self.repo.commit(name, {change: f"# {n}"})
                self.repo.git("checkout", "-q", "-B", "lane", root)
                self.assertEqual(self.gate(self.repo.commit(name, {"lib/b.py": f"BAD {n}"}), only=["unit"]), "NEW-RED")
                if green:
                    self.assertEqual(self.gate(beside if green == "beside" else root, there, parts=everything), "GREEN")
                self.repo.git("checkout", "-q", "main")
                self.repo.git("merge", "-q", "--no-ff", "-m", "merge", "lane")
                merge = self.repo.git("rev-parse", "HEAD")
                self.assertEqual((self.gate(merge, there), self.passes(merge)), ("NEW-RED", False))
                result = json.loads((self.out / f"{merge[:8]}.json").read_text(encoding="utf-8"))
                self.assertIn("NEW-RED", gate_ship.not_ready(merge, self.main, result, self.config, None))
                mended, ran = self.repo.commit("mended", {"lib/b.py": f"good {n}"}), len(self.ran())
                self.assertEqual((self.gate(mended, there), self.passes(mended)), ("GREEN", True))
                self.assertEqual([("tests/t_b.py" in line) for line in self.ran()[ran:]], [True])
                after = self.repo.commit("after", {"docs/x.md": name})  # `unit` was looked at above the red: carried from there
                self.assertEqual((self.gate(after, there), self.passes(after), len(self.ran()) - ran), ("GREEN", True, 1))

    def test_a_red_noted_below_after_the_gate_was_planned(self):
        """The gate of the tip could not see it. `ship` asks for one more, which does; a red closed since holds nobody up."""
        self.repo.git("update-ref", "refs/remotes/origin/main", "main")
        self.repo.git("checkout", "-q", "main")
        below, tip = self.repo.commit("below", {"lib/b.py": "2"}), self.repo.commit("tip", {"src/a.py": "2"})
        path = self.out / f"{tip[:8]}.json"

        def run(which: str) -> None:
            if which == "the red below is noted":
                self.red.touch()
            sha, how, want = ((tip, {}, "GREEN") if which == "the tip's gate" else
                              (below, {"only": ["unit"]}, "NEW-RED" if self.red.exists() else "GREEN"))
            self.config["cache"] = which == "the tip's gate"  # below, `red.txt` alone changes: no stored green there
            self.assertEqual(self.gate(sha, "origin/main", **how), want)
            self.red.unlink(missing_ok=True)

        late, closed = "the red below is noted", "it passes there"
        for name, steps, want in (
                ("none", ["the tip's gate"], ""), ("a late one", [late], "after"), ("closed again", [closed], ""),
                ("late, then the tip's gate again", [late, "the tip's gate"], ""),
                ("the one it knew closed, another late: as many as before", [closed, late], "after"),
                ("a result of an older `core/gate`", ["the tip's gate", "no `below`"], "does not say"),
                ("the same, and nothing open below", [closed], "")):
            with self.subTest(name):
                for step in steps:
                    if step == "no `below`":
                        path.write_text(json.dumps({k: v for k, v in json.loads(path.read_text(encoding="utf-8")).items()
                                                    if k != "below"}), encoding="utf-8")
                    else:
                        run(step)
                line = gate_ship.not_ready(tip, self.main, json.loads(path.read_text(encoding="utf-8")), self.config, None)
                self.assertEqual([w in line for w in ("NOT-GREEN", want, below[:8], "unit", f"kit gate run {tip[:8]} --base")]
                                 if want else line, [True] * 5 if want else "", line)

    def test_a_line_that_cannot_be_read_is_open_and_hides_no_later_one(self):
        """A gate killed while it wrote, or a full disk, left half a line."""
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        path = self.out / f"{sha[:8]}.red"
        self.assertEqual(self.gate(sha), "GREEN")
        path.write_bytes(b'{"sha": "' + sha.encode())
        self.assertFalse(self.passes(sha))
        self.red.touch()
        self.assertEqual(self.gate(sha, only=["unit"]), "NEW-RED")
        self.assertEqual([(e["part"], e["open"]) for e in core.reds(path)], [(None, True), ("unit", True)])
        self.red.unlink()
        self.assertEqual((self.gate(sha), self.whole(), self.passes(sha)), ("GREEN", True, True))
        self.assertEqual(len(core.reds(path)), 2)

    def test_a_part_that_is_gone_or_left_out_ends_nothing(self):
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        self.red.touch()
        self.assertEqual(self.gate(sha, parts=["unit"]), "NEW-RED")
        unit, lint = self.config["parts"]
        for name, change, says in (
                ("gone", {"parts": [lint]}, "name the part again"), ("no part at all", {"parts": []}, "name the part again"),
                ("on a machine left out", {"parts": [{**unit, "host": "far"}, lint], "no_remote": True}, "without --no-remote"),
                ("on a machine this one does not know", {"parts": [{**unit, "remote": True}, lint]}, "name its `remote`"),
                ("there", {}, "")):
            with self.subTest(name):
                plan = gate.build_plan({**self.config, **change}, sha, "main", None, None)
                said = plan.get("blocked", "")
                self.assertEqual((bool(said), says in said, "a new commit" in said), (bool(says), True, bool(says)), said)
                self.assertEqual("without --no-remote" in said, "without --no-remote" in says, said)
        self.config["parts"] = [lint]
        self.assertEqual((self.gate(sha), self.passes(sha)), ("GREEN", False))

    def test_a_split_part_and_a_blind_test(self):
        """By hand-made results: the parts ran on other machines. A share's red is its part's; every share must pass."""
        sha = self.repo.commit("lib", {"lib/b.py": "2"})
        shares = [{"name": f"unit-{n}", "of": "unit", "runs": [[f"tests/t_{f}.py"]]} for n, f in (("one", "a"), ("two", "b"))]
        bad = [{"id": "t::b", "file": "tests/t_b.py"}]
        ok = [{"name": p["name"], "of": "unit", "passed": 1, "failed": 0} for p in shares]
        red = {**ok[1], "failed": 1, "reds": bad, "new": bad}
        blind = {"unsure": [], "ids": [{"suite": "s", "id": "t::c", "reasons": {"unit": "", "far": ""}, "listed": False, "red": True}]}
        self.out.mkdir(parents=True)

        def note(parts, planned=shares, found=None):
            result = {"sha": sha, "at": time.time(), "verdict": "", "parts": parts, "blind": found}
            gate_cache.note(self.config, result, planned, core.reds(self.out / f"{sha[:8]}.red"))
            return [e["part"] for e in core.opened(self.config, sha)]
        for name, args, want in (
                ("a red share", ([ok[0], red],), ["unit"]), ("only one share ran", ([ok[0]],), ["unit"]),
                ("one waited", ([ok[0], {**ok[1], "waited": "x"}],), ["unit"]),
                ("the red share first, a green one last: both lines", ([red, ok[0]], shares[::-1]), ["unit", "unit"]),
                ("both passed", (ok,), []),
                ("blind", (ok, shares, blind), ["unit", "far"]),
                ("blind, of a file this base leaves out", (ok, shares, {**blind, "ids": [{**blind["ids"][0], "red": False}]}),
                 ["unit", "far"]),
                ("a suite that cannot tell", (ok, shares, {"unsure": ["s"], "ids": []}), ["unit", "far"]),
                ("it runs somewhere", ([*ok, {"name": "far", "passed": 1, "failed": 0}], [*shares, {"name": "far"}],
                                       {"unsure": [], "ids": []}), [])):
            with self.subTest(name):
                self.assertEqual(note(*args), want)
                if name == "a red share":
                    plan = gate.build_plan(self.config, sha, "main", None, None)
                    self.assertEqual([p["name"] for p in plan["parts"]], ["unit", "lint"])


class Reuse(Base):
    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.repo.commit("root", {"unit.py": UNIT, "src/a.py": "1", "docs/x.md": "1"})
        self.part = {"name": "unit", "cmd": f'"{sys.executable}" -I unit.py "{self.main}"', "paths": ["*"],
                     "inputs": ["src/*", "*.py"], "junit": ".work/junit/u.xml", "light": True, "timeout": 5}
        self.config = {**self.config, "name": "dev", "parts": [self.part], "remote": None, "stop_reds": 0}
        self.hook = gate_reds.load_known
        gate_reds.load_known = lambda: []

    def tearDown(self):
        gate_reds.load_known = self.hook
        super().tearDown()

    def gate(self, sha: str, config: dict | None = None, mode: str = "auto") -> dict:
        config = config or self.config
        plan = {"sha": sha, "base": "", "since": "", "mode": mode, "files": 1, "why": {}, "skipped": [], "options": {},
                "parts": [dict(p) for p in config["parts"]]}
        return gate.do_run(config, plan, False, False, "")

    def runs(self) -> int:
        ran = self.main / "ran.txt"
        return len(ran.read_text()) if ran.exists() else 0

    def test_a_green_part_on_the_same_inputs_is_reused(self):
        first = self.repo.git("rev-parse", "HEAD")
        self.assertEqual(self.gate(first)["verdict"], "GREEN")
        docs = self.repo.commit("docs only", {"docs/x.md": "2"})
        src = self.repo.commit("src", {"src/a.py": "2"})
        self.repo.git("update-index", "--chmod=+x", "src/a.py")
        mode = self.repo.commit("mode", {})
        nobodys = self.repo.commit("a file no part has", {"tool.cfg": "1"})
        for name, sha, config, runs, reused in (
                ("the same sha", first, None, 1, f"reused {first[:8]} 0m"),
                ("a file outside its inputs", docs, None, 1, f"reused {first[:8]} 0m"),
                ("an input changed", src, None, 2, None),
                ("an input's mode changed", mode, None, 3, None),
                ("a file that is no part's changed", nobodys, None, 4, None),
                ("that one again", nobodys, None, 4, f"reused {nobodys[:8]} 0m"),
                ("--fresh", src, {**self.config, "cache": "fresh"}, 5, None),
                ("cache off", src, {**self.config, "cache": False}, 6, None),
                ("another part config", src, {**self.config, "parts": [{**self.part, "timeout": 6}]}, 7, None)):
            with self.subTest(name):
                result = self.gate(sha, config)
                self.assertEqual((self.runs(), result["parts"][0].get("reused"), result["verdict"]),
                                 (runs, reused, "GREEN"))
                if reused:
                    self.assertIn(f"| unit 1/0 ({reused}) |", result["line"])

    def test_a_newer_red_ends_the_reuse_of_an_older_green(self):
        sha, red = self.repo.git("rev-parse", "HEAD"), self.main / "red.txt"
        self.assertEqual(self.gate(sha)["verdict"], "GREEN")
        red.touch()
        for name, config in (("--fresh", {**self.config, "cache": "fresh"}), ("the next one", None)):
            with self.subTest(name):
                self.assertEqual(self.gate(sha, config)["verdict"], "NEW-RED")

    def test_a_red_only_run_of_a_file_ends_it_too(self):
        """Green whole; `--only src/a.py` red, and green again: the older green is not the last word (`core.ended`, which
        `kit merge` asks too), is not reused, nor on another commit with the same inputs."""
        self.part.update(files_cmd=self.part["cmd"] + " {files}", match=["src/*"])
        sha, red, out = self.repo.git("rev-parse", "HEAD"), self.main / "red.txt", core.out_dir(self.config)
        docs, path = self.repo.commit("docs only", {"docs/x.md": "2"}), out / f"{sha[:8]}.json"
        only = {**self.config, "parts": [{**self.part, "files": ["src/a.py"]}]}
        last = lambda: core.ended(out / sha[:8], path)
        self.assertEqual((self.gate(sha)["verdict"], last()), ("GREEN", True))
        red.touch()
        self.assertEqual((self.gate(sha, only, "only")["verdict"], last()), ("NEW-RED", False))
        red.unlink()
        self.assertEqual((self.gate(sha, {**only, "cache": "fresh"}, "only")["verdict"], last()), ("GREEN", False))
        for name, at in (("another commit", docs), ("the same", sha)):
            with self.subTest(name):
                shutil.rmtree(out / "cache") if name == "the same" else None
                runs = self.runs()
                self.assertEqual((self.gate(at)["verdict"], self.runs() - runs), ("GREEN", 1))
        self.assertTrue(last())

    def test_a_stored_green_that_could_not_be_deleted_is_not_reused(self):
        sha, red = self.repo.git("rev-parse", "HEAD"), self.main / "red.txt"
        self.gate(sha)
        red.touch()
        with mock.patch.object(gate_cache.Cache, "drop", lambda *a: None):
            self.gate(sha, {**self.config, "cache": "fresh"})
        self.assertEqual(self.gate(sha)["verdict"], "NEW-RED")

    def test_what_is_never_stored_or_reused(self):
        sha = self.repo.git("rev-parse", "HEAD")
        for name, part in (("a red", {"name": "unit", "passed": 0, "failed": 1, "reds": [{"id": "a"}]}),
                           ("capped", {"name": "unit", "passed": 3, "failed": 0, "capped": {"stopped": 5}}),
                           ("an error", {"name": "unit", "error": "exit 2"}),
                           ("waited", {"name": "unit", "waited": "180 min"}),
                           ("busy", {"name": "unit", "busy": True, "reason": "game"}),
                           ("remote", {"name": "unit", "passed": 1, "failed": 0, "where": "remote"}),
                           ("reused", {"name": "unit", "passed": 1, "failed": 0, "reused": "reused 1 0m"})):
            with self.subTest(name):
                cache = gate_cache.Cache(self.config, {"sha": sha, "mode": "auto", "parts": [self.part]})
                self.assertEqual(cache.keep([part]), [])
        cache = gate_cache.Cache(self.config, {"sha": sha, "mode": "auto", "parts": [self.part]})
        self.assertEqual(cache.keep([{"name": "unit", "passed": 1, "failed": 0, "where": "host"}]), ["unit"])

    def test_a_stale_entry_runs(self):
        sha = self.repo.git("rev-parse", "HEAD")
        plan = {"sha": sha, "mode": "auto", "parts": [self.part]}
        gate_cache.Cache(self.config, plan).keep([{"name": "unit", "passed": 1, "failed": 0}])
        path = next((self.main / ".work" / "ci" / "cache").glob("*.json"))
        entry = json.loads(path.read_text(encoding="utf-8"))
        for name, change, hit in (("fresh", {}, True), ("13 h old", {"at": time.time() - 13 * 3600}, False),
                                  ("another version", {"v": 0}, False)):
            with self.subTest(name):
                path.write_text(json.dumps({**entry, **change}), encoding="utf-8")
                self.assertEqual("unit" in gate_cache.Cache(self.config, plan).hits, hit)

    def test_an_only_run_reuses_a_full_run_never_the_other_way(self):
        sha = self.repo.git("rev-parse", "HEAD")
        full, only = ({"sha": sha, "mode": m, "parts": [self.part]} for m in ("auto", "only"))
        gate_cache.Cache(self.config, only).keep([{"name": "unit", "passed": 1, "failed": 0}])
        self.assertNotIn("unit", gate_cache.Cache(self.config, full).hits)
        gate_cache.Cache(self.config, full).keep([{"name": "unit", "passed": 1, "failed": 0}])
        self.assertIn("unit", gate_cache.Cache(self.config, only).hits)

    def test_a_fault_is_a_miss(self):
        cache = gate_cache.Cache(self.config, {"sha": "0" * 40, "mode": "auto", "parts": [self.part]})
        self.assertEqual((cache.hits, cache.keep([{"name": "unit", "passed": 1, "failed": 0}])), ({}, []))

    def test_the_code_hash_leaves_the_tests_out(self):
        root = self.main / "ci"
        (root / "tests").mkdir(parents=True)
        (root / "gate.py").write_text("a")
        before = gate_cache.code_hash(root)
        for name, change, same in (("tests/test_x.py", "x", True), ("gate_x.py", "x", False)):
            with self.subTest(name):
                (root / name).write_text(change)
                self.assertEqual(gate_cache.code_hash(root) == before, same)


if __name__ == "__main__":
    unittest.main()
