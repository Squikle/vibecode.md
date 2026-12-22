"""`kit gate ship <sha>` against a bare repository on this disk: what is pushed, what is refused, what a repeat does."""
import contextlib
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Repo, core, gate_ship


class Ship(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.origin, self.repo = self.root / "origin.git", Repo(self.root / "tree")
        core.git("init", "-q", "--bare", "-b", "main", str(self.origin), cwd=self.root)
        self.repo.git("remote", "add", "origin", str(self.origin))
        self.m0 = self.repo.commit("m0", {"a.py": "0"})
        self.repo.git("push", "-q", "origin", "main")
        self.m1 = self.repo.commit("m1", {"a.py": "1"})
        self.m2 = self.repo.commit("m2", {"docs/a.md": "2"})  # `main` has moved on past m1
        (self.repo.root / ".work/ci").mkdir(parents=True)

    def gated(self, sha: str, **more) -> None:
        self.json(sha).write_text(json.dumps({"sha": sha, "verdict": "GREEN", "mode": "auto", "seconds": 1, "parts": [],
                                              "skipped": [], "shipped": {}, **more}), encoding="utf-8")

    def json(self, sha: str) -> Path:
        return self.repo.root / f".work/ci/{sha[:8]}.json"

    def ship(self, sha: str, dry=False, **ship) -> tuple[str, int]:
        with contextlib.redirect_stdout(io.StringIO()):
            line = gate_ship.ship(sha, types.SimpleNamespace(dry_run=dry),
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

    def test_refused_and_nothing_pushed(self):
        self.repo.git("checkout", "-q", "-b", "lane")
        lane = self.repo.commit("lane", {"c.py": "x"})
        self.repo.git("checkout", "-q", "main")
        for name, sha, result, want in (
                ("not in main", lane, {}, "NOT-IN-MAIN"),
                ("red", self.m1, {"verdict": "NEW-RED"}, "NOT-GREEN"),
                ("an --only run", self.m1, {"mode": "only"}, "NOT-GATED"),
                ("the merge below it untested", self.m2, {"since": self.m1}, "UNTESTED")):
            with self.subTest(name):
                self.gated(sha, **result)
                line, code = self.ship(sha)
                self.assertEqual((self.word(line), code, self.there()), (want, 1, self.m0), line)
        for name, since in (("from origin/main on", {"since": self.m0}), ("a file from before `since`", {})):
            with self.subTest(name):
                self.gated(self.m2, **since)
                line, code = self.ship(self.m2, dry=True)
                self.assertEqual(code, 0, line)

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
