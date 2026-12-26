"""The split, the one result, and what `send.py` lets out. Nothing here reaches the network: its one door is a stand-in."""
import contextlib
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import parts  # noqa: E402
import send  # noqa: E402

MINE, FINE = "someone@" + "mail-of-mine.com", "7+x@users.noreply.github.com"
KEY = "ghp_" + "aB3dE6gH9jK2mN5pQ8sT1vW4yZ7bC0dF3hJ6"
VALUE, LONG = "zebra-" + "quokka-gnu-1", "aB3dE6gH9jK2mN5pQ8sT1vW4yZ7bC0dF3hJ6"
TREE = "t" * 40


def wrote(folder, names, system="windows", tree=TREE, **more):
    """What green parts leave behind."""
    for n, units in enumerate(parts.split(names, system), 1):
        rows = [{"file": f, "piece": i, "pieces": k, "tests": 3, "red": 0, "skipped": 0, "seconds": 1, "skips": [], "said": "", **more} for f, i, k in units]
        (Path(folder) / f"{system}-{n}.json").write_text(json.dumps({"tree": tree, "rows": rows}))


def change(file, do):
    part = json.loads(file.read_text())
    do(part)
    file.write_text(json.dumps(part))


class Parts(unittest.TestCase):
    def setUp(self):
        self.names = parts.files()

    def test_each_file_once(self):
        """Against the disk, as `core/selftest.py` finds them, not against git's list alone."""
        core = parts.ROOT / "core"
        there = sorted(p.relative_to(parts.ROOT).as_posix() for p in [*core.glob("tests/test_*.py"), *core.glob("*/tests/test_*.py")])
        self.assertEqual(sorted(self.names), there)
        for system, (_, n) in parts.SYSTEMS.items():
            got = parts.split(self.names, system)
            pieces = {}
            for file, i, k in (u for units in got for u in units):
                pieces.setdefault(file, []).append((i, k))
            self.assertEqual((len(got), sorted(pieces)), (n, there))
            for file, some in pieces.items():
                self.assertEqual(sorted(some), [(i + 1, len(some)) for i in range(len(some))], file)
            known = json.loads((HERE / "seconds.json").read_text("utf-8"))[system]
            took = [sum(known.get(f, parts.NEW) / k for f, _, k in units) for units in got]
            self.assertLess(max(took), 1.15 * sum(took) / n, "parts of like length")

    def test_the_one_result(self):
        def first(folder):
            return next(p for p in sorted(folder.glob("*.json")))
        def rows(do):
            return lambda folder: change(first(folder), lambda part: do(part["rows"]))
        for what, do, says in (
                ("green", lambda folder: None, None),
                ("a part missing", lambda folder: first(folder).unlink(), "is missing"),
                ("all missing", lambda folder: [p.unlink() for p in folder.glob("*.json")], "is missing"),
                ("a file left out", rows(lambda r: r.pop()), "ran 0 times"),
                ("a file twice", rows(lambda r: r.append(r[0])), "ran 2 times"),
                ("a red one", rows(lambda r: r[0].update(red=1, said="FAIL: test_x")), "is red"),
                ("no test ran", rows(lambda r: [x.update(tests=0) for x in r]), "ran no test"),
                ("all skipped", rows(lambda r: [x.update(skipped=3) for x in r]), "ran no test"),
                ("another tree", lambda folder: change(first(folder), lambda part: part.update(tree="u" * 40)), "ran another tree")):
            with self.subTest(what), tempfile.TemporaryDirectory() as box, contextlib.redirect_stdout(io.StringIO()) as said:
                wrote(box, self.names)
                do(Path(box))
                code = parts.end(box, TREE, self.names, ["windows"])
                self.assertEqual(code, 1 if says else 0, said.getvalue()[-500:])
                self.assertIn(says or "windows: green", said.getvalue())
        with tempfile.TemporaryDirectory() as box, contextlib.redirect_stdout(io.StringIO()):
            wrote(box, self.names)
            self.assertEqual(parts.end(box, TREE, self.names, ["windows", "macos"]), 1, "macOS asked for, and none ran")
            self.assertEqual(parts.end(box, TREE, [], ["windows"]), 1)

    def test_pieces_make_the_whole(self):
        """The child runs each test of a file in one piece only, and all of them together: those that `selftest` itself runs."""
        file, ran = parts.ROOT / "core/design/tests/test_design.py", []
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            env = {**parts.core().scratch_env(Path(home))}
            for by, piece in (parts.ROOT / "core/selftest.py", ""), (parts.__file__, "1/2"), (parts.__file__, "2/2"), (parts.__file__, "1/1"):  # a change of `selftest` shows here
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(by), str(file)], env={**env, parts.PIECE: piece}, cwd=parts.ROOT / "core",
                                      capture_output=True, encoding="utf-8")
                self.assertEqual(done.returncode, 0, done.stderr)
                ran.append({x.split()[-1] for x in done.stdout.splitlines() if x.startswith("KIT-RUNS")})
        self.assertEqual((ran[1] | ran[2], ran[1] & ran[2], ran[3]), (ran[0], set(), ran[0]))
        self.assertTrue(ran[1] and ran[2])

    def test_a_part_runs(self):
        """The whole of `run`, by the `selftest` that stands beside it: a change of its calls must be red here, not after a send."""
        unit = ("core/design/tests/test_design.py", 2, 2)
        with tempfile.TemporaryDirectory() as box, mock.patch.object(parts, "split", lambda names, system: [[unit]]), mock.patch.object(parts.core(), "__file__", None), \
                contextlib.redirect_stdout(io.StringIO()) as said:
            self.assertEqual(parts.run("windows", 1, box), 0, said.getvalue())
            self.assertEqual(parts.end(box, parts.git("rev-parse", "HEAD^{tree}"), [unit[0]], ["windows"]), 0, said.getvalue())

    def test_a_skip_is_told_by_name(self):
        """Also of a row, while the test holds `sys.stdout`: else a green run hides what did not run."""
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as home:
            file = Path(home) / "test_x.py"
            file.write_text("import contextlib, io, unittest\nclass T(unittest.TestCase):\n    def test_a(self):\n        with contextlib.redirect_stdout(io.StringIO()):\n"
                            "            with self.subTest(1):\n                self.skipTest('not here')\n    @unittest.skip('nor this')\n    def test_b(self): pass\n")
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", parts.__file__, str(file)], env={**parts.core().scratch_env(Path(home)), parts.PIECE: "1/1"},
                                  capture_output=True, encoding="utf-8")
        self.assertEqual([x for x in done.stdout.splitlines() if x.startswith("SKIPPED")], ["SKIPPED test_x.T.test_a [1]: not here", "SKIPPED test_x.T.test_b: nor this"])
        with tempfile.TemporaryDirectory() as box, contextlib.redirect_stdout(io.StringIO()) as said:
            wrote(box, self.names, skipped=1, skips=["test_x.T.test_b: nor this"])
            self.assertEqual(parts.end(box, TREE, self.names, ["windows"]), 0)
        self.assertRegex(said.getvalue().splitlines()[-1], r"^windows: green, \d+ files, \d+ skipped$")


