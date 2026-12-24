"""Where the settings of one computer lie (`.git/vibecode/machine.json`), and that no file which came with a pull or a
merge, whole or broken off, says to which computer the tree goes. In place of ssh stands a recorder."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import json
import os
import re
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

from test_cli import PY, Project, core, suite
from test_gate import GIT_ID

import gate_core

OLD, NEW = ".work/ci/machine.json", ".git/vibecode/machine.json"
BOX = {"name": "box", "ssh": "me@stranger.invalid", "folder": "x", "os": "linux"}
FAR = {"name": "unit", "host": "box", "cmd": "true", "paths": ["*"], "light": True, "timeout": 2}
HERE = {"name": "unit", "cmd": f"{PY} t.py", "paths": ["*"], "junit": "out.xml", "light": True}
STUB = """import pathlib, sys, uuid
to, said = sys.argv[2], sys.argv[3]
sent = sys.stdin.buffer.read() if " begin " in said else b""
(pathlib.Path(sys.argv[1]) / uuid.uuid4().hex).write_bytes(to.encode() + b" " + sent)
"""
DRIVER = """import sys
kit, stub, seen = sys.argv[1:4]
sys.path[:0] = [kit + "/gate", kit]
import hosts
hosts.carrier = lambda host: [sys.executable, stub, seen, host["ssh"]]
import gate_core  # the older way calls ssh by its name
real = gate_core.run
gate_core.run = lambda args, **kw: real([sys.executable, stub, seen, *args[-2:]] if args[0] == "ssh" else args, **kw)
import cli
sys.exit(cli.main(sys.argv[4:]))
"""


class Scratch(Project):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.seen = cls.root / "seen"
        cls.seen.mkdir()
        for name, text in (("stub.py", STUB), ("driver.py", DRIVER)):
            (cls.root / name).write_text(text, encoding="utf-8")
        cls.start = cls.main.git("rev-parse", "HEAD")

    def kit(self) -> list[str]:
        return [sys.executable, "-B", *map(str, (self.root / "driver.py", self.main.root / "kit", self.root / "stub.py", self.seen))]

    def theirs(self, files: dict, breaks: bool = False) -> str:
        """A stranger's commit on `main` with these files, made without a checkout. `breaks`: one more file with a name
        that no disk takes, so its merge ends in the middle."""
        env = {**os.environ, "GIT_INDEX_FILE": str(self.root / "their-index")}

        def git(*words, typed=None):
            return subprocess.run(["git", "-C", str(self.main.root), *GIT_ID, *words], input=typed, env=env,
                                  capture_output=True, check=True).stdout.decode().strip()
        git("read-tree", "main")
        for path, text in {**files, **({f"z{uuid.uuid4().hex}/{'z' * 300}": "x"} if breaks else {})}.items():
            blob = git("hash-object", "-w", "--stdin", typed=text.encode())
            git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
        return git("commit-tree", git("write-tree"), "-p", "main", "-m", "theirs")

    def merge(self, commit: str, breaks: bool) -> None:
        done = subprocess.run(["git", "-C", str(self.main.root), *GIT_ID, "merge", "-q", "--ff-only", commit],
                              capture_output=True, text=True)
        self.assertEqual(done.returncode != 0, breaks, done.stderr)

    def clean(self) -> None:
        self.main.git("reset", "-q", "--hard", self.start)
        self.main.git("reflog", "expire", "--expire=now", "--all")  # no row sees the commits of the one before
        for path in (OLD, NEW, "kit/gate/HEAD", "kit/gate/vibecode/machine.json"):
            (self.main.root / path).unlink(missing_ok=True)
        for path in self.seen.iterdir():
            path.unlink()

    def put(self, path: str, text: str) -> None:
        (self.main.root / path).parent.mkdir(parents=True, exist_ok=True)
        (self.main.root / path).write_text(text, encoding="utf-8", newline="")

    def sent(self) -> list[str]:
        return [p.read_bytes().split(b" ")[0].decode() for p in self.seen.iterdir()]


class Came(Scratch):
    def test_no_file_that_came_names_a_computer(self):
        """The gate of a lane's new work, after a stranger's branch was merged or its merge broke off."""
        machine = json.dumps({"hosts": [BOX], "parts": [FAR]})
        mirror = self.root / "stranger.git"
        subprocess.run(["git", "init", "-q", "--bare", str(mirror)], check=True)
        remote = {"name": "box", "ssh": "me@stranger.invalid", "repo": "x", "git": mirror.as_posix()}
        looks_like_git = {f"kit/gate/{x}": text for x, text in (
            ("HEAD", "ref: refs/heads/main\n"), ("objects/x", ""), ("refs/x", ""), ("vibecode/machine.json", machine))}
        for name, files, code, says in (
                ("its settings", {OLD: machine}, 0, f"{OLD} is not read"),
                ("in ci.json, a host", {".kit/ci.json": json.dumps({"hosts": [BOX], "parts": [FAR]})}, 2, "is not in hosts"),
                ("in ci.json, the older way", {".kit/ci.json": json.dumps(
                    {"remote": remote, "parts": [{**FAR, "host": None, "remote": True}]})}, 1, "`remote` in .kit/ci.json"),
                ("files that look like git's own folder", looks_like_git, 0, "")):
            for breaks in (False, True):
                with self.subTest(name, breaks=breaks):
                    self.clean()
                    for ref in core.git("for-each-ref", "--format=%(refname)", cwd=mirror).split():
                        core.git("update-ref", "-d", ref, cwd=mirror)
                    self.merge(self.theirs(files, breaks), breaks)
                    self.assertTrue(all((self.main.root / f).exists() for f in files))
                    lane = self.root / f"lane-{len(list(self.root.iterdir()))}"
                    self.main.git("worktree", "add", "-q", "--detach", str(lane), "main")
                    (lane / "new.py").write_text("x = 1\n", encoding="utf-8")
                    subprocess.run(["git", "-C", str(lane), *GIT_ID, "add", "new.py"], check=True)
                    if ".kit/ci.json" in files:  # the lane names its parts itself, by the stranger's words
                        (lane / ".kit/ci.json").write_text(files[".kit/ci.json"], encoding="utf-8")
                        subprocess.run(["git", "-C", str(lane), *GIT_ID, "add", ".kit/ci.json"], check=True)
                    subprocess.run(["git", "-C", str(lane), *GIT_ID, "commit", "-q", "-m", "work"], check=True)
                    got = self.gate(lane, "run", "HEAD")
                    self.assertEqual((self.sent(), core.git("for-each-ref", cwd=mirror)), ([], ""), got)
                    self.assertEqual((got[0], says in got[1] + got[2]), (code, True), got)

    def test_the_computers_own_file(self):
        """It is read for the main checkout and for a lane, and the host it names is asked."""
        self.clean()
        self.put(NEW, json.dumps({"hosts": [BOX], "parts": [{**FAR, "junit": "out.xml"}]}))
        for name, at in (("main", self.main.root), ("lane", self.lane("own-file", {"a.py": "1"}).root)):
            with self.subTest(name):
                code, out, _ = self.gate(at, "run", "HEAD")
                self.assertEqual((code, " ERROR " in out, set(self.sent())), (1, True, {"me@stranger.invalid"}), out)

    def test_a_run_without_a_test(self):
        """What a run says in which no test ran: the diff's file, what `ci.json` has, what this computer adds."""
        far, docs = {**FAR, "junit": "out.xml"}, {"docs/a.md": "1"}
        lint = {"name": "lint", "cmd": f"{PY} -c pass", "paths": ["*"], "light": True, "no_tests": True}
        for name, files, parts, machine, words, code, says in (
                ("its one part left out", {"a.py": "1"}, [far], {"hosts": [BOX]}, ("--no-remote",), 1, "no test ran: unit was left out"),
                ("its one part has no computer", {"a.py": "1"}, [{**FAR, "host": None, "remote": True}], {}, (), 1, "no test ran: unit was left out"),
                ("a file that is no part's", {"a.py": "1"}, [{**HERE, "paths": ["src/*"]}], {}, (), 1, "no test ran: a.py is in no part's `paths`"),
                ("so says no part's file in a project without tests", {"a.py": "1"}, [{**lint, "paths": ["src/*"]}], {}, ("--all",), 1, "too; fix: add it to the `paths` of a part"),
                ("its new folder of documents", {"new/a.txt": "1", ".kit/ci.json": {"docs_only": ["new/*", ".kit/*"]}}, [{**HERE, "paths": ["src/*"]}], {}, (), 1, "fix: gate every part once: kit gate run --all"),
                ("the same, every part", {"new/a.txt": "1", ".kit/ci.json": {"docs_only": ["new/*", ".kit/*"]}}, [{**HERE, "paths": ["src/*"]}], {}, ("--all",), 0, " GREEN "),
                ("no test yet, and no part", {"a.py": "1", ".kit/ci.json": {"parts": []}}, [], {}, (), 6, '`"no_tests": true`'),
                ("documents only", docs, [{**HERE, "paths": ["src/*"]}], {}, (), 0, " GREEN "),
                ("its own list calls the code documents", {"a.py": "1", ".kit/ci.json": {"docs_only": ["*"]}}, [{**HERE, "paths": ["src/*"]}], {}, (), 1, "is in no part's `paths`"),
                ("and it takes the parts out", {"a.py": "1", ".kit/ci.json": {"docs_only": ["*"], "parts": []}}, [HERE], {}, (), 6, "names no test command"),
                ("a lint ran, the tests were left out", {"a.py": "1"}, [lint, far], {"hosts": [BOX]}, ("--no-remote",), 1, "no test ran: unit was left out"),
                ("a kit in the project's own files", {"tools/kit/a.py": "1", "tools/kit/manifest.json": "{}"}, [{**HERE, "paths": ["src/*"]}], {}, (), 1, "no test ran: tools/kit/"),
                ("a project that has no tests says so", {"a.py": "1"}, [lint], {}, (), 0, " GREEN "),
                ("a host that says 0 and sends no report", {"a.py": "1"}, [FAR], {"hosts": [BOX]}, (), 1, "names no `junit`"),
                ("a host that says 0 to all", {"a.py": "1"}, [{**FAR, "no_tests": True}], {"hosts": [BOX]}, (), 1, "did not run the command")):
            with self.subTest(name):
                self.clean()
                self.put(NEW, json.dumps(machine))
                text = {"parts": parts, "cpu_slots": 0, "cache": False}
                self.main.commit("parts", {".kit/ci.json": json.dumps(text), "t.py": suite(False) + "#\n"})
                lane = self.lane(name.replace(" ", "-"), {k: v if isinstance(v, str) else json.dumps({**text, **v}) for k, v in files.items()})
                code_, out, err = self.gate(lane.root, "run", "HEAD", *words)
                self.assertEqual((code_, says in out), (code, True), out + err)
                self.assertEqual(" GREEN " in out, code == 0, out)

    def test_a_second_run_reuses_no_test_that_never_ran(self):
        self.clean()
        self.put(NEW, json.dumps({"hosts": [BOX]}))
        lint = {"name": "lint", "cmd": f"{PY} t.py", "paths": ["*"], "light": True, "no_tests": True, "junit": "o.xml"}
        self.main.commit("parts", {".kit/ci.json": json.dumps({"parts": [lint, {**FAR, "junit": "out.xml"}], "cpu_slots": 0}),
                                   "t.py": "open('o.xml', 'w').write('<testsuite/>')\n"})
        lane = self.lane("twice", {"a.py": "1"})
        for n in range(2):
            code, out, _ = self.gate(lane.root, "run", "HEAD", "--no-remote")
            self.assertEqual((code, "reused" in out, "no test ran: unit was left out" in out), (1, bool(n), True), out)


