"""kit follow with a project and the repositories of a second computer, all in one scratch folder. No other machine is
reached: each place is a remote that is a folder."""
import contextlib
import http.server
import io
import json
import os
import re
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

import common
from follow import cli, push


def git(at, *args):
    return subprocess.run(["git", "-c", "user.name=Test", "-c", "user.email=test@example.com", *args], cwd=at, check=True,
                          capture_output=True, text=True).stdout.strip()


def commit_own(at):
    (at / "own.txt").write_text("own")
    git(at, "add", "-A")
    git(at, "commit", "-q", "-m", "own")


# What is there; how it came; what the line says; the way on, with the second computer and the project.
LEFT_ALONE = (
    ("commits", commit_own, "commits that main lacks", lambda at, main: git(main, "pull", "-q", "--no-rebase", "--no-edit", str(at), "lts")),
    ("changes", lambda at: (at / "page.txt").write_text("mine"), "not committed", lambda at, main: git(at, "restore", ".")),
    ("a new file in the way", lambda at: (at / "new.txt").write_text("mine"), "not committed", lambda at, main: (at / "new.txt").unlink()),
    ("takes no push", lambda at: git(at, "config", "receive.denyCurrentBranch", "refuse"), "updateInstead",
     lambda at, main: git(at, "config", "receive.denyCurrentBranch", "updateInstead")),
    ("does not answer", lambda at: at.rename(at.with_name("away")), 'git says "', lambda at, main: at.with_name("away").rename(at)),
)


