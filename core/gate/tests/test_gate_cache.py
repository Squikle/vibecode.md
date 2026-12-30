"""`gate_cache.py`: a part that ran whole and green on the same inputs is reused, never one red, capped or stale;
a lane's re-gate carries the green test files its fix did not touch."""
import json
import os
import shutil
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

from reds import RUN
from test_gate import Base, Repo, core, gate, gate_reds
from test_hosts import SH, hosts
import gate_history  # noqa: E402

gate_history = sys.modules["gate_history"]
gate_cache = sys.modules["gate_cache"]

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
        runs, result = len(self.ran()), self.gate(docs)[1]
        self.assertEqual((result["verdict"], self.ran()[runs:], result["parts"][0]["carried_files"]),  # a document may be the cause
                         ("GREEN", ["tests/t_b.py"], {"tests/t_a.py": red[:8], "tests/t_c.py": red[:8]}))
        runs, (plan, result) = len(self.ran()), self.gate(self.repo.commit("the very same files"))
        part = result["parts"][0]
        # a red once seen under load (3 of 10 runs, never again in 88): say the part and the gates it read, each with what
        # `gate_cache.sources` skips a source for (its `carry` key against the docs gate's, a `CARRY_OFF` flag, `at`)
        read = [(r["sha"][:8], r.get("at"), r.get("verdict"), {k: p[k] for k in ("carry", "passed", *gate_cache.CARRY_OFF)
                                                               if k in p})
                for r in gate_history.gates(core.out_dir(self.config)) for p in r.get("parts", [])[:1] if isinstance(p, dict)]
        self.assertIn("reused", part, f"{part}\n{gate.describe(plan)}\n{read}")
        self.assertEqual((result["verdict"], len(self.ran()), part["reused"], part["carried_files"]),
                         ("GREEN", runs, f"carried {docs[:8]}, 3 files",
                          {"tests/t_a.py": red[:8], "tests/t_b.py": docs[:8], "tests/t_c.py": red[:8]}))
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

    def test_a_part_that_is_never_kept_carries_nothing(self):
        self.part["cache"] = False
        self.gate(self.repo.commit("red", {"tests/t_b.py": "bad"}))
        plan, result = self.gate(self.repo.commit("fix", {"tests/t_b.py": "fixed"}))
        self.assertEqual(("carried" in plan["parts"][0], result["verdict"], self.ran()[-1]),
                         (False, "GREEN", "tests/t_a.py tests/t_b.py"))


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
                "parts": [dict(p) for p in config["parts"]], "own": core.reds(core.out_dir(config) / f"{sha[:8]}.red")}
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

    def test_a_part_that_reads_the_commit_runs_each_time(self):
        """Its result hangs on more than the files, so it says `"cache": false`: a later commit of the very same files has a
        private mail. The part beside it is reused."""
        mail = {**self.part, "name": "mail", "cmd": f'"{sys.executable}" -I mail.py', "junit": ""}
        first = self.repo.commit("mail", {"mail.py": "import subprocess, sys\nsaid = subprocess.run(['git', 'log', '-1', "
                                          "'--format=%ae'], capture_output=True, text=True).stdout\nsys.exit('private' in said)\n"})
        self.repo.git("-c", "user.email=me@private.example", "commit", "-q", "--allow-empty", "-m", "the same files")
        private = self.repo.git("rev-parse", "HEAD")
        for said in (False, "false", None):
            with self.subTest(cache=said):
                config = {**self.config, "parts": [self.part, {**mail, "cache": said}]}
                self.assertEqual(self.gate(first, config)["verdict"], "GREEN")
                unit, own = (result := self.gate(private, config))["parts"]
                self.assertEqual((unit.get("reused"), own.get("reused"), result["verdict"]),
                                 (f"reused {first[:8]} 0m", None, "NEW-RED"))
                (core.out_dir(config) / f"{private[:8]}.red").unlink()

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
                           ("an error", {"name": "unit", "passed": 1, "error": "exit 2"}),
                           ("waited", {"name": "unit", "passed": 1, "waited": "180 min"}),
                           ("busy", {"name": "unit", "passed": 1, "busy": True, "reason": "game"}),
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