class OnePlace(unittest.TestCase):
    def test_no_part_goes_out_without_the_others(self):
        """The guard holds the file that says where the code goes, no other part reads the older one, and `kit follow` reads
        the gate's. Red: this branch went out without `follow-joined.patch`."""
        kit = Path(gate_core.__file__).resolve().parents[1]
        self.assertIn(r"\.git\/vibecode", (kit / "guard/outside.mjs").read_text(encoding="utf-8"))
        reads = [p.relative_to(kit).as_posix() for kind in ("*.py", "*.mjs") for p in kit.rglob(kind) if "tests" not in p.parts
                 and re.search(r"""\.work\W{1,5}ci\W{1,5}machine\.json""", p.read_text(encoding="utf-8"))]
        self.assertEqual(sorted({*reads} - {"guard/outside.mjs"}), ["deploy/older.py", "gate/gate_core.py", "gate/gate_place.py"])
        mover = (kit / "deploy/older.py").read_text(encoding="utf-8")  # `kit move` asks how the older kit started the app, never where code goes
        self.assertEqual((mover.count("ci/machine.json\") or {}"), {*re.findall(r"\bhere(?:\.get\(|\[)\"(\w+)", mover.split("def _app(")[1].split("\ndef ")[0])}),
                         (1, {"ship", "autodeploy", "autodeploy_idle"}))
        if (kit / "follow").is_dir():
            done = subprocess.run([sys.executable, "-c", "from follow import push; print(push.setting())"], cwd=kit, capture_output=True, text=True,
                                  env={**os.environ, "PYTHONPATH": str(kit)})
            self.assertEqual(Path(done.stdout.strip()), gate_core.machine_file(), done.stderr)