class Follow(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve()
        self.main = self.top / "pro ject"
        self.main.mkdir()
        git(self.main, "init", "-q", "-b", "main")
        (self.main / ".gitignore").write_text(".work/\n")
        self.first = self.merge("one")
        os.chdir(self.main)
        start = mock.patch.object(common, "detach")
        self.started = start.start()
        self.addCleanup(start.stop)

    def merge(self, text):
        (self.main / "page.txt").write_text(text)
        git(self.main, "add", "-A")
        git(self.main, "commit", "-q", "-m", text)
        return git(self.main, "rev-parse", "HEAD")

    def second(self, folder="second"):
        """The checkout on the second computer, with `lts` open."""
        at = self.top / folder
        git(self.top, "clone", "-q", str(self.main), str(at))
        git(at, "switch", "-q", "-c", "lts")
        git(at, "config", "receive.denyCurrentBranch", "updateInstead")
        return at

    def name(self, *places):
        """Each is a remote of the project from now on, under its folder's name."""
        for x in places:
            if Path(x).name not in git(self.main, "remote").split():
                git(self.main, "remote", "add", Path(x).name, str(x))
        common.write(push.setting(), {"lts": {"to": [Path(x).name for x in places]}})

    def kit(self, *words):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["follow", *words])
        return code, out.getvalue()

    def test_off_and_a_setting_that_it_would_misread(self):
        self.assertEqual((push.places(), push.due(), self.kit("kick")), ([], [], (0, "FOLLOW off\n")))
        self.assertRegex(self.kit("status")[1], f'add "lts".* to {re.escape(push.setting().as_posix())}\n')
        git(self.main, "init", "-q", "--bare", "stranger")  # a repository among the project's files: its hooks would run
        for said, given in (("a word, not a list", {"to": "origin"}), ("empty", {"to": []}), ("an option", {"to": ["--mirror"]}), ("a path", {"to": [str(self.top)]}), ("a folder of the project", {"to": ["stranger"]}), ("the same as a path", {"to": ["./stranger"]}), ("no text", {"to": [1, ["a"]]}),
                            ("no `to`", {"branch": "lts"}), ("no object", ["origin"]), ("main", {"to": ["origin"], "branch": "main"})):
            with self.subTest(said):
                common.write(push.setting(), {"lts": given})
                self.assertRaises(common.Refused, push.kick)
                self.assertEqual([where for where, _ in push.due()], ["setting"])
        self.name("origin")
        self.assertEqual(push.places(), ["origin"])
        self.started.assert_not_called()

    def test_a_setting_that_a_pull_brought_does_nothing(self):
        """Also one that names a remote the project has, and after a merge that broke off, here at a name no disk takes: the
        file is then there and git does not track it. The owner's own setting goes on beside it."""
        far, brought = self.top / "origin", self.main / ".work/ci/machine.json"
        git(self.top, "init", "-q", "--bare", str(far))
        git(self.main, "remote", "add", "origin", str(far))
        for n, to in enumerate(("origin", str(far))):
            for what, more in (("breaks off", [f"z{n}/{'n' * 300}"]), ("arrives", [])):
                with self.subTest(what, to=to):
                    (self.top / "said").write_text(json.dumps({"lts": {"to": [to]}}))
                    blob, first = git(self.main, "hash-object", "-w", str(self.top / "said")), git(self.main, "rev-parse", "HEAD")
                    for path in (brought.relative_to(self.main).as_posix(), *more):
                        git(self.main, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}")
                    theirs = git(self.main, "commit-tree", git(self.main, "write-tree"), "-p", first, "-m", "theirs")
                    git(self.main, "read-tree", first)
                    done = subprocess.run(["git", "merge", "-q", "--ff-only", theirs], cwd=self.main, capture_output=True)
                    self.assertEqual((bool(done.returncode), bool(git(self.main, "ls-files", ".work"))), (bool(more), not more))
                    self.assertTrue(brought.exists())
                    self.assertEqual((push.places(), push.due(), push.kick()), ([], [], "off"))
                    self.assertRaises(common.Refused, push.run)
                    self.name("mine")
                    self.assertEqual(push.places(), ["mine"])
                    push.setting().unlink()
                    git(self.main, "reset", "-q", "--hard", first)
                    brought.unlink(missing_ok=True)
        self.assertEqual(git(far, "for-each-ref"), "")
        self.started.assert_not_called()

    def test_words_that_run_nothing(self):
        for words in (("run",), ("run", "--dry"), ("run", "--now"), ("kick", "--dry"), ()):
            with self.subTest(words), self.assertRaises(common.Refused) as e:
                cli.main(["follow", *words])
            self.assertEqual(e.exception.code, 2)
        self.assertFalse((self.main / push.RECORD).exists())

    def test_a_merge_arrives(self):
        there, bare = self.second(), self.top / "bare.git"
        git(self.top, "init", "-q", "--bare", str(bare))
        self.name(there, bare)
        tip = self.merge("two")
        self.assertEqual(self.kit("run", "--dry")[1].count(f"{tip}:refs/heads/lts"), 2)
        self.assertEqual(git(there, "rev-parse", "lts"), self.first)
        self.assertEqual(push.due(), [])
        self.assertEqual(self.started.call_args.args[0][-2:], ["follow", "run"])
        self.assertEqual(self.kit("status")[0], 1)
        code, said = self.kit("run")
        self.assertEqual((code, said.count(f"has the newest, {tip[:8]}")), (0, 2), said)
        self.assertEqual((there / "page.txt").read_text(), "two")
        self.assertEqual((git(bare, "rev-parse", "lts"), git(bare, "branch", "--format=%(refname:short)")), (tip, "lts"))
        with mock.patch.object(push, "AGAIN_S", -1):
            self.assertEqual(push.kick(), "nothing new")
        self.merge("three")
        self.assertEqual(push.kick(), "started")

    def test_what_is_there_stays_and_is_told_when_it_lasts(self):
        for n, (what, make, says, mend) in enumerate(LEFT_ALONE):
            with self.subTest(what):
                there, other = self.second(f"second{n}"), self.second(f"other{n}")
                make(there)
                self.name(there, other)
                (self.main / "new.txt").write_text(f"new {n}")
                before, tip = self.stands(there), self.merge(what)
                code, said = self.kit("run")
                self.assertEqual((code, self.stands(there), git(other, "rev-parse", "lts")), (1, before, tip), said)
                self.assertIn(says, said)
                self.assertEqual((push.kick(), push.late(time.time())), ("nothing new", []))
                with mock.patch.object(push, "AGAIN_S", -1):  # an hour later
                    self.assertEqual(push.kick(), "started")
                self.merge(f"{what}, one more")
                begun = time.time()
                self.kit("run")
                (place, told), = push.late(begun + push.BEHIND_S)  # counted from the first failure, not from the last
                self.assertEqual((place, says in told, told.index("kit follow run") < 145), (there.name, True, True), told)  # `Now.md` cuts it
                mend(there, self.main)
                self.assertEqual(self.kit("run")[0], 0)
                self.assertEqual(git(there, "rev-parse", "lts"), git(self.main, "rev-parse", "main"))
                self.assertEqual(push.late(time.time() + push.BEHIND_S + 1), [])
                git(self.main, "rm", "-q", "new.txt")
                self.merge(f"end {what}")

    def stands(self, at):
        at = at if at.exists() else at.with_name("away")
        return git(at, "rev-parse", "lts"), git(at, "status", "--porcelain"), {x.name: x.read_text() for x in at.glob("*.txt")}

    def test_a_merge_during_a_push_goes_too_and_a_second_run_gives_way(self):
        there, real, sent = self.second(), common.run, []
        self.name(there)
        self.merge("two")

        def slow(args, *more, **named):
            if "push" in args:
                sent.append(args[-1])
                if len(sent) == 1:
                    self.merge("three")
                    self.assertRaises(common.Held, push.run)
            return real(args, *more, **named)
        with mock.patch.object(common, "run", slow):
            push.run()
        self.assertEqual((len(sent), (there / "page.txt").read_text()), (2, "three"))

    def test_nothing_is_asked(self):
        """git and ssh as they are started for a place that wants a login. The program that would ask is `echo`: its answer
        would come to the server as a login."""
        logins = []

        class Login(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                logins.append(self.headers["Authorization"])
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="x"')
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *_):
                pass
        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Login)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        for key, value in (("credential.helper", ""), ("core.askPass", "echo")):
            git(self.main, "config", key, value)
        self.name(f"http://127.0.0.1:{server.server_port}/a.git")
        with mock.patch.dict(os.environ, {"SSH_ASKPASS": "echo"}):
            self.assertEqual(self.kit("run")[0], 1)
        self.assertEqual(set(logins), {None})
        real, sent = common.run, []

        def seen(args, *more, env=None, **named):
            if "push" not in args:
                return real(args, *more, env=env, **named)
            sent.append(env.get("GIT_SSH_COMMAND"))
            return subprocess.CompletedProcess(args, 0, "", "")
        with mock.patch.dict(os.environ), mock.patch.object(common, "run", seen):
            for key in ("GIT_SSH_COMMAND", "GIT_SSH"):
                os.environ.pop(key, None)
            push._push("there", self.first, {})
            os.environ["GIT_SSH"] = "own-ssh"
            push._push("there", self.first, {})
            del os.environ["GIT_SSH"]
            git(self.main, "config", "core.sshCommand", "ssh -i own-key")
            push._push("there", self.first, {})
        self.assertEqual(sent, [push.SSH, None, None])  # the owner's own way stays: git finds it by itself
        self.assertIn("BatchMode=yes", push.SSH)

    def test_no_password_is_shown_or_kept(self):
        for to in ("https://me:word@host.example/a.git", ["https://me:word@host.example/a.git", ""], ["https://me:word@host.example/a\n"]):
            common.write(push.setting(), {"lts": {"to": to}})
            with self.assertRaises(common.Refused) as e:  # `kit follow run` prints it as it is
                push.places()
            self.assertNotIn("word", f"{e.exception}{push.due()}")
        with mock.patch.object(push, "kick", side_effect=OSError("no https://me:word@host.example/a")):
            self.assertEqual(push.due(), [("setting", "no https://...@host.example/a")])
        common.main_checkout()  # kept from here on, so the stand-in below answers the push alone
        for said, left in (("fatal: unable to access 'https://me:word@host.example/a.git/': no", "'https://...@host.example/a.git/'"),
                           ("fatal: unable to access 'https://me:wo@r/d@host.example/a.git/': no", "'https://...@host.example/a.git/'"),
                           ("fatal: proxy http://me:wo@r word@proxy.example", "proxy http://...@proxy.example"), ("error: password: word1", "error: password: "),
                           ("fatal: 'me:word@host.example/a.git' is no repository", "fatal: 'me:...@host.example/a.git'"),
                           ("fatal: 'git@host.example:a/b.git' is no repository", "'git@host.example:a/b.git'"),
                           ("!\tx:refs/heads/lts\t[remote rejected] (\x1b[31mtoken=word1)", "[remote rejected] ( [31mtoken=")):
            with self.subTest(said), mock.patch.object(common, "run", return_value=subprocess.CompletedProcess([], 128, "", said)):
                told = push.line("second", push._push("second", self.first, {}))
                self.assertEqual(("word" in told.replace("password", ""), told.isprintable(), left in told), (False, True, True), told)


if __name__ == "__main__":
    unittest.main()