@unittest.skipIf(not SH, "no POSIX sh on this machine (the host side, `hosts.HOST`, is sh)")
class Elsewhere(Base):
    """A part of another machine, `box`: a local `sh -c` in place of ssh. `ran.txt` has a sign for each of its runs."""

    def setUp(self):
        super().setUp()
        self.repo = Repo(self.main)
        self.sha = self.repo.commit("root", {"unit.py": UNIT, "src/a.py": "1"})
        self.box = (self.main.parent / f"{self.main.name}-box").as_posix()
        if " " in self.box:
            self.skipTest(f"a host folder takes no space: {self.box}")
        self.addCleanup(shutil.rmtree, self.box, True)
        run = f'"{Path(sys.executable).as_posix()}" -I unit.py "{self.main.as_posix()}"'
        self.far = {"name": "far", "host": "box", "remote": True, "cmd": run, "paths": ["*"], "junit": ".work/junit/u.xml", "timeout": 5}
        self.config = {**self.config, "name": "dev", "parts": [self.far], "remote": None, "stop_reds": 0,
                       "hosts": [{"name": "box", "ssh": "box", "folder": self.box, "os": "?"}]}
        for at, name, new in ((gate_reds, "load_known", lambda: []), (hosts, "carrier", lambda host: [SH, "-c"])):
            hook = mock.patch.object(at, name, new)
            hook.start(), self.addCleanup(hook.stop)

    def plan(self, sha: str, config: dict) -> dict:
        return {"sha": sha, "base": "", "since": "", "mode": "auto", "files": 1, "why": {}, "skipped": [], "options": {},
                "parts": [dict(p) for p in config["parts"]], "own": core.reds(core.out_dir(config) / f"{sha[:8]}.red")}

    def gate(self, sha: str = "", config: dict | None = None) -> tuple[str, str | None, int]:
        """The verdict, what the part of `box` says of its reuse, and how many times it ran."""
        config = config or self.config
        result, before = gate.do_run(config, self.plan(sha or self.sha, config), False), getattr(self, "count", 0)
        self.count = len((self.main / "ran.txt").read_text())
        return result["verdict"], next(p for p in result["parts"] if p["name"] == "far").get("reused"), self.count - before

    def test_a_green_part_of_another_machine_is_reused_on_that_machine_only(self):
        ran, reused = ("GREEN", None, 1), ("GREEN", f"reused {self.sha[:8]} 0m", 0)
        self.assertEqual(self.gate(), ran)
        same = self.repo.commit("the very same files")
        self.assertEqual(self.gate(same), reused)
        with mock.patch.object(hosts, "system", lambda host: "Darwin box 25.1.0 arm64"):
            self.assertEqual(self.gate(same), ran)  # the name leads to another machine or system now
        moved = {**self.config, "hosts": [{**self.config["hosts"][0], "ssh": "other"}]}
        self.assertEqual(self.gate(same, moved), ran)
        with mock.patch.object(hosts, "system", lambda host: ""):
            self.assertEqual([self.gate(same), self.gate(same)], [ran, ran])  # it does not say who it is: nothing is known
        never = {**self.config, "parts": [{**self.far, "cache": False}]}
        self.assertEqual([self.gate(same, never), self.gate(same, never)], [ran, ran])
        self.assertEqual(self.gate(self.repo.commit("src", {"src/a.py": "2"})), ran)

    def test_a_host_that_answers_oddly_breaks_no_gate(self):
        """What the host itself prints when it is asked who it is, its login text too: a gate runs on, reused or not."""
        ran = ("GREEN", None, 1)
        for name, asked, second in (("a line that is no UTF-8", r"printf 'Acc\350s\n'; printf 'Acc\350s\n' >&2", "reused"),
                                    ("an exit that is not 0", 'eval "$0"; exit 1', None)):
            with self.subTest(name), mock.patch.object(hosts, "carrier", lambda host: [
                    SH, "-c", f'case $0 in *"gate-host look "*) {asked};; esac; eval "$0"']):
                shutil.rmtree(core.out_dir(self.config) / "cache", True)
                self.assertEqual(self.gate(), ran)
                verdict, reused, _ = self.gate()
                self.assertEqual((verdict, reused and reused.split()[0]), ("GREEN", second))
                self.assertEqual(" ok " in hosts.look(hosts.named(self.config, "box")), second is not None)
        with self.subTest("no answer in time"), mock.patch.object(hosts, "LOOK_S", 0.2), \
                mock.patch.object(hosts, "carrier", lambda host: [SH, "-c", "exec sleep 2"]):
            self.assertEqual(hosts.system(self.config["hosts"][0]), "")

    def test_a_red_there_is_never_reused_and_ends_the_older_green(self):
        red, same = self.main / "red.txt", self.repo.commit("the very same files")
        self.gate()
        red.touch()
        self.assertEqual(self.gate(config={**self.config, "cache": "fresh"}), ("NEW-RED", None, 1))
        self.assertEqual(self.gate(), ("NEW-RED", None, 1))
        red.unlink()
        self.assertEqual(self.gate(same), ("GREEN", None, 1))  # not the green before the red

    def test_a_red_there_leaves_what_passed_here(self):
        here = {**self.far, "name": "here", "cmd": "exit 0", "junit": ""}
        del here["host"], here["remote"]
        config = {**self.config, "parts": [here, self.far]}
        (self.main / "red.txt").touch()
        self.assertEqual(self.gate(config=config)[0], "NEW-RED")
        self.assertEqual(list(gate_cache.Cache(config, self.plan(self.sha, config)).hits), ["here"])

    def test_a_share_of_a_split_part(self):
        """The green of a share is of its own files, and a red is noted under the part's name."""
        share = {**self.far, "of": "unit", "share": "1 of 2", "runs": [["a"]]}
        plan = self.plan(self.sha, {**self.config, "parts": [share]})
        gate_cache.Cache(self.config, plan).keep([{"name": "far", "passed": 1, "failed": 0, "where": "remote"}])
        red = {"part": "unit", "at": time.time() + 1, "open": False, "files": None, "sha": self.sha, "old": False}
        for name, change, below, hit in (("the same files", {}, [], True), ("other files", {"runs": [["b"]]}, [], False),
                                         ("a red since, in a commit below", {}, [red], False)):
            with self.subTest(name):
                asked = {**plan, "parts": [{**share, **change}], "below": below}
                self.assertEqual("far" in gate_cache.Cache(self.config, asked).hits, hit)

    def test_the_older_way_to_another_machine_is_never_reused(self):
        old = {k: v for k, v in self.far.items() if k != "host"}
        cache = gate_cache.Cache(self.config, self.plan(self.sha, {**self.config, "parts": [old]}))
        self.assertEqual(cache.keep([{"name": "far", "passed": 1, "failed": 0, "where": "remote"}]), [])


if __name__ == "__main__":
    unittest.main()
