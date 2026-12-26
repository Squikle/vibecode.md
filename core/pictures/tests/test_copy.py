"""Which page is looked at: never the owner's app, one that `up` keeps, or a copy of a commit. And what the project says wrongly is
named. How a copy starts and ends has its tests beside `walk_copy.py`."""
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
import unittest
from pathlib import Path
from unittest import mock

import common
from pictures import cli, run, second

SERVE = f'"{sys.executable}" -m http.server {{port}} --bind 127.0.0.1'
FIRST = 18451
STARTER = (common.HERE / "walk" / "walk_copy.py").is_file()


class Page(unittest.TestCase):
    def setUp(self):
        box = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(box.cleanup)
        self.top = Path(box.name, "a project").resolve()  # a space, as in many a path
        (self.top / ".kit").mkdir(parents=True)
        (self.top / "index.html").write_text("one", encoding="utf-8")
        self.place = run.Place(self.top, self.top / ".kit" / "app.json", self.top / ".kit" / "looks.json", self.top / ".work" / "pictures")

    def say(self, name="app.json", **said):
        (self.top / ".kit" / name).write_text(json.dumps(said), encoding="utf-8")

    def refused(self, *argv):
        with mock.patch.object(cli.common, "root", lambda: self.top), mock.patch.object(cli.common, "work", lambda: self.top / ".work"), \
                contextlib.redirect_stderr(io.StringIO()), contextlib.redirect_stdout(io.StringIO()), mock.patch.object(run.Run, "drive", side_effect=AssertionError("looked")):
            try:
                cli.main(["pictures", *argv])
            except common.Refused as e:
                return e.code, str(e)
            except SystemExit as e:
                return e.code, ""

    def test_what_cannot_be_is_refused_before_any_look(self):
        app, his = {"url": "http://127.0.0.1:18000", "second": {"up": SERVE, "port": FIRST}}, "is the owner's own app or one"
        here = self.top / ".work" / "app" / "here.json"  # this machine's own word for where his app runs
        here.parent.mkdir(parents=True), here.write_text('{"url": "http://127.0.0.1:18003"}', encoding="utf-8")
        for said, ways, argv, word in (
                ({}, {}, [], "what to do"), ({}, {}, ["paint"], "paint"), ({}, {}, ["contrast", "x"], "takes no"), ({}, {}, ["shot", "--ports", "1"], ""),
                ({}, {}, ["contrast"], '"second"' if STARTER else "walk_copy.py"),
                (app, {}, ["shot", "--url", "http://127.0.0.1:18000"], f":18000 {his}"), (app, {}, ["shot", "--url", "localhost:18000/x"], f":18000 {his}"),
                (app, {}, ["shot", "--url", "http://127.0.0.1:18003"], f":18003 {his}"), (app, {}, ["overlap", "--viewports", "1512x860,700x600"], "one size at a time"),
                (app, {"never": [18001]}, ["shot", "--url", "http://[::1]:18001/x"], f":18001 {his}"), (app, {}, ["shot", "--url", "http://127.0.0.1:18002"], "nothing answers"),
                (app, {"never": ["18001"]}, ["shot", "--url", "http://127.0.0.1:18001"], '"never"'), (app, {"states": []}, ["contrast"], '"states"'), (app, {"canvas": {"scene": "x"}}, ["contrast"], '"camera"'), (app, {}, ["jitter", "--of", "canvas"], "canvas"),
                (app, {}, ["contrast", "--viewports", "wide"], "wide"), (app, {}, ["contrast", "--again"], "--run"), (app, {}, ["contrast", "--run", "../x"], "not a path")):
            with self.subTest(argv=argv, said=said, ways=ways):
                self.say(**said), self.say("looks.json", **ways)
                code, why = self.refused(*argv)
                self.assertEqual(code, 2), self.assertIn(word, why)

    def test_the_owners_app_is_known_by_what_the_hidden_folder_says(self):
        """The kit's settings lie there and nowhere else; the app to look at is the project's, or the one of the lane one stands in."""
        home, lane = self.top / common.HIDDEN, self.top / common.HIDDEN / "jobs" / "a"
        self.say(url="http://127.0.0.1:18000")
        home.mkdir(), (self.top / ".kit").rename(home / ".kit")
        for at in (self.top, home):
            common.run(["git", "init", "-q", "-b", "main", at], 60)
        common.git("-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-q", "--allow-empty", "-m", "one", cwd=self.top)
        common.git("worktree", "add", "-q", "--detach", lane, cwd=self.top)
        self.addCleanup(os.chdir, os.getcwd())
        for here, top in ((self.top, self.top), (home, self.top), (lane, lane)):
            with self.subTest(here.name), mock.patch.object(run, "looks", wraps=run.looks) as asked:
                os.chdir(here)
                with self.assertRaises(common.Refused) as e:
                    cli.main(["pictures", "shot", "--url", "http://127.0.0.1:18000"])
                self.assertIn("is the owner's own app", str(e.exception))
                self.assertEqual(asked.call_args[0][0], run.Place(top, home / ".kit" / "app.json", home / ".kit" / "looks.json", home / ".work" / "pictures"))

    def test_a_page_on_this_machine_is_asked_past_the_proxy(self):
        class Fine(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200), self.end_headers()

            def log_message(self, *_):
                pass
        app = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Fine)
        threading.Thread(target=app.serve_forever, daemon=True).start()
        self.addCleanup(app.server_close), self.addCleanup(app.shutdown)
        with mock.patch.dict(os.environ, {"http_proxy": "http://127.0.0.1:9", "no_proxy": ""}):
            self.assertTrue(second.answers(f"127.0.0.1:{app.server_port}/index.html"))
        with mock.patch.dict(os.environ, {"http_proxy": f"http://127.0.0.1:{app.server_port}", "no_proxy": ""}):
            self.assertTrue(second.answers("http://shop.example/index.html"))  # another machine's address: the user's proxy knows the way

    @unittest.skipIf(not STARTER, "walk/walk_copy.py is not here")
    def test_a_copy_stays_from_up_to_down_and_one_of_a_commit_shows_it(self):
        self.say(second={"up": SERVE, "port": FIRST}), self.addCleanup(second.down, self.place)
        git = lambda *a: subprocess.run(["git", "-C", str(self.top), "-c", "user.name=x", "-c", "user.email=x@example.com", *a], check=True, capture_output=True, text=True).stdout.strip()
        git("init", "-q"), git("add", "index.html"), git("commit", "-qm", "one")
        (self.top / "index.html").write_text("two", encoding="utf-8")

        def shows(copy):
            with second.urllib.request.urlopen(copy.url) as got:
                return got.read().decode()
        one, sha = second.up(self.place, {"never": [FIRST]})
        self.assertEqual((shows(one), one.port != FIRST, second.up(self.place, {})[0].id, second.running(self.place).id), ("two", True, one.id, one.id))
        beside = self.place._replace(top=self.top.parent / "another")  # another job's lane: a look there would judge this one's code
        self.assertIsNone(second.running(beside))
        with self.assertRaises(second.Wrong) as e:
            second.up(beside, {})
        self.assertIn(str(self.top), e.exception.why), self.assertTrue(one.answers())
        self.assertEqual(second.down(self.place), "down"), self.assertFalse(second.answers(one.url))
        two, _ = second.up(self.place, {}, sha=sha[:9])
        self.assertEqual((shows(two), second.up(self.place, {}, sha=sha)[0].id), ("one", two.id))
        self.assertEqual((second.down(self.place), second.down(self.place)), ("down", "no copy is up"))
        self.assertEqual((sorted(p.name for p in self.place.out.iterdir()), len(git("worktree", "list").splitlines())), (["copy.log"], 1))
        self.say(second={"up": f'"{sys.executable}" -c "raise SystemExit(3)" {{port}}', "port": FIRST})
        with self.assertRaises(second.Wrong) as e:
            second.up(self.place, {}, sha=sha)
        self.assertIn("ended with 3", e.exception.why), self.assertEqual(len(git("worktree", "list").splitlines()), 1)

    @unittest.skipIf(not shutil.which("node"), "no node")
    def test_without_playwright_it_says_what_to_do(self):
        out = self.place.out / "x"
        out.mkdir(parents=True)
        with self.assertRaises(second.Wrong) as e:
            run.Run(run.parse(["contrast"], self.place), out, {"out": str(out), "modules": [str(self.top)]}).drive("contrast")
        self.assertIn("npm install", e.exception.fix), self.assertEqual(list(out.iterdir()), [])


if __name__ == "__main__":
    unittest.main()