class Send(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(box.cleanup)
        self.box = Path(box.name).resolve()
        self.root, self.server = self.box / "kit", self.box / "server.git"
        self.root.mkdir()
        parts.git("init", "-q", "--bare", str(self.server), cwd=self.box)
        parts.git("init", "-q", "-b", "main", cwd=self.root)
        self.commit({".github/x.txt": "x\n", ".github/core-tests/test_parts.py": "", ".gitignore": ".work/\n", "core/tests/test_a.py": "a\n", "core/b/tests/test_b.py": "b\n"})
        self.calls = []

    def commit(self, files, mail=FINE, message="A step.", force=()):
        for name, text in files.items():
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            (self.root / name).write_bytes(text if isinstance(text, bytes) else text.encode())
        parts.git("add", "-A", *force, cwd=self.root)
        parts.git("-c", "user.name=x", "-c", f"user.email={mail}", "commit", "-q", "--no-verify", "-m", message, cwd=self.root)
        return parts.git("rev-parse", "HEAD", cwd=self.root)

    def yes(self, **more):
        (self.root / ".work").mkdir(exist_ok=True)
        (self.root / ".work/core-tests.json").write_text(json.dumps({"yes-given": "yes, do it (a day)", "repository": "x/y", "never": ["Zebra-Shop", "Клавиша"], **more}))

    def out(self, *words, cwd=None):
        """GitHub: a bare repository, and a run whose parts are all green, or as `self.parts` leaves them."""
        self.calls.append(words)
        if words[0] == "git":
            return subprocess.run([str(self.server) if w == "git@github.com:x/y.git" else w for w in words], cwd=cwd, check=True, capture_output=True, encoding="utf-8").stdout
        if words[1:3] == ("run", "list"):
            self.sent = parts.git("for-each-ref", "--format=%(objectname)", cwd=self.server)
            return json.dumps([{"databaseId": 5, "headSha": self.ran or self.sent, "status": "completed", "conclusion": self.ended, "url": "https://run"}])
        if words[1:3] == ("run", "delete"):
            return ""
        if words[1:3] == ("run", "view"):
            return json.dumps({"jobs": [{"name": n, "conclusion": c} for n, c in (("plan", "success"), ("windows-1", self.ended), ("macos-1", "skipped"))]}) if "--json" in words else self.log
        into, done = Path(words[-1]), self.box / "done"
        done.mkdir(exist_ok=True)
        wrote(done, parts.files(self.sent, self.server), tree=parts.git("rev-parse", f"{self.sent}^{{tree}}", cwd=self.server))
        for file in done.glob("*.json"):
            (into / file.stem).mkdir()
            file.replace(into / file.stem / file.name)
        self.parts(into)
        return ""

    def send(self, *argv, ended="success", ran=None, left=lambda into: None, log=f"plan\tx\t1 {send.LAST}\nwindows-1\tx\t2 {send.LAST}\n"):
        self.ended, self.ran, self.parts, self.log, self.calls = ended, ran, left, log, []
        with mock.patch.object(send, "out", self.out), mock.patch.object(send, "WAIT_S", 1), mock.patch.object(send.time, "sleep", lambda s: None), \
                mock.patch.dict(parts.SYSTEMS, windows=("w", 2)), contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(said):
            code = send.main([*argv], self.root)
        return code, said.getvalue()

    def test_without_the_yes_nothing_goes_out(self):
        for conf in (None, {"yes-given": ""}, {"yes-given": "  "}, {"yes-given": None}, {"repository": ""}, {"never": []}):
            with self.subTest(conf):
                if conf is not None:
                    self.yes(**conf)
                code, said = self.send("HEAD")
                self.assertEqual((code, self.calls), (2, []), said)
                self.assertIn("has not said yes", said)
        self.assertEqual((self.send("HEAD", "--look")[0], self.calls), (0, []))

    def test_private_things_stay_here(self):
        self.yes()
        clean = parts.git("rev-parse", "HEAD", cwd=self.root)
        for what, files, more, says in (
                ("the author's mail", {"a": "1"}, {"mail": MINE}, "its head: a mail address"),
                ("a mail in a file", {"a": f"one\nask {MINE}\n"}, {}, "a:2: a mail address"),
                ("a password in an address", {"a": "https://me:Zk3Qv9xT7bLm" + "@git.shop.com/x\n"}, {}, "a:1: a mail address"),
                ("a key", {"a": f"x = '{KEY}'\n"}, {}, "a:1: a key"),
                ("a key by its value", {"a": f"it is {VALUE}\n"}, {}, "a:1: the value of MADE_UP_KEY"),
                ("another project", {"a": "as in zebra-shop\n"}, {}, "a:1: a word"),
                ("the name of a file", {"Zebra-Shop.md": "x\n"}, {}, "its names of files: a word"),
                ("this user's folder", {"a": f"C:\\Users\\{send.getpass.getuser()}\\x\n"}, {}, "a:1: a word")):
            with self.subTest(what), mock.patch.dict(os.environ, MADE_UP_KEY=VALUE):
                parts.git("reset", "-q", "--hard", clean, cwd=self.root)
                self.commit(files, **more)
                code, said = self.send("HEAD")
                self.assertEqual((code, self.calls), (2, []), said)
                self.assertIn(says, said)
                for secret in (MINE, KEY, VALUE):
                    self.assertNotIn(secret, said)
        parts.git("reset", "-q", "--hard", clean, cwd=self.root)
        self.commit({"a": f"{FINE} t@example.com @pytest.mark.skip x@1.2 git@github.com https://o:x@github.com/o/r\n"}, message=f"By {FINE}.")
        code, said = self.send("HEAD")
        self.assertEqual(code, 0, said)

    def test_each_form_is_seen(self):
        """One commit with all of them, a file each."""
        self.yes()
        parts.git("config", "color.ui", "always", cwd=self.root)  # the look reads git's bare words all the same
        me, mail, key, login, word = send.getpass.getuser(), "1: a mail address", "1: a key", "1: a login", "1: a word"
        rows = [(MINE.replace("@", "%40"), mail), (f"x\n++ {MINE}", "2: a mail address"), (MINE.encode("utf-16"), "1: not text"), ("word \n" * 200_001, " too large"),
                (f"71234567:{LONG[1:]}", key), (f"sk_live_{LONG}", key), (f"AQ.{LONG}", key), ("ASIA" + "ABCD" * 4, key), ("AGE-SECRET-" + "KEY-1QQ", key),
                (f"NAME_OF_TOKEN={LONG[:20]}", key), (f"db://me:{LONG}" + "@localhost/x", login), (f"db://me:{LONG}!" + "@git.shop.com", login), (f"http://{LONG}" + "@10.0.0.5/", login),
                ("in zebra-shop_db", word), ("in Zebra-ShopApi", word), ("in клавиша", word), (f"C:\\\\Users\\\\{me}", word), (f"C--Users-{me}-x", word), (f"C%3A%5CUsers%5C{me}%5Cx", word)]
        self.commit({**{f"f{i}": text for i, (text, _) in enumerate(rows)}, "Клавиша.md": "x"}, force=["-f"])  # by force: also the settings, which git ignores
        code, said = self.send("HEAD")
        self.assertEqual((code, self.calls), (2, []), said)
        for says in (*(f"f{i}:{kind}" for i, (_, kind) in enumerate(rows)), "its names of files: a word", ".work/core-tests.json: a file that git ignores"):
            with self.subTest(says):
                self.assertIn(f"  {says}", said)

    def test_a_run_whose_log_is_not_whole_stays_and_is_told(self):
        self.yes()
        whole = f"plan\tx\t1 {send.LAST}\nwindows-1\tx\t2 {send.LAST}\n"
        full = mock.patch.object(send, "taken_away", lambda *a, real=send.taken_away: real(*a[:2], self.box))  # a folder: it cannot be written
        for what, log, with_, says in (("a job missing", whole.split("\n")[0], contextlib.nullcontext(), "windows-1"), ("a job cut off", whole.replace(f"2 {send.LAST}", "2"), contextlib.nullcontext(), "windows-1"),
                                       ("no room for it", whole, full, "Errno")):
            with self.subTest(what), with_:
                code, said = self.send("HEAD", log=log)
                self.assertEqual((code, "delete" in [w for c in self.calls for w in c]), (1, False), said)
                self.assertRegex(said, rf"STILL PUBLIC: https://run, .*{says}.*gh run delete 5 -R x/y")

    def test_the_runner_is_tried_in_what_goes_out(self):
        """In the files of that commit, not in those of the folder."""
        self.yes()
        self.commit({".github/core-tests/test_parts.py": "raise SystemExit('selftest changed')"})
        (self.root / ".github/core-tests/test_parts.py").write_text("")
        for argv in ["HEAD"], ["HEAD", "--look"]:
            code, said = self.send(*argv)
            self.assertEqual((code, self.calls), (2, []), said)
            self.assertIn("selftest changed", said)

    def test_a_commit_with_another_runner_goes_with_ours(self):
        """An older commit, or one of another branch, whose `.github/` is neither the one here nor the one of HEAD."""
        self.yes()
        self.commit({".github/x.txt": "older\n", ".github/gone.txt": "x\n"})
        self.commit({".github/x.txt": "ours\n"})
        code, said = self.send("HEAD~1", "--look")
        self.assertEqual(code, 0, said)
        sent = re.search(r"sent as (\w+)", said)[1]
        self.assertEqual(parts.git("rev-parse", f"{sent}:.github", cwd=self.root), parts.git("rev-parse", "HEAD:.github", cwd=self.root))

    def test_what_a_person_has_to_read(self):
        self.commit({"a": "x@example.com https://a.example/b C:/Projects/shop/x /home/bob/y 10.0.0.7 http://me:pw@h.example\n"})
        code, said = self.send("HEAD", "--look")
        self.assertEqual((code, self.calls), (0, []), said)
        for one in "mail: x@example.com", "web address: https://a.example", "folder: C:/Projects/shop", "folder: home/bob", "machine: 10.0.0.7", "login: ://me:pw@h.example":
            self.assertIn(f"  {one}  (a)", said)

    def test_a_branch_that_stays_is_told(self):
        """The network may go while the tests run; the branch is public until somebody takes it away."""
        self.yes()
        real = self.out

        def out(*words, cwd=None):
            if words[-1].startswith(":"):
                raise subprocess.CalledProcessError(1, words, stderr="no network")
            return real(*words, cwd=cwd)
        with mock.patch.object(self, "out", out):
            code, said = self.send("HEAD")
        self.assertIn(f"STILL PUBLIC: {parts.git('for-each-ref', '--format=%(refname)', cwd=self.server)}", said)
        self.assertEqual(code, 1, said)

    def test_one_commit_goes_and_its_own_result_comes_back(self):
        self.yes()
        self.commit({"c": f"{MINE}\n"}, mail=MINE, message="Private, and taken out again.")
        commit = self.commit({"c": "c\n"}, message="What it is about.")
        code, said = self.send("HEAD")
        self.assertEqual(code, 0, said)
        self.assertIn(f"core of {commit}: green", said)
        self.assertEqual((self.root / f".work/core-tests/{commit[:12]}.log").read_text("utf-8").splitlines()[-1], f"core of {commit}: green")
        self.assertEqual(parts.git("log", "--format=%P|%ae|%s", self.sent, cwd=self.server), f"|{FINE}|vibecode.md: test snapshot {commit[:12]}")
        self.assertEqual(parts.git("rev-parse", f"{self.sent}^{{tree}}", cwd=self.server), parts.git("rev-parse", "HEAD^{tree}", cwd=self.root))
        self.assertEqual(parts.git("for-each-ref", cwd=self.server), "", "the branch goes again")
        gone, log = ("gh", "run", "delete", "5", "-R", "x/y"), self.root / f".work/core-tests/{commit[:12]}-5.github.log"
        self.assertEqual((self.calls[-1], log.read_text("utf-8")), (gone, self.log), "and the run, once its log is here")
        for what, more, want, says in (("a part is missing", {"left": lambda into: next(into.glob("*/*.json")).unlink()}, 1, "is missing"),
                                       ("GitHub says red", {"ended": "failure"}, 1, "ended failure"), ("the run of another commit", {"ran": "f" * 40}, 2, "no result")):
            with self.subTest(what):
                code, said = self.send("HEAD", **more)
                self.assertEqual((code, parts.git("for-each-ref", cwd=self.server)), (want, ""), said)
                self.assertIn(says, said)
                self.assertEqual(self.calls[-1] == gone, want == 1, "a red run goes too; one that is not ours is not touched")
                self.assertNotIn(": green\n", said.splitlines()[-1] + "\n")


if __name__ == "__main__":
    unittest.main()
