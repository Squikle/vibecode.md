"""`kit gate ship <sha>` against a bare repository on this disk: what is pushed, what is refused, what a repeat does."""
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Repo, core, gate, gate_ship


class Ship(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        """One origin and one clone, copied for each test."""
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        cls.start = Path(tmp.name).resolve()
        core.git("init", "-q", "--bare", "--template=", "-b", "main", str(cls.start / "origin.git"), cwd=cls.start)
        repo = Repo(cls.start / "tree")
        repo.git("remote", "add", "origin", "../origin.git")
        cls.m0 = repo.commit("m0", {"a.py": "0", ".kit/ci.json": '{"parts": [{"name": "unit", "paths": ["*.py"]}, '
                                                                '{"name": "e2e", "paths": ["web/*"]}]}'})
        repo.git("push", "-q", "origin", "main")
        cls.m1 = repo.commit("m1", {"a.py": "1"})
        cls.m2 = repo.commit("m2", {"docs/a.md": "2"})  # `main` has moved on past m1
        (repo.root / ".work/ci").mkdir(parents=True)

    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "x"
        shutil.copytree(self.start, self.root)
        self.origin, self.repo = self.root / "origin.git", Repo.__new__(Repo)
        self.repo.root = self.root / "tree"

    @staticmethod
    def result(gated: str, **more) -> dict:
        return {"sha": gated, "verdict": "GREEN", "mode": "auto", "seconds": 1, "parts": [{"name": "unit"}, {"name": "e2e"}],
                "skipped": [], "shipped": {}, **more}

    def gated(self, sha: str, **more) -> None:
        self.json(sha).write_text(json.dumps(self.result(sha, **more)), encoding="utf-8")

    def json(self, sha: str) -> Path:
        return self.repo.root / f".work/ci/{sha[:8]}.json"

    def ship(self, sha: str, dry=False, **ship) -> tuple[str, int]:
        with contextlib.redirect_stdout(io.StringIO()):
            line = gate_ship.ship(sha, types.SimpleNamespace(dry_run=dry, config=str(self.root / "none")),
                                  {"main": str(self.repo.root), "docs_only": ["docs/*"], "ship": ship})
        return line, gate_ship.exit_of_ship(line)

    @staticmethod
    def word(line: str) -> str:
        """`MOVED`, or `FAIL <step>`: the line up to its first colon, without `SHIP <sha8>`."""
        return line.split(":")[0].split(" ", 2)[2]

    def there(self) -> str:
        return core.git("rev-parse", "refs/heads/main", cwd=self.origin)

    def other(self) -> str:
        """Someone else's commit on origin's main."""
        clone = Repo(self.root / "other")
        clone.git("pull", "-q", str(self.origin), "main")
        sha = clone.commit("theirs", {"b.py": "x"})
        clone.git("push", "-q", str(self.origin), "HEAD:main")
        return sha

    def test_a_passed_sha_under_mains_head_then_a_repeat(self):
        self.gated(self.m1, since=self.m0)
        line, code = self.ship(self.m1, dry=True)
        self.assertEqual((code, self.there(), json.loads(self.json(self.m1).read_text())["shipped"]), (0, self.m0, {}), line)
        line, code = self.ship(self.m1)
        self.assertEqual((code, self.there(), self.repo.git("rev-parse", "HEAD")), (0, self.m1, self.m2), line)
        first = json.loads(self.json(self.m1).read_text())
        self.assertEqual(first["shipped"]["line"], line)
        line, code = self.ship(self.m1)
        self.assertEqual((code, self.there()), (0, self.m1), line)
        self.assertIn("already", line)
        self.assertEqual(json.loads(self.json(self.m1).read_text()), first)

    def test_each_refusal(self):
        self.repo.git("checkout", "-q", "-b", "lane")
        lane = self.repo.commit("lane", {"c.py": "x"})
        self.repo.git("checkout", "-q", "main")
        web = self.repo.commit("web", {"web/x.js": "x"})
        config, there = {"main": str(self.repo.root)}, "refs/remotes/origin/main"
        unit, e2e, off = {"name": "unit"}, {"name": "e2e"}, "no file of its paths changed"
        shares, skip = [{"name": "unit@a", "of": "unit"}, e2e], {"parts": [unit], "skipped": [{**e2e, "reason": off}]}
        for name, sha, more, origin, want in (
                ("every part ran", self.m1, {}, "", ""),
                ("one reused, one in shares", self.m1, {"parts": [shares[0], {**e2e, "reused": "x"}]}, "", ""),
                ("not in main", lane, {}, "", "NOT-IN-MAIN"),
                ("no gate", self.m1, None, "", "NOT-GATED"),
                ("the result of another sha", self.m1, {"sha": self.m1[:8] + self.m0[8:]}, "", "NOT-GATED"),
                ("an --only run", self.m1, {"mode": "only"}, "", "NOT-GATED"),
                ("a part left out (--parts)", self.m1, {"mode": "parts", "parts": [unit]}, "", "NOT-GATED"),
                ("skipped by the plan, measured from origin/main", self.m1, {**skip, "since": self.m0}, "", ""),
                ("the same, a base below origin/main", self.m2, {**skip, "since": self.m0}, self.m1, "NOT-GATED"),
                ("the same, no base", self.m1, skip, "", "NOT-GATED"),
                ("the same in a --parts run", self.m1, {**skip, "since": self.m0, "mode": "parts"}, "", "NOT-GATED"),
                ("skipped for no reason", self.m1, {**skip, "since": self.m0, "skipped": [e2e]}, "", "NOT-GATED"),
                ("skipped for another", self.m1, {**skip, "since": self.m0, "skipped": [{**e2e, "reason": "--no-remote"}]},
                 "", "NOT-GATED"),
                ("its paths did change", web, {**skip, "since": self.m2}, self.m2, "NOT-GATED"),
                ("a share skipped", self.m1, {"parts": shares, "skipped": [{"name": "unit@b"}]}, "", "NOT-GATED"),
                *((v, self.m1, {"verdict": v}, "", "NOT-GREEN") for v in ("NEW-RED", "ERROR", "WAITED", "BUSY", "STOPPED")),
                ("the merge below it untested", self.m2, {"since": self.m1}, "", "UNTESTED"),
                ("measured from origin/main", self.m2, {"since": self.m0}, "", ""),
                ("origin moved", self.m1, {}, lane, "MOVED"),
                ("origin has no main", self.m1, {}, "gone", "NO MAIN")):
            with self.subTest(name):
                self.repo.git("update-ref", *(["-d", there] if origin == "gone" else [there, origin or self.m0]))
                result = None if more is None else self.result(sha, **more)
                line = gate_ship.not_ready(sha, self.repo.root, result, config, str(self.root / "no machine.json"))
                self.assertEqual(self.word(line) if line else "", want, line)

    def test_what_the_plan_skips_and_whether_it_ships(self):
        """The real plan of one commit measured from origin/main: the parts it runs, and the ship of its green result."""
        web = self.repo.commit("web", {"web/x.js": "x"})
        nobodys = self.repo.commit("a path no part has", {"tool.cfg": "x"})
        self.repo.git("mv", "web/x.js", "docs/x.js")
        moved = self.repo.commit("out of a part's folder", {})
        here = os.getcwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.repo.root)
        machine = str(self.root / "no machine.json")
        for name, sha, origin, runs, want in (
                ("code", self.m1, self.m0, ["unit"], ""), ("documents only", self.m2, self.m1, [], ""),
                ("a path no part has", nobodys, web, [], "NOT-GATED"), ("moved away", moved, nobodys, ["e2e"], "")):
            with self.subTest(name):
                self.repo.git("update-ref", "refs/remotes/origin/main", origin)
                config = core.of_commit({**core.DEFAULTS, "main": str(self.repo.root)}, sha, machine)
                plan = gate.build_plan(config, sha, "origin/main", None, None)
                self.assertEqual([p["name"] for p in plan["parts"]], runs)
                result = self.result(sha, **{k: plan[k] for k in ("mode", "since", "parts", "skipped")})
                line = gate_ship.not_ready(sha, self.repo.root, result, config, machine)
                self.assertEqual(self.word(line) if line else "", want, line)
                self.assertEqual("--all" in line, name == "a path no part has", line)
        plan = gate.build_plan(config, nobodys, "origin/main", ["unit", "e2e"], None)  # `--all`: a way past it
        self.repo.git("update-ref", "refs/remotes/origin/main", web)
        self.assertEqual(gate_ship.not_ready(nobodys, self.repo.root, self.result(nobodys, since=web, mode="all",
                                             parts=plan["parts"]), config, machine), "")

    def test_a_push_origin_refuses_then_the_same_ship_again(self):
        self.gated(self.m1, since=self.m0)
        hook = self.origin / "hooks" / "pre-receive"
        hook.parent.mkdir(exist_ok=True)
        hook.write_bytes(b"#!/bin/sh\necho closed for today >&2\nexit 1\n")
        hook.chmod(0o755)
        line, code = self.ship(self.m1)
        self.assertEqual((self.word(line), code, self.there()), ("FAIL push", 1, self.m0), line)
        self.assertIn("closed for today", line)
        self.assertEqual(json.loads(self.json(self.m1).read_text())["shipped"], {})
        hook.unlink()
        line, code = self.ship(self.m1)
        self.assertEqual((code, self.there()), (0, self.m1), line)

    def test_origin_moved_is_never_overwritten(self):
        """Before the fetch, and in the moment between the checks and the push."""
        self.gated(self.m1, since=self.m0)
        real, theirs = gate_ship.not_ready, []

        def late(*a):
            said = real(*a)
            theirs.append(self.other())
            return said
        with mock.patch.object(gate_ship, "not_ready", late):
            line, code = self.ship(self.m1)
        self.assertEqual((self.word(line), code, self.there()), ("FAIL push", 1, theirs[0]), line)
        line, code = self.ship(self.m1)
        self.assertEqual((self.word(line), code, self.there()), ("MOVED", 1, theirs[0]), line)

    def test_a_deploy_needs_the_checkout_and_is_owed_until_it_worked(self):
        ran, works = self.root / "ran", self.root / "works"
        script = self.root / "deploy.py"
        script.write_text(f"import pathlib, sys\nopen({str(ran)!r}, 'a').write('x')\n"
                          f"sys.exit(not pathlib.Path({str(works)!r}).exists())\n", encoding="utf-8")
        deploy = f'"{sys.executable}" "{script}"'
        self.gated(self.m1, since=self.m0)
        line, code = self.ship(self.m1, deploy=deploy)
        self.assertEqual((self.word(line), code, self.there(), ran.exists()), ("NOT-NOW", 3, self.m0, False), line)
        self.repo.git("checkout", "-q", "--detach", self.m1)
        line, code = self.ship(self.m1, deploy=deploy)
        self.assertEqual((self.word(line), code, self.there()), ("FAIL deploy", 1, self.m1), line)
        works.touch()
        for name, runs in (("the owed deploy runs", 2), ("it is not owed twice", 2)):
            with self.subTest(name):
                line, code = self.ship(self.m1, deploy=deploy)
                self.assertEqual((code, len(ran.read_text())), (0, runs), line)
        self.gated(self.m2, since=self.m1)  # documents only: no deploy, so the checkout may stand elsewhere
        line, code = self.ship(self.m2, deploy=deploy)
        self.assertEqual((code, self.there(), len(ran.read_text())), (0, self.m2, 2), line)


if __name__ == "__main__":
    unittest.main()
