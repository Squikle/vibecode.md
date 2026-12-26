"""`kit gate ship <sha>` against a bare repository on this disk: what is pushed, what is refused, what a repeat does."""
import contextlib
import http.server
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Repo, core, gate, gate_ship

import gate_cache  # noqa: E402 - test_gate put core/gate on the path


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
        self.fresh(Path(tmp.name).resolve() / "x")

    def fresh(self, root: Path) -> None:
        self.root = root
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

    def test_an_app_on_this_machine_is_asked_past_the_proxy(self):
        class Fine(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200), self.end_headers()

            def log_message(self, *_):
                pass
        app, proxy = (http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fine) for _ in range(2))
        for one in app, proxy:
            threading.Thread(target=one.serve_forever, daemon=True).start()
            self.addCleanup(one.server_close), self.addCleanup(one.shutdown)
        dead = {"http_proxy": "http://127.0.0.1:9", "no_proxy": ""}
        with mock.patch.dict(os.environ, dead), mock.patch.object(gate_ship.time, "sleep"):
            gate_ship.healthy(f"http://127.0.0.1:{app.server_port}/health")
        with mock.patch.dict(os.environ, {**dead, "http_proxy": f"http://127.0.0.1:{proxy.server_port}"}):
            gate_ship.healthy("http://shop.example/health")  # another machine's address: the user's proxy knows the way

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
        nobodys = self.repo.commit("a path no part has", {"tool.cfg": "x"})
        empty = self.repo.commit("no part", {".kit/ci.json": '{"parts": []}'})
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
                ("a path no part has, though every part ran", nobodys, {"since": web}, web, "NOT-GATED"),
                ("the same, in a gate of every part", nobodys, {"since": web, "mode": "all"}, web, ""),
                ("a ci.json without parts", empty, {"since": nobodys, "parts": []}, nobodys, "NOT-GATED"),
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

    def mark(self, sha: str, run: str, pid: int, only: str = "") -> Path:
        """The folder of the run `run`, begun by the process `pid`."""
        folder = self.json(sha).with_suffix(only)
        folder.mkdir(exist_ok=True)
        (folder / "gate.pid").write_text(f"pid {pid}\nsha {sha}\nrun {run}\n", encoding="utf-8")
        return folder

    def test_only_the_newest_run_of_a_sha_counts(self):
        """An older run was green; `run` names whose result the json is. The json is the later file in each row: a ship
        writes into it, so its time says nothing."""
        ended = subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        dead, green = ended.pid, self.result(self.m1, since=self.m0)
        for name, pid, text, more, want, code in (
                ("it is red", dead, {**green, "verdict": "NEW-RED", "run": "new"}, None, "NOT-GREEN", 1),
                ("it was killed, or could not write", dead, {**green, "run": "old"}, None, "NOT-GATED", 1),
                ("the older one has no name", dead, green, None, "NOT-GATED", 1),
                ("it was cancelled", dead, {**green, "run": "old"}, "cancelled", "NOT-GATED", 1),
                ("it runs", os.getpid(), {**green, "run": "old"}, None, "NOT-NOW", 3),
                ("its json is cut off", dead, '{"run": "new", "verdict": "GREEN"', None, "NOT-GATED", 1),
                ("its json is no result", dead, "[]", None, "NOT-GATED", 1),
                ("a newer `--only` run is red", dead, {**green, "run": "new", "at": 5}, "only", "NOT-GREEN", 1),
                ("a red before it is open", dead, {**green, "run": "new", "at": 7, "reds_before": 1}, "only", "NOT-GREEN", 1),
                ("it is green", dead, {**green, "run": "new"}, None, "OK pushed", 0)):
            with self.subTest(name):
                shutil.rmtree(self.repo.root / ".work/ci")
                (self.repo.root / ".work/ci").mkdir()
                folder = self.mark(self.m1, "new", pid)
                if more == "cancelled":
                    (folder / "cancelled").write_text("by hand", encoding="utf-8")
                if more == "only":
                    gate_cache.note({"main": str(self.repo.root)}, {**green, "at": 6, "parts": [{"name": "unit", "error": "x"}]},
                                    [{"name": "unit"}])
                path = self.json(self.m1)
                path.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")
                os.utime(path, (path.stat().st_mtime + 9,) * 2)  # the later file; not the mark set back: this very process may be younger than 9 s
                before = path.read_bytes()
                config = {**core.DEFAULTS, "main": str(self.repo.root)}
                said, shown = gate_ship.status(config, self.m1) if code else ("", 1)
                self.assertNotIn(" GREEN", said.splitlines()[0] if code else "")
                self.assertEqual(shown, 0 if name == "it is red" else 1, said)
                line, got = self.ship(self.m1)
                self.assertEqual((got, self.there()), (code, self.m0 if code else self.m1), line)
                self.assertTrue(line.split(" ", 2)[2].startswith(want), line)
                self.assertEqual(path.read_bytes() == before, bool(code))

    def test_what_begins_or_is_noted_during_a_ship_stops_it(self):
        self.gated(self.m2, since=self.m0, below=[])
        before, real = self.json(self.m2).read_bytes(), gate_ship.not_ready
        for name, then, want in (
                ("a red of the commit below", lambda: gate_cache.note(
                    {"main": str(self.repo.root)}, {**self.result(self.m1), "at": 6, "parts": [{"name": "unit", "error": "x"}]},
                    [{"name": "unit"}]), ("NOT-GREEN", 1, self.m0)),
                ("a gate", lambda: self.mark(self.m2, "new", os.getpid()), ("NOT-NOW", 3, self.m0))):
            def late(*a):
                said = real(*a)
                then()
                return said
            with self.subTest(name), mock.patch.object(gate_ship, "not_ready", late):
                line, code = self.ship(self.m2)
                self.assertEqual((self.word(line), code, self.there()), want, line)
                self.assertEqual(self.json(self.m2).read_bytes(), before)
                self.json(self.m1).with_suffix(".red").unlink(missing_ok=True)

    def refs(self) -> list[str]:
        return core.git("for-each-ref", "--format=%(refname)", cwd=self.origin).splitlines()

    def test_one_commit_goes_to_one_branch_whatever_gits_settings_say(self):
        self.gated(self.m1, since=self.m0)
        self.repo.git("tag", "-a", "v1", "-m", "v1", self.m1)
        self.repo.git("branch", "other", self.m1)
        for key, value in (("push.followTags", "true"), ("push.default", "matching"), ("push.recurseSubmodules", "on-demand"),
                           ("remote.origin.push", "refs/*:refs/*"), ("remote.origin.tagOpt", "--tags")):
            self.repo.git("config", key, value)
        line, code = self.ship(self.m1)
        self.assertEqual((code, self.there(), self.refs()), (0, self.m1, ["refs/heads/main"]), line)

    def test_what_origin_holds_is_asked_now(self):
        """The clone's own copy of origin/main says m1 is there; origin has changed since."""
        for name, change, want, code, there in (
                ("it is there", None, "OK in origin/main already", 0, self.m1),
                ("git's settings leave main out of a fetch", "narrow", "OK pushed", 0, self.m1),
                ("its main went back", "back", "OK pushed", 0, self.m1),
                ("its main is gone", "gone", "NO MAIN", 1, None),
                ("a push goes to another place", "pushurl", "PUSH-URL", 1, self.m0),
                ("another place that stands at the same commit", "twin", "FAIL look", 1, self.m0),
                ("another place that stands at another one", "fork", "PUSH-URL", 1, self.m0),
                ("the same place by another name", "alias", "OK pushed", 0, self.m1),
                ("origin does not answer", "away", "FAIL fetch", 1, None)):
            with self.subTest(name):
                self.fresh(self.root.with_name(change or "same"))
                self.gated(self.m1, since=self.m0)
                self.repo.git("push", "-q", "origin", f"{self.m1}:refs/heads/main")
                self.assertEqual(self.repo.git("rev-parse", "refs/remotes/origin/main"), self.m1)
                if change in ("narrow", "back", "pushurl", "twin", "fork", "alias"):
                    core.git("update-ref", "refs/heads/main", self.m0, cwd=self.origin)
                if change == "narrow":
                    self.repo.git("config", "remote.origin.fetch", "+refs/heads/x*:refs/remotes/origin/x*")
                elif change == "gone":
                    core.git("update-ref", "-d", "refs/heads/main", cwd=self.origin)
                elif change == "pushurl":
                    core.git("init", "-q", "--bare", "--template=", "-b", "main", str(self.root / "away.git"), cwd=self.root)
                    self.repo.git("remote", "set-url", "--push", "origin", "../away.git")
                elif change in ("twin", "fork"):
                    shutil.copytree(self.origin, self.root / "twin.git")
                    if change == "fork":
                        core.git("update-ref", "refs/heads/main", self.m1, cwd=self.root / "twin.git")
                    self.repo.git("remote", "set-url", "--push", "origin", "../twin.git")
                elif change == "alias":
                    self.repo.git("remote", "set-url", "--push", "origin", str(self.origin))
                elif change == "away":
                    self.origin.rename(self.root / "moved.git")
                line, got = self.ship(self.m1)
                self.assertTrue(line.split(" ", 2)[2].startswith(want), line)
                self.assertEqual(got, code, line)
                if there:
                    self.assertEqual(self.there(), there)
                if change == "pushurl":
                    self.assertEqual(core.git("for-each-ref", cwd=self.root / "away.git"), "")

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

    def deploys(self) -> tuple[Path, Path, str]:
        """The deploys that ran (a byte each), the file that makes one work, and the command."""
        ran, works, script = self.root / "ran", self.root / "works", self.root / "deploy.py"
        ran.touch()
        script.write_text(f"import pathlib, sys\nopen({str(ran)!r}, 'a').write('x')\n"
                          f"sys.exit(not pathlib.Path({str(works)!r}).exists())\n", encoding="utf-8")
        return ran, works, f'"{sys.executable}" "{script}"'

    def test_a_deploy_needs_the_checkout_and_is_owed_until_it_worked(self):
        """Published and deployed are two facts: whatever happened to the gate's result since, the deploy that is
        missing runs, or the line says that it is missing."""
        ended = subprocess.Popen([sys.executable, "-c", ""])
        ended.wait()
        for name, words, code, runs in (
                ("nothing", "OK in origin/main already: deploy=yes", 0, 2),
                ("gated again, green", "OK in origin/main already: deploy=yes", 0, 2),
                ("gated again, killed", "OK in origin/main already: deploy=yes", 0, 2),
                ("gated again, red", "NOT-GREEN: in origin/main already, its deploy still owed", 1, 1),
                ("its gate runs", "NOT-NOW: in origin/main already, its deploy still owed", 3, 1),
                ("an --only run is red", "NOT-GREEN: in origin/main already, its deploy still owed", 1, 1),
                ("the checkout moved on", "NOT-NOW: in origin/main already, its deploy still owed", 3, 1),
                ("a dry run", "OK in origin/main already: deploy=yes", 0, 1)):
            with self.subTest(name):
                self.fresh(self.root.with_name(name.replace(" ", "-")))
                ran, works, deploy = self.deploys()
                self.gated(self.m1, since=self.m0)
                line, got = self.ship(self.m1, deploy=deploy)
                self.assertEqual((self.word(line), got, self.there(), ran.read_text()), ("NOT-NOW", 3, self.m0, ""), line)
                self.repo.git("checkout", "-q", "--detach", self.m1)
                line, got = self.ship(self.m1, deploy=deploy)
                self.assertEqual((self.word(line), got, self.there()), ("FAIL deploy", 1, self.m1), line)
                failed = line
                works.touch()
                if "gated again" in name:
                    self.gated(self.m1, since=self.m0, **({"verdict": "NEW-RED"} if "red" in name else {}))
                if name in ("gated again, killed", "its gate runs"):
                    self.mark(self.m1, "new", ended.pid if "killed" in name else os.getpid())
                if name == "an --only run is red":
                    gate_cache.note({"main": str(self.repo.root)}, self.result(self.m1, at=6, parts=[
                        {"name": "unit", "error": "x"}]), [{"name": "unit"}])
                if name == "the checkout moved on":
                    self.repo.git("checkout", "-q", "main")
                line, got = self.ship(self.m1, dry=name == "a dry run", deploy=deploy)
                self.assertEqual((got, len(ran.read_text())), (code, runs), line)
                self.assertTrue(line.split(" ", 2)[2].startswith(words), line)
                line, got = self.ship(self.m1, deploy=deploy)
                self.assertEqual(len(ran.read_text()), 2 if name == "a dry run" else runs, line)
                self.assertIn("in origin/main", failed)

    def test_the_publish_command_gets_the_job_and_what_it_brings(self):
        """Each as one argument, unchanged; a command that cannot take them so is refused before anything is pushed."""
        says, got, script = 'Säve "all" & more > x; $HOME %PATH% \'now\'', self.root / "argv", self.root / "publish it.py"
        script.write_text(f"import json, sys\njson.dump(sys.argv[1:], open({str(got)!r}, 'w'))\n", encoding="utf-8")
        run, entry = f'"{sys.executable}" "{script}"', "### 2026-12-23 10:00 · {} · 1234abcd\n- **What:** {}\n- **Try:** x\n\n"
        head = self.repo.commit("m3", {"a.py": "3", "docs/MERGES.md": "# Merges\n\n" + entry.format("job-a", says) + entry.format("old", "old")})
        self.gated(self.m1, since=self.m0), self.gated(head, mode="all")
        (self.root / "p.cmd").write_text("")
        for command, said in ((run + " {id} && echo", "needs one for `&`"), ("no-such-program {says}", "there is no such program"),
                              (run + ' {id} "', "cannot be read"), *([(f'"{self.root / "p.cmd"}" {{id}}', "run by a shell")] if os.name == "nt" else [])):
            with self.subTest(command):
                line, code = self.ship(head, deploy=command)
                self.assertEqual((said in line, "nothing pushed" in line, code, self.there()), (True, True, 1, self.m0), line)
        self.repo.git("checkout", "-q", "--detach", self.m1)
        for sha, want in (self.m1, ["--id=" + self.m1[:8], self.repo.git("log", "-1", "--format=%s", self.m1).strip(), "a b"]), (head, ["--id=job-a", says, "a b"]):
            with self.subTest(want):
                self.repo.git("checkout", "-q", "--detach", sha)
                line, code = self.ship(sha, deploy=run + ' --id={id} {says} "a b"')
                self.assertEqual((code, json.loads(got.read_text(encoding="utf-8")), self.there()), (0, want, sha), line)

    def test_the_app_that_follows_main(self):
        """With `up` in `.kit/app.json`: a merge and a publish right after it give one restart, with the last state."""
        app, ran = self.repo.root / ".kit/app.json", self.root / "ran"
        follow = Path(gate_ship.__file__).parents[1] / "app/follow.py"
        up = self.root / "up.py"
        up.write_text(f"import pathlib, sys, time\nran = pathlib.Path({str(ran)!r})\nran.open('a').write(pathlib.Path('a.py').read_text())\n"
                      f"time.sleep(1)\nsys.exit('no room' if pathlib.Path({str(self.root / 'bad')!r}).exists() else 0)\n", encoding="utf-8")
        head = self.repo.commit("m3", {"a.py": "3", ".kit/app.json": json.dumps({"up": f'"{sys.executable}" -I "{up}"', "follows": True}), ".gitignore": ".work/\n"})
        self.gated(self.m1), self.gated(head, mode="all")
        starts = lambda: ran.read_text() if ran.exists() else ""
        line, got = self.ship(head, dry=True, deploy="never")
        self.assertEqual((got, starts(), self.there()), (0, "", self.m0), line)
        subprocess.run([sys.executable, "-I", str(follow), "kick", "--top", str(self.repo.root), "--settings", str(app), "--out", str(self.repo.root / ".work/app")], check=True)
        line, got = self.ship(self.m1, deploy="never", health="http://127.0.0.1:9/")  # the checkout is past it, and holds it
        self.assertEqual((got, starts(), self.there()), (0, "3", self.m1), line)
        self.assertIn("deploy=yes", line)
        self.assertEqual((self.ship(head)[1], starts(), self.there()), (0, "3", head))  # it runs that already
        for name, act, said in (("it fails", (self.root / "bad").touch, "FAIL deploy: `up` ended with 1: no room; it is in origin/main, its deploy still owed"),
                                ("paid", (self.root / "bad").unlink, "deploy=yes")):
            with self.subTest(name):
                act()
                if name == "it fails":
                    head = self.repo.commit("m4", {"a.py": "4"})
                    self.gated(head)
                line, got = self.ship(head)
                self.assertIn(said, line)
        self.assertEqual(starts(), "344")
        self.assertIn("(the app does not tell its version, so this is what was started, not what was seen)", line)
        with http.server.ThreadingHTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler) as old:  # it answers all the time
            threading.Thread(target=old.serve_forever).start()
            spec = json.loads(app.read_text()) | {"url": f"http://127.0.0.1:{old.server_port}"}
            head = self.repo.commit("m5", {"a.py": "5", ".kit/app.json": json.dumps(spec)})
            self.gated(head, mode="all")
            for name in ("the push", "again"):  # not known: neither done nor failed, and still owed
                with self.subTest(name):
                    line, got = self.ship(head)
                    self.assertEqual((self.word(line), got, self.there()), ("NOT-SURE", 1, head), line)
                    self.assertIn("its deploy still owed: not sure which version runs", line)
            old.shutdown()
        app.write_text("{", encoding="utf-8")
        there, head = self.there(), self.repo.commit("m6", {"a.py": "6"})
        self.gated(head)
        line, got = self.ship(head)
        self.assertEqual((self.word(line), got, self.there()), ("CONFIG", 1, there), line)
        self.assertIn("app.json is not valid JSON", line)

    def test_a_publish_of_an_app_that_does_not_follow(self):
        """It never starts a later state, whose gate may not have run. And one that does runs the Try steps, as after a merge."""
        spec = {"up": f'"{sys.executable}" -c pass', "walk": "x {spec}"}
        head = self.repo.commit("m3", {"a.py": "3", ".kit/app.json": json.dumps(spec), ".gitignore": ".work/\n"})
        self.gated(self.m1)
        line, got = self.ship(self.m1)
        self.assertEqual((self.word(line), self.there()), ("NOT-NOW", self.m0), line)
        kit = self.root / "kit"
        (kit / "walk").mkdir(parents=True), (kit / "walk/cli.py").touch()
        (kit / "kit.py").write_text("import sys\nfrom pathlib import Path\nPath(sys.argv[0]).with_name('walked').write_text(' '.join(sys.argv[1:]))\n")
        shutil.copytree(Path(gate_ship.__file__).parents[1] / "app", kit / "app")
        with mock.patch.object(gate_ship, "__file__", str(kit / "gate/gate_ship.py")):
            app, later = gate_ship.follows(self.repo.root, self.repo.root)
        self.assertEqual((app(head)[0], later), (0, False))
        for _ in range(100):
            if (kit / "walked").exists() and (kit / "walked").read_text():
                break
            time.sleep(0.1)
        self.assertEqual((kit / "walked").read_text(), "walk main")

    def test_a_deploy_that_leaves_a_server_running(self):
        """The ship waits for the command, not for what that started, which holds its output and lives on."""
        server, start, went, gave_up, bad = (self.root / x for x in ("server.py", "start.py", "went", "gave-up", "bad"))
        server.write_text(f"import os, time\nfor _ in range(600):\n    if os.path.exists({str(self.root / 'go')!r}):\n        open({str(went)!r}, 'w').close()\n        break\n"
                          f"    time.sleep(0.1)\nelse:\n    open({str(gave_up)!r}, 'w').close()\n", encoding="utf-8")
        start.write_text(f"import os, subprocess, sys\nif os.path.exists({str(bad)!r}):\n    print('step 1: building')\n    print('no room', file=sys.stderr if open({str(bad)!r}).read() else sys.stdout)\n    sys.exit(1)\n"
                         f"subprocess.Popen([sys.executable, {str(server)!r}], stdout=sys.stdout, stderr=sys.stderr)\n", encoding="utf-8")
        self.repo.git("checkout", "-q", "--detach", self.m1)
        self.gated(self.m1, since=self.m0)
        for said_as in "an error", "":  # what it prints else lands behind its error, as it holds that back; and one that prints all alike
            bad.write_text(said_as)
            with self.subTest(said_as):
                line = self.ship(self.m1, deploy=f'"{sys.executable}" "{start}"')[0]
                self.assertRegex(line, r"FAIL deploy: no room; it is in origin/main.*; all it said: .*deploy\.log, .*deploy\.err\.log$")
                self.assertIn("step 1", Path(line.split("all it said: ")[1].split(", ")[0]).read_text())
        away, key = self.root / "key.py", "postgres://shop:%s@db/shop" % "Zebr1aGnu4"
        away.write_text(f"raise SystemExit('no room at {key}')", encoding="utf-8")
        line = self.ship(self.m1, deploy=f'"{sys.executable}" "{away}"')[0]
        self.assertRegex(line, "FAIL deploy: no room at postgres://shop:<masked>@db/shop")
        bad.unlink()
        line, code = self.ship(self.m1, deploy=f'"{sys.executable}" "{start}"')
        self.assertEqual((code, gave_up.exists()), (0, False), line)
        (self.root / "go").touch()
        for _ in range(300):
            if went.exists():
                break
            time.sleep(0.1)
        self.assertTrue(went.exists(), "the ship ended what the deploy had started")

    def test_an_owed_deploy_goes_with_the_next_commit(self):
        """m2 changes documents only; without the deploy of m1 the site would stay without it."""
        ran, works, deploy = self.deploys()
        self.repo.git("checkout", "-q", "--detach", self.m1)
        self.gated(self.m1, since=self.m0)
        self.gated(self.m2, since=self.m1)
        self.assertEqual(self.ship(self.m1, deploy=deploy)[1], 1)
        works.touch()
        self.assertEqual(self.ship(self.m2, deploy=deploy)[1], 3)  # the deploy needs the checkout at m2
        self.repo.git("checkout", "-q", "main")
        for name, sha, words in (("the next one", self.m2, "OK pushed="), ("again", self.m2, "OK in origin/main already: nothing"),
                                 ("the first", self.m1, "OK in origin/main already: nothing")):
            with self.subTest(name):
                line, code = self.ship(sha, deploy=deploy)
                self.assertEqual((code, self.there(), len(ran.read_text())), (0, self.m2, 2), line)
                self.assertTrue(line.split(" ", 2)[2].startswith(words), line)
        docs = self.repo.commit("documents, nothing owed", {"docs/b.md": "3"})
        self.repo.git("checkout", "-q", "--detach", self.m1)  # no deploy, so the checkout may stand elsewhere
        self.gated(docs, since=self.m2)
        line, code = self.ship(docs, deploy=deploy)
        self.assertEqual((code, self.there(), len(ran.read_text())), (0, docs, 2), line)

    def test_the_other_machines_checkout_is_tried_again(self):
        self.gated(self.m1, since=self.m0)
        said = ["fail(away)", "ok", "ok"]
        with mock.patch.object(gate_ship, "remote_ff", lambda *a: said.pop(0)):
            for left in (2, 1, 1):
                line = gate_ship.ship(self.m1, types.SimpleNamespace(dry_run=False, config=str(self.root / "none")),
                                      {"main": str(self.repo.root), "docs_only": ["docs/*"], "remote": {"git": "x"}})
                self.assertEqual((gate_ship.exit_of_ship(line), len(said)), (0, left), line)


if __name__ == "__main__":
    unittest.main()