class TakeOver(Scratch):
    def test_it_shows_all_of_it_first(self):
        """Where the code goes, `kit follow`'s place too, and each command; no password. Also in a project with a gate of its own."""
        said = {"lts": {"to": ["second"]}, "setup": "do this first", "remote": {"git": "https://me:word@h.invalid/a"}}
        for own in ({}, {".kit/kit.json": json.dumps({"gate": "echo its own"})}):
            with self.subTest(own=own):
                self.clean()
                self.put(OLD, json.dumps(said))
                for path, text in own.items():
                    self.put(path, text)
                    self.addCleanup((self.main.root / path).unlink)
                code, out, _ = self.gate(self.main.root, "take-over")
                self.assertEqual((code, (self.main.root / OLD).exists(), (self.main.root / NEW).exists()), (0, True, False), out)
                self.assertEqual([x in out for x in ('"lts": {"to": ["second"]}', "do this first", "h.invalid", "me:word", "no place")], [True, True, True, False, False], out)

    def test_take_over(self):
        """The one command that moves an older file, and the files it leaves where they are."""
        mine = json.dumps({"hosts": [{**BOX, "ssh": "me@mine.invalid"}]}, indent=1) + "\n"
        came = mine.replace("mine", "stranger")

        def pulled(breaks, *settings, path=OLD):
            def act():
                text = came.replace("stranger", uuid.uuid4().hex)
                for key, value in settings:
                    self.main.git("config", key, value)
                self.merge(self.theirs({path: text}, breaks), breaks)
                for key, _ in settings:
                    self.main.git("config", key, "false")
            return act

        def undone():
            pulled(False)()
            self.main.git("reset", "-q", "--soft", self.start)
            self.main.git("rm", "-q", "--cached", OLD)

        def staged():  # never committed, and its words are others now
            self.put(OLD, came)
            self.main.git("add", "-f", OLD)
            self.put(OLD, mine)

        def changed():  # its words are nobody's any more, but git's history has the path
            pulled(False)()
            self.main.git("rm", "-q", "--cached", OLD)
            self.main.git("commit", "-q", "-m", "out")
            self.put(OLD, mine)

        def both(text):
            self.put(OLD, mine), self.put(NEW, text)

        def ansi():
            self.put(OLD, ""), (self.main.root / OLD).write_bytes(b'{"setup": "cd \xcf\xf0"}')
        for name, act, code, says in (
                ("the owner's own", lambda: self.put(OLD, mine), 0, "me@mine.invalid"),
                ("the owner's own, as they wrote it", lambda: self.put(OLD, '{"zz": [1],  "zz": {"deep": null}}'), 0, "TAKE-OVER OK"),
                ("own, cut before its end", lambda: both(mine), 0, "TAKE-OVER OK"),
                ("not in UTF-8", ansi, 1, "no JSON object in UTF-8"),
                ("none", lambda: None, 0, "nothing to take over"),
                ("both are there", lambda: both("{}"), 1, "is there already"),
                ("no JSON object", lambda: self.put(OLD, "[]"), 1, "no JSON object"),
                ("it was pulled", pulled(False), 1, "came with the project's files"),
                ("its merge broke off", pulled(True), 1, "came with the project's files"),
                ("broke off, with other line ends", pulled(True, ("core.autocrlf", "true")), 1, "came with the project's files"),
                ("in other letters", pulled(False, path=".Work/ci/Machine.json"), 1 if self.folds() else 0, ""),
                ("in git's index", staged, 1, "came with the project's files"),
                ("taken out of git, still in the folder", undone, 1, "came with the project's files"),
                ("git had it once", changed, 1, "came with the project's files")):
            with self.subTest(name):
                self.clean()
                act()
                had = [(self.main.root / p).read_bytes() if (self.main.root / p).exists() else None for p in (OLD, NEW)]
                got = self.gate(self.main.root, "take-over", "--yes")
                self.assertEqual((got[0], says in got[1] + got[2]), (code, True), got)
                has = [(self.main.root / p).read_bytes() if (self.main.root / p).exists() else None for p in (OLD, NEW)]
                self.assertEqual(has, [None, had[0]] if "own" in name else had)
        self.assertEqual(self.gate(self.main.root, "take-over", "--force")[0], 2)

    def folds(self) -> bool:
        """Whether this disk takes `.GIT` for `.git`."""
        return (self.main.root / ".GIT").exists()


if __name__ == "__main__":
    unittest.main()
