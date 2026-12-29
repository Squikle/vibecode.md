"""The owner's app follows `main`, with a real small web server in a scratch project, on free ports of its own."""
import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.request
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(CORE), str(CORE / "app")]
import follow  # noqa: E402
import running  # noqa: E402
import selftest  # noqa: E402
from gate import lock  # noqa: E402

PY = f'"{sys.executable}" -I'
# The app: it reads its version once, as it starts, and notes each start. `slow` holds the start as long as it is there, `broken` ends it.
# /commit gives what `up` was told, or what stands in the file `says`.
SERVE = selftest.ENDS + """import http.server, os, sys, time
from pathlib import Path
here = Path(__file__).parent
notes, port, text = Path(sys.argv[1]), int(sys.argv[2]), (here / "src/version.txt").read_text()
with open(notes / "starts", "a") as f: f.write(text + "\\n")
(notes / "env").write_text(" ".join(k for k in os.environ if k.startswith(("GIT_", "KIT_", "VIBECODE_"))))
if (here / "src/broken").exists(): sys.exit("cannot read the prices")
while (notes / "slow").exists(): time.sleep(0.1)
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        said = notes / "says"
        odd = said.read_text() if self.path == "/commit" and said.exists() else ""
        if odd == "500": return self.send_error(500)
        if odd == "drip":
            self.send_response(200); self.end_headers()
            for _ in range(60): self.wfile.write(b"."); self.wfile.flush(); time.sleep(0.5)
        what = {"/health": text, "/commit": '{"commit": "%s"}' % (said.read_text() if said.exists() else os.environ.get("APP_COMMIT"))}.get(self.path)
        self.send_response(200 if what else 404); self.end_headers(); self.wfile.write((what or "").encode())
    def log_message(self, *a): pass
class S(http.server.ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"
(notes / "pid").write_text(str(os.getpid()))
S(("127.0.0.1", port), H).serve_forever()
"""
# An `up` that ends, as `docker compose up -d`: it puts a new server in the place of the old one.
REPLACE = """import os, signal, subprocess, sys, time
from pathlib import Path
""" + selftest.END + """notes, here = Path(sys.argv[1]), Path(__file__).parent
if (here / "src/broken").exists(): sys.exit("the build failed")
if (notes / "pid").exists():
    try: end(notes / "pid")
    except OSError: pass
    time.sleep(1.5)
new = {"creationflags": 0x08000200} if sys.platform == "win32" else {"start_new_session": True}
subprocess.Popen([sys.executable, "-I", str(here / "serve.py"), *sys.argv[1:]], stdin=-3, stdout=-3, stderr=-3, **new)
"""


class App(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.top, self.notes, self.out = (self.dir / x for x in ("my shop", "notes", "my shop/.work/app"))
        self.port = selftest.free_port()
        self.addCleanup(self.clear)
        self.notes.mkdir(), (self.top / "src").mkdir(parents=True)
        self.put("serve.py", SERVE), self.put("replace.py", REPLACE), self.put(".gitignore", ".work/\n"), self.put("src/version.txt", "one")
        self.stays, self.ends = (f'{PY} {x}.py "{self.notes}" {self.port}' for x in ("serve", "replace"))
        self.git("init", "-q", "-b", "main")
        self.say(up=self.stays)
        self.place = follow.Place(self.top, self.top / ".kit/app.json", self.out)

    def clear(self):
        was, note = self.state(), self.notes / "pid"
        follow.stop(was.get("pid"), was.get("born"))
        with contextlib.suppress(OSError, ValueError):  # no app wrote its number
            pid, when = int(note.read_text()), follow.born(int(note.read_text()))
            if not lock.gone(f"pid {pid}", note.stat().st_mtime):  # else the number may be another program's by now
                follow.stop(pid, when)
        for _ in range(50):  # Windows holds the folder of a program for a moment
            for at in self.dir.glob("my shop/.git/**/*"):  # git writes its objects read-only, which Windows does not delete
                with contextlib.suppress(OSError):
                    at.chmod(0o700)
            shutil.rmtree(self.dir, ignore_errors=True)
            if not self.dir.exists():
                return
            time.sleep(0.1)

    # ---- the project
    def put(self, path, text):
        (self.top / path).parent.mkdir(parents=True, exist_ok=True)
        (self.top / path).write_bytes(text.encode())

    def git(self, *a):
        return subprocess.run(["git", *a], cwd=self.top, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, **files):
        for path, text in files.items():
            self.put(path.replace("__", "/"), text) if text is not None else (self.top / path.replace("__", "/")).unlink()
        self.git("add", "-A"), self.git("commit", "-q", "--allow-empty", "-m", "x")
        return self.git("rev-parse", "HEAD")

    def say(self, **conf):
        self.put(".kit/app.json", json.dumps({"follows": True, "url": f"http://127.0.0.1:{self.port}", "answers": "/health", **conf}))
        self.commit()

    def version(self, text):
        self.put("src/version.txt", text)
        return self.commit()

    # ---- the program, and what it left
    def call(self, *a, code=0):
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", follow.__file__, a[0], "--top", self.top, "--settings", self.top / ".kit/app.json",
                               "--out", self.out, *a[1:]], capture_output=True, text=True, encoding="utf-8", timeout=120,
                              env={**os.environ, "GIT_DIR": str(self.dir / "no"), "KIT_TICK": "1"})  # as a git hook would call it
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        return done.stdout + done.stderr

    def merged(self, *then, code=0):
        """What a merge starts, waited for."""
        follow.mark(self.place)
        self.call("marked", *then, code=code)

    def state(self):
        return follow.state(follow.Place(self.top, None, self.out))

    def lose(self):
        """Ends the app and its keeper as a power cut does, so nobody has written down how it ended. `stop` ends the app first: a keeper
        that is left a moment longer, as on a busy computer, still writes it."""
        was = self.state()
        follow.stop(was["pid"], was["born"])
        self.until(lambda: follow.born(was["pid"]) != was["born"])
        self.place.ended.unlink(missing_ok=True)

    def note(self, name):
        return (self.notes / name).read_text() if (self.notes / name).exists() else ""

    def starts(self):
        return self.note("starts").split()

    def page(self):
        try:
            with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(f"http://127.0.0.1:{self.port}/health", timeout=5) as got:
                return got.read().decode()
        except OSError:
            return None

    def until(self, ready, seconds=60):
        end = time.monotonic() + seconds
        while not (got := ready()):
            if time.monotonic() > end:
                self.fail(f"{self.state()} {follow.status(self.place)}")
            time.sleep(0.1)
        return got

    # ---- the tests
    def test_after_a_merge_the_address_gives_the_new_state(self):
        for how, up in (("the command stays", self.stays), ("the command ends", self.ends)):
            with self.subTest(how):
                self.say(up=up)
                for text in ("one", "two"):
                    head = self.version(f"{text} {how}".replace(" ", "-"))
                    t0 = time.monotonic()
                    self.assertIn("restarts in the background", self.call("kick"))
                    self.assertLess(time.monotonic() - t0, 5)
                    self.until(lambda: self.state().get("runs") == head and not follow.held(self.place))
                    self.assertEqual((self.page(), self.state()["word"]), (self.note("starts").split()[-1], "ok"))
                    self.assertTrue(self.page().startswith(text))
                    self.assertRegex(self.call("status"), rf"^app: ok {head[:8]} \d\d:\d\d")
        self.assertEqual(self.note("env"), "")  # nothing of the hook that called

    def test_two_kicks_while_it_restarts_make_one_more(self):
        (self.notes / "slow").touch()
        self.version("one"), self.call("kick")
        self.until(self.starts)
        first = self.git("rev-parse", "HEAD")[:8]
        self.assertIn(f"{first} is on its way up already", self.call("kick"))  # a second caller for the same merge
        self.assertNotIn("one more", self.call("status"))
        self.version("two")
        self.assertIn("restarts in the background", self.call("kick"))
        self.assertRegex(self.call("status"), r"running since .* one more")
        head = self.version("three")
        self.assertIn(f"{head[:8]} is on its way up already", self.call("kick"))
        (self.notes / "slow").unlink()
        self.until(lambda: self.state().get("runs") == head and not follow.held(self.place))
        self.assertEqual((self.starts(), self.page(), self.place.pending.exists()), (["one", "three"], "three", False))
        said = (self.out / "app.log").read_text(encoding="utf-8")
        self.assertIn(f"nothing restarts for {head[:8]}: the app runs this state already", self.call("kick"))
        self.assertEqual(((self.out / "app.log").read_text(encoding="utf-8"), self.place.pending.exists()), (said, False))
        self.lose()
        self.assertIn("restarts in the background", self.call("kick"))  # it went down since
        self.until(lambda: len(self.starts()) == 3 and self.page() and not follow.held(self.place))

    def test_nothing_to_do(self):
        self.version("one"), self.merged(), follow.mark(self.place)
        with mock.patch.object(running, "answer", side_effect=[None, 200]):  # a busy machine: one look got no answer
            follow.run(self.place)
        self.assertEqual((len(self.starts()), self.state()["word"]), (1, "skip"))
        rows = [("the same state", None, 1, "runs this state already"), ("a commit with no change", {}, 1, "0 files"), ("only docs", {"docs__a - b.md": "x", "deep__down__c.md": "y"}, 1, "2 files, none"),
                ("the way it starts", {".kit__app.json": json.dumps({"up": self.stays, "url": f"http://127.0.0.1:{self.port}", "answers": "/health"})}, 2, ""),
                ("code moved into docs", {"src__old.py": "a = 1\n" * 30}, 3, ""), ("", {"src__old.py": None, "docs__old.md": "a = 1\n" * 30}, 4, "")]
        for name, files, starts, why in rows:
            with self.subTest(name):
                head = self.commit(**files) if files is not None else self.git("rev-parse", "HEAD")
                self.merged()
                self.assertEqual((len(self.starts()), self.state()["word"], self.state()["runs"]), (starts, "skip" if why else "ok", head))
                self.assertIn(why, self.state()["why"])
        self.git("switch", "-q", "-c", "side"), self.version("side"), self.merged()
        self.assertEqual((len(self.starts()), self.state()["why"]), (4, "the folder is on side, not on main"))

    def test_an_app_that_a_reboot_ended_starts_again(self):
        self.version("one"), self.call("run")
        self.lose(), self.until(lambda: self.page() is None)
        self.assertRegex(self.call("status", code=1), "^app: DOWN .*/health does not answer 200 now")
        self.merged()
        self.assertEqual((self.page(), self.starts()), ("one", ["one", "one"]))

    def test_a_start_that_fails_says_so_and_names_the_state_before(self):
        for how, up, page, now in (("it stays", self.stays, None, f"http://127.0.0.1:{self.port}/health does not answer 200 now"), ("it ends", self.ends, "one", "it still answers")):
            with self.subTest(how):
                self.say(up=up)
                good = self.commit(src__version="one", src__broken=None) if (self.top / "src/broken").exists() else self.version("one")
                self.call("run")
                bad = self.commit(src__broken="x")
                self.merged(code=1)
                self.assertEqual((self.state()["word"], self.state()["head"], self.state()["runs"], self.page()), ("fail", bad, good, page))
                said = self.call("status", code=1)
                for part in (f"FAILED {bad[:8]}", "`up` ended with 1", "cannot read the prices" if page is None else "the build failed", f"before it: {good[:8]}, {now}"):
                    self.assertIn(part, said)
                self.assertIn(said.split("; before")[0].rsplit(": ", 1)[1], (self.out / "app.log").read_text(encoding="utf-8"))
        self.commit(src__broken=None), self.merged()  # what still runs is right again
        self.assertEqual((self.page(), self.state()["word"], len(self.starts())), ("one", "skip", 3))

    def test_no_password_of_its_log_goes_on(self):
        """`status` and the coordinator's message show the last line up to its sign 160: a password that lies across it is hidden before the cut."""
        for name, line in (("in an address", "x" * 130 + " postgres://shop:%s@db/shop is away" % "Zebr1aGnu4Okapi7Zebr1aGnu4Okapi7"), ("by its name", "DB_PASSWORD=Zebr1aGnu4")):
            with self.subTest(name):
                self.put("up.py", f"print({line!r}); raise SystemExit(3)")
                self.say(up=f"{PY} up.py")
                self.assertNotIn("Zebr", self.call("run", code=1))
                said = self.call("status", code=1)
                self.assertRegex(said, f"`up` ended with 3: {line[:12]}.*; http://127.0.0.1:{self.port}/health does not answer 200 now")  # what follows it stays
                self.assertIn("Zebr1a", (self.out / "up.log").read_text(encoding="utf-8"))  # the app's own file stays as it is
                for file in ("state.json", "app.log"):
                    self.assertNotIn("Zebr", (self.out / file).read_text(encoding="utf-8"))
                self.assertNotIn("Zebr", said)
                old = json.loads((self.out / "state.json").read_text(encoding="utf-8"))  # as an older kit left it
                (self.out / "state.json").write_text(json.dumps({**old, "tail": [line], "why": f"cannot start {line}"}), encoding="utf-8")
                self.assertNotIn("Zebr", self.call("status", code=1) + str(self.state()))
        self.put("up.py", "print('a=' + 'y' * 70000 + ' token=Zebr1aGnu4' + 'x' * 65520); raise SystemExit(3)")  # what is read begins in the middle of a line
        self.commit()
        self.assertNotIn("Gnu4", self.call("run", code=1) + self.call("status", code=1))
        self.say(up=f"{PY} up.py", url=f"http://shop:{'Zebr1aGnu4'}@127.0.0.1:{self.port}")
        said = self.call("run", code=1) + self.call("status", code=1)
        self.assertIn("/health does not answer 200 now", said)
        self.assertNotIn("Zebr", said)

    def test_what_answered_before_is_never_taken_for_the_app(self):
        other = subprocess.Popen([sys.executable, "-I", self.top / "serve.py", self.notes, str(self.port)])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        self.until(self.page)
        self.say(up=f"{PY} -c \"import time; time.sleep(60)\"")
        limit, follow.LIMIT_S = follow.LIMIT_S, 2
        self.addCleanup(setattr, follow, "LIMIT_S", limit)
        follow.mark(self.place)
        self.assertEqual(follow.run(self.place), 1)
        self.assertIn("something answered at", self.state()["why"])
        self.assertIsNone(self.state()["pid"])  # what it started is gone again
        self.assertIsNone(other.poll())  # and what it did not start is not touched

    def test_an_up_that_fails_after_the_first_answer(self):
        """As `docker compose up --wait` with a second service that never gets well: the page is there before the word is."""
        self.put("both.py", "import subprocess, sys, time\nfrom pathlib import Path\n" + REPLACE.split("\n", 2)[2].split("if (here")[0]
                 + "new = {'creationflags': 0x08000200} if sys.platform == 'win32' else {'start_new_session': True}\n"
                 "subprocess.Popen([sys.executable, '-I', str(here / 'serve.py'), *sys.argv[1:]], stdin=-3, stdout=-3, stderr=-3, **new)\n"
                 "while not (notes / 'go').exists(): time.sleep(0.1)\nsys.exit(int((notes / 'go').read_text()) and 'the api is not healthy')\n")
        for ends, code, want, more in (("0", 0, "app: ok", ""), ("1", 1, "app: FAILED", "`up` ended with 1 after the app had answered: the api is not healthy; not sure which version runs")):
            with self.subTest(ends=ends):
                self.say(up=f'{PY} both.py "{self.notes}" {self.port}')
                self.call("run")
                self.assertIsNotNone(self.state()["pid"])
                (self.notes / "go").write_text(ends)
                self.until(lambda: self.state()["pid"] is None)
                said = self.call("status", code=code)
                self.assertIn(want, said), self.assertIn(more, said)
                self.assertEqual(self.page(), "one")
                self.kill_page(), (self.notes / "go").unlink()

    def kill_page(self):
        pid = int(self.note("pid"))
        follow.stop(pid, follow.born(pid)) if follow.WIN else os.kill(pid, 9)
        self.until(lambda: self.page() is None)

    def test_the_old_version_is_never_taken_for_the_new_one(self):
        nothing = f"{PY} -c pass"
        self.say(up=self.ends), self.version("one"), self.call("run")
        one = self.state()["runs"]
        with self.subTest("`down` failed"):
            self.say(up=self.ends, down=f"{PY} -c \"raise SystemExit('no such container')\"")
            two = self.version("two")
            self.merged(code=1)
            said = self.call("status", code=1)
            self.assertRegex(said, rf"FAILED {two[:8]} .*`down` ended with 1, but something still answers .*no such container; before it: {one[:8]}, it still answers")
            self.assertEqual((self.page(), self.starts()), ("one", ["one"]))
        with self.subTest("`up` replaced nothing"):
            self.say(up=nothing)
            three = self.version("three")
            self.merged()
            self.assertRegex(self.call("status", code=3), rf"not sure which version runs: something answered at .* all the time.* \| main is at {three[:8]}")
            self.assertIn("not sure which version runs", self.call("kick"))
            was = self.state()
            self.merged()  # a second hook: nothing is done twice, and the word about it stays
            self.assertEqual(self.state(), was), self.call("status", code=3)
            for _ in range(2):
                self.assertRegex(str(follow.publish(self.place, three)), r"^\(3, .not sure which version runs: something answered at .*`kit app run`")
        with self.subTest("he asks, and this time it does"):
            (self.out / "here.json").write_text(json.dumps({"up": self.ends}))  # no commit: the version is the same
            self.assertIn(f"app: ok {three[:8]}", self.call("run"))
            self.assertEqual((self.page(), self.starts()), ("three", ["one", "three"]))

    def test_another_program_at_the_address(self):
        self.version("one"), self.call("run")
        self.lose(), self.until(lambda: self.page() is None)
        other = subprocess.Popen([sys.executable, "-I", self.top / "serve.py", self.notes, str(self.port)])
        self.addCleanup(lambda: (other.kill(), other.wait()))
        self.until(self.page)
        self.assertIn("not sure which version runs: the app that the kit started is gone, and another program answers", self.call("status", code=3))
        self.assertIn("not sure", self.call("kick"))

    def test_he_can_always_restart_it(self):
        self.version("one"), self.call("run"), self.call("run")
        self.assertEqual((self.starts(), self.state()["word"]), (["one", "one"], "ok"))

    def test_status_says_when_main_is_newer(self):
        one = self.version("one")
        self.call("run")
        for name, act, want in (("only docs", lambda: self.commit(docs__a="x"), None), ("a commit", lambda: self.version("two"), "newer by 2 commits"),
                                ("two merges", lambda: [self.join(x) for x in "ab"], "newer by 2 merges"), ("a branch", lambda: self.git("switch", "-q", "-c", "side"), "newer by 2 merges")):
            with self.subTest(name):
                act()
                said, main = self.call("status"), self.git("rev-parse", "main")[:8]
                self.assertIn(f"app: ok {one[:8]}", said)
                self.assertIn(f"main is {want} ({main})", said) if want else self.assertNotIn("newer", said)

    def join(self, name):
        self.git("switch", "-q", "-c", name), self.commit(**{f"src__{name}": "x"}), self.git("switch", "-q", "main"), self.git("merge", "-q", "--no-ff", "-m", "x", name)

    def test_a_version_that_did_not_start_is_not_tried_again(self):
        count = f"open(r'{self.notes / 'tries'}', 'a').write('x'); raise SystemExit(1)"
        self.say(up=f'{PY} -c "{count}"')
        self.assertIn("restarts in the background", self.call("kick"))
        self.until(lambda: self.state().get("word") == "fail" and not follow.held(self.place))
        for _ in range(3):
            self.assertIn("did not start, or not for long, so it is not tried again", self.call("kick"))
        self.merged(code=1)  # two that asked in the same moment
        self.assertEqual(self.note("tries"), "x")
        self.call("run", code=1)
        self.assertEqual(self.note("tries"), "xx")
        self.commit(a="newer"), self.call("kick")
        self.until(lambda: self.note("tries") == "xxx" and not follow.held(self.place))

    def test_settings_that_no_commit_holds(self):
        """In a real project they lie in the hidden folder, so git names no change of them; it counts all the same."""
        self.version("one"), self.merged()
        for name, up, starts, word in (("as they were", self.stays, 1, "skip"), ("another way to start", f"{self.stays} ", 2, "ok"), ("one that fails", f'{PY} -c "raise SystemExit(1)"', 2, "fail"),
                                       ("the same, not tried again", f'{PY} -c "raise SystemExit(1)"', 2, "fail"), ("mended", self.stays, 3, "ok")):
            with self.subTest(name):
                self.put(".kit/app.json", json.dumps({"follows": True, "url": f"http://127.0.0.1:{self.port}", "answers": "/health", "up": up}))
                self.merged(code=int(word == "fail"))
                self.assertEqual((len(self.starts()), self.state()["word"]), (starts, word))

    def test_the_app_tells_its_own_version(self):
        conf = {"up": self.stays, "version": "/commit"}
        self.say(**conf), self.commit(src__a="x")
        one = self.version("one")
        self.merged()
        self.assertIn(f"app: ok {one[:8]}", self.call("status"))
        with self.subTest("it is another than the kit thinks"):
            old = self.git("rev-parse", "HEAD~3")
            (self.notes / "says").write_text(old[:10])
            self.assertRegex(self.call("status"), rf"app: ok {old[:8]} .*main is newer by 3 commits \({one[:8]}\)")
        for says, code, want in (("deadbeefdeadbeef", 3, "/commit names no commit of this project"), ("500", 3, "/commit answered 500, not 200"),
                                 ("drip", 3, "/commit names no commit"), (f"v1.0-3-g{one[:7]}", 0, f"app: ok {one[:8]}")):
            with self.subTest(says):
                (self.notes / "says").write_text(says)
                t0 = time.monotonic()
                self.assertIn(want, self.call("status", code=code))
                self.assertLess(time.monotonic() - t0, 15)
        with self.subTest("the new one does not come"):
            (self.notes / "says").write_text(old), self.say(**{**conf, "up": self.ends})
            follow.stop(self.state()["pid"], self.state()["born"])
            limit, follow.ANSWER_S = follow.ANSWER_S, 2
            self.addCleanup(setattr, follow, "ANSWER_S", limit)
            follow.mark(self.place)
            self.assertEqual(follow.run(self.place), 1)
            self.assertIn(f"/commit names {old[:8]}, not {self.git('rev-parse', 'HEAD')[:8]}", self.state()["why"])
            self.assertIn(f"the app says that it runs {old[:8]}", follow.status(self.place)[0])

    def limits(self, **limits):
        for name, seconds in limits.items():
            self.addCleanup(setattr, follow, name, getattr(follow, name))
            setattr(follow, name, seconds)

    def run_here(self, how="run"):
        follow.mark(self.place, how)
        return follow.run(self.place), *follow.status(self.place)

    def test_a_wrong_answer_at_version_ends_no_healthy_app(self):
        """What it says is known after a minute, not after twenty; the app goes on, and the word names the key."""
        old = self.git("rev-parse", "HEAD")
        self.say(up=self.stays, version="/commit"), self.limits(ANSWER_S=2, LIMIT_S=30)
        for says, code, want in (("unknown", 3, "not sure which version runs: .*/commit names no commit of this project"), (old, 1, f"FAILED .*`up` stays, but in 2 s .*/commit names {old[:8]}, not")):
            with self.subTest(says):
                (self.notes / "says").write_text(says)
                head = self.version(f"v-{code}")
                got, line, exit_ = self.run_here()
                self.assertRegex(line, want), self.assertEqual((got, exit_, self.page()), (int(code == 1), code, f"v-{code}"))
                self.assertIsNotNone(follow.born(self.state()["pid"]))
                starts = self.starts()
                self.assertIn("nothing restarts for", self.call("kick"))
                self.limits(STAYS_S=1)
                if code == 3:
                    self.assertEqual((follow.publish(self.place, head)[0], self.starts()), (3, starts))
                else:  # it needed longer, and is right now
                    (self.notes / "says").write_text(head)
                    self.assertIn(f"app: ok {head[:8]}", self.call("status"))
                    for _ in range(2):
                        self.assertEqual((follow.publish(self.place, head), self.starts()), ((0, ""), starts))
        with self.subTest("it answers just before the limit"):
            real = follow.arrived

            def late(*a):
                said = real(*a)
                follow.LIMIT_S = 30 if said[0] == "away" else 0
                return said
            (self.notes / "says").write_text("unknown")
            with mock.patch.object(follow, "arrived", late):
                self.assertEqual(self.run_here()[::2], (0, 3))
            self.assertIsNotNone(self.page())
        with self.subTest("the page itself is wrong: the limit names what it said before the end"):
            (self.notes / "says").unlink(), self.say(up=self.stays, answers="/no"), self.limits(LIMIT_S=3)
            self.assertEqual(self.run_here()[0], 1)
            self.assertIn("/no did not answer 200 (it said 404)", self.state()["why"])
        with self.subTest("an `up` that stays, builds for longer than ANSWER_S and replaces the app: seen by its version"):
            self.say(up=self.ends, version="/commit"), self.limits(LIMIT_S=30), self.version("one"), self.run_here()
            self.put("attached.py", "import time; time.sleep(4)\n" + REPLACE.replace("subprocess.Popen(", "subprocess.call(")), self.say(up=f'{PY} attached.py "{self.notes}" {self.port}', version="/commit")
            two = self.version("two")
            got, line, _ = self.run_here()
            self.assertEqual((got, line.startswith(f"app: ok {two[:8]}"), self.page()), (0, True, "two"))
        with self.subTest("a publish of texts only: no restart is due, so the app rightly names the state before"):
            starts = self.starts()
            self.assertEqual((follow.publish(self.place, self.commit(docs__b="x")), self.starts()), ((0, ""), starts))
        with self.subTest("a publish of what the app does not hold, and of an app that went down just now"):
            self.git("switch", "-q", "-c", "side"), (three := self.version("three")), self.git("switch", "-q", "main")
            self.assertRegex(str(follow.publish(self.place, three)), rf"^\(1, .the app runs {two[:8]}, which does not hold {three[:8]}")
            with mock.patch.object(follow, "look", lambda *a: ("down", two, "")):
                self.assertEqual(follow.publish(self.place, two)[0], 1)
        with self.subTest("a restart for texts only, and the app goes on naming the state before"):
            (self.notes / "says").write_text(two)
            got, line, exit_ = self.run_here()
            self.assertEqual((got, exit_, line.startswith(f"app: ok {two[:8]}")), (0, 0, True), line)

    def test_a_publish_looks_on_while_up_works(self):
        """The page is there, and 3 s later `docker compose up --wait` says that the api never got well."""
        self.put("late.py", REPLACE + "time.sleep(4)\nsys.exit('the api is not healthy')\n")
        self.say(up=f'{PY} late.py "{self.notes}" {self.port}')
        code, why = follow.publish(self.place, self.version("one"))
        self.assertEqual(code, 1), self.assertIn("the api is not healthy", why)

    def test_a_revert_after_a_start_that_failed_halfway(self):
        """`up` had put the new page there, so the state before has to be started again, though none of its files changed."""
        self.put("half.py", REPLACE + "time.sleep(1)\nif (here / 'src/half').exists(): sys.exit('the api is not healthy')\n")
        self.say(up=f'{PY} half.py "{self.notes}" {self.port}'), self.version("one"), self.call("run")
        self.commit(**{"src__version.txt": "two", "src__half": "x"}), self.merged(code=1)
        self.assertEqual(self.page(), "two")
        self.git("revert", "--no-edit", "HEAD"), self.merged()
        self.assertEqual((self.page(), self.starts()), ("one", ["one", "two", "one"]))
        self.assertIn("app: ok", self.call("status"))

    def test_what_was_started_is_not_what_was_seen(self):
        """Without `version` an old app that comes back looks like the new one, so the word says how the kit knows."""
        unseen = "the app does not tell its version, so this is what was started, not what was seen"
        self.say(up=self.ends), self.version("one"), self.call("run")
        (self.notes / "old.py").write_text(SERVE.replace('(here / "src/version.txt").read_text()', '"one"').replace('here / "src', 'here / "no'))
        self.put("back.py", REPLACE.replace('str(here / "serve.py")', 'str(notes / "old.py")')), self.say(up=f'{PY} back.py "{self.notes}" {self.port}')
        two = self.version("two")
        self.merged()
        self.assertEqual(self.page(), "one")
        self.assertRegex(self.call("status"), f"^app: ok {two[:8]} .*{unseen}")
        self.assertEqual(follow.publish(self.place, two), (0, unseen))
        self.say(up=self.ends, version="/commit"), self.call("run")
        self.assertNotIn(unseen, self.call("status"))

    def test_a_file_that_somebody_holds(self):
        """A log that cannot be written stops no app, and an end file that is read right now no restart."""
        self.put("loud.py", SERVE.replace("def do_GET(self):", "def do_GET(self):\n        print('x' * 3000, flush=True)"))
        self.say(up=f'{PY} loud.py "{self.notes}" {self.port}')
        self.place.log.mkdir(parents=True), self.call("run")
        self.assertEqual({self.page() for _ in range(50)}, {"one"})
        self.place.ended.write_text("{}")
        held = open(self.place.ended, "rb")
        threading.Timer(5, held.close).start()
        self.assertEqual(self.run_here()[0], 0)

    def test_the_old_one_goes_in_the_middle_of_a_question(self):
        """Then the question, too, has to see that nobody is there, or a good restart would be "not sure"."""
        self.say(up=self.ends), self.version("one"), self.call("run")
        real, away = (running.taken, running._get), []

        def ask(*a):
            said = real[1](*a)
            away.extend([1] * (said[0] is None))
            return said
        with mock.patch.object(running, "_get", ask), mock.patch.object(running, "taken", lambda conf: not away or real[0](conf)), \
                mock.patch.object(follow, "taken", lambda conf: not away or real[0](conf)):
            self.assertEqual(self.run_here()[::2], (0, 0))

    def test_a_run_waits_for_the_one_that_took_its_mark(self):
        self.version("one")
        with follow._locked(self.place, 0):
            self.limits(LIMIT_S=0.1)
            self.assertEqual((follow.run(self.place, wait=True), follow.run(self.place)), (3, 0))

    def test_the_log_of_an_app_that_stays_has_a_limit(self):
        self.put("loud.py", "import sys\nfor n in range(20000): print(n, 'x' * 40)\nsys.stdout.flush()\n" + SERVE)
        self.say(up=f'{PY} loud.py "{self.notes}" {self.port}')
        for _ in range(2):  # the second time an old one still writes there
            self.call("run")
            said = self.place.log.read_bytes()
            self.assertLess(len(said), 256 * 1024 + 1)
            self.assertIn(b"19999 x", said), self.assertNotIn(b"\0", said)
        self.assertEqual(sorted(x.name for x in self.out.iterdir() if x.name.endswith(".log")), ["app.log", "up.log"])

    def test_a_machine_that_sleeps(self):
        """Half an hour asleep is no time that `up` took."""
        clock = iter([0, 5, 1805, 1810])
        with mock.patch.object(follow.time, "monotonic", lambda: next(clock)):
            spent = follow.awake()
            self.assertEqual([spent() for _ in range(3)], [5, 35, 40])

    def test_stop_command(self):
        """`down` goes first, so an app that runs on by itself makes room for an `up` that stays."""
        self.say(up=self.ends), self.version("one"), self.call("run")
        pid = int(self.note("pid"))
        self.say(up=self.stays, down=f"{PY} -c \"import os; os.kill({pid}, 15)\"")
        self.version("two"), self.call("run")
        self.assertEqual((self.page(), follow.born(pid)), ("two", None))

    def test_a_run_that_was_killed_holds_nothing_up(self):
        (self.notes / "slow").touch()
        self.version("one")
        follow.mark(self.place)
        run = subprocess.Popen([sys.executable, "-I", follow.__file__, "run", "--top", self.top, "--settings", self.top / ".kit/app.json", "--out", self.out])
        self.until(self.starts)
        run.kill(), run.wait()
        half = self.state()["pid"]
        self.assertIsNotNone(follow.born(half))
        (self.notes / "slow").unlink(), self.call("run")
        self.assertEqual((self.page(), follow.born(half), self.state()["word"]), ("one", None, "ok"))

    def test_what_runs_after(self):
        """`after` each time that did not fail; what the caller gives only when the app is new."""
        note = lambda name: f"{PY} -c \"open(r'{self.notes / name}', 'a').write('x'); print('the side program runs')\""
        then = ("--then", json.dumps([sys.executable, "-I", "-c", f"open(r'{self.notes / 'then'}', 'a').write('x')"]))
        self.say(up=self.stays, after=note("after"))
        count = lambda: (len(self.note("after")), len(self.note("then")))
        for name, act, want in (("new", lambda: self.version("one"), (1, 1)), ("the same", lambda: None, (2, 1)), ("docs", lambda: self.commit(docs__a="x"), (3, 1)),
                                ("failed", lambda: self.commit(src__broken="x"), (3, 1)),
                                ("a branch", lambda: (self.git("switch", "-q", "-c", "side"), self.commit(src__broken=None)), (3, 1))):
            with self.subTest(name):
                act(), self.merged(*then, code=name == "failed")
                self.until(lambda: count() >= want, 10)
                self.assertEqual(count(), want)
        self.assertIn("after: the side program runs", (self.out / "app.log").read_text(encoding="utf-8"))
        self.git("switch", "-q", "main"), self.commit(src__broken=None), self.say(up=self.stays, after=f"{PY} -c \"raise SystemExit('no such')\"")
        self.call("run")  # it never turns the word
        self.assertEqual(self.state()["word"], "ok")
        self.assertIn("after: ended with 1: no such", (self.out / "app.log").read_text(encoding="utf-8"))

    def test_off_and_this_machine_s_own_word(self):
        here = self.out / "here.json"
        for project, machine, said in ((False, None, "does not follow"), (True, False, "does not follow"), (False, True, "restarts")):
            with self.subTest(project=project, machine=machine):
                self.say(up=self.stays, follows=project)
                here.parent.mkdir(parents=True, exist_ok=True)
                here.write_text("{}" if machine is None else json.dumps({"follows": machine}), encoding="utf-8")
                self.assertIn(said, self.call("kick"))
                self.assertEqual("restarts" in said, self.place.pending.exists() or bool(self.starts()) or follow.held(self.place))
        self.until(lambda: self.state().get("word") == "ok" and not follow.held(self.place))
        (self.top / ".kit/app.json").unlink(), here.unlink()
        for name in ("kick", "run", "status"):
            self.assertIn("no `up` in .kit/app.json", self.call(name))
        self.put(".kit/app.json", json.dumps({"follows": True, "second": {"up": "x"}}))  # only the second copy
        self.assertIn("no `up` in .kit/app.json", self.call("kick"))

    def test_an_app_with_no_address(self):
        stays, limit = f"{PY} -c \"import time; time.sleep(60)\"", follow.STAYS_S
        self.addCleanup(setattr, follow, "STAYS_S", limit)
        for name, up, word, said in (("ends", f"{PY} -c pass", "ok", "ok"), ("fails", f"{PY} -c \"raise SystemExit(3)\"", "fail", "ended with 3"), ("stays", stays, "ok", "ok"),
                                     ("the same", stays, "skip", "runs this state already")):
            with self.subTest(name):
                follow.STAYS_S = 1 if up == stays else 60
                self.put(".kit/app.json", json.dumps({"up": up, "follows": True}))
                if name != "the same":
                    self.commit()
                follow.mark(self.place)
                self.assertEqual((follow.run(self.place), self.state()["word"]), (int(word == "fail"), word))
                self.assertIn(said, follow.status(self.place)[0])
        self.lose()
        self.assertIn("it does not run now", follow.status(self.place)[0])
        self.assertIn("restarts in the background", self.call("kick"))
        self.until(lambda: not self.place.pending.exists() and not follow.held(self.place))

    def test_settings_that_cannot_be(self):
        url = "http://127.0.0.1:3000"
        for conf, said in (({"up": ["x"], "url": url}, '"up"'), ({"up": "x", "url": url, "idle": "docs/"}, '"idle"'),
                           ({"up": "x", "url": "127.0.0.1:3000"}, '"url"'), ({"up": "x", "url": url + "/shop"}, '"url"'), ({"up": "x", "url": "http://127.0.0.1:x"}, '"url"'),
                           ({"up": "x", "url": url, "answers": "health"}, '"answers"'), ({"up": "x", "url": url, "follows": "yes"}, '"follows"'), ({"walk_holds": "yes"}, '"walk_holds"'),
                           ({"up": "x", "url": url, "version": "commit"}, '"version"'), ({"up": "x", "version": "/commit"}, '"version"'), ([], "object"), (None, "JSON")):
            with self.subTest(conf=conf):
                self.put(".kit/app.json", "{" if conf is None else json.dumps(conf))
                for name in ("kick", "run", "status"):
                    self.assertRegex(self.call(name, code=1), rf"gate: .*app\.json.*{said}.*; fix: ")
        for wrong in ("http://127.0.0.1:3000/x?token=Zebr1aGnu4", "http://shop:%s@127.0.0.1:3000/x" % "Zebr1aGnu4", "Zebr1aGnu4" * 500):
            with self.subTest(wrong[:40]):  # what stands there may be a key, and goes into a chat
                self.put(".kit/app.json", json.dumps({"up": "x", "url": wrong}))
                self.assertNotIn("Zebr", self.call("status", code=1))
        self.assertEqual(self.starts(), [])

    def test_may_a_merge_go_without_the_walk(self):
        """`walk_holds`: read and checked here, obeyed by the merge. One machine cannot switch it off."""
        self.assertFalse(follow.walk_holds(self.place))
        for conf, here, want in (({"walk_holds": True}, None, True), ({"walk_holds": True}, {"walk_holds": False}, True), ({"walk_holds": False}, {"walk_holds": True}, False), ({}, None, False)):
            with self.subTest(conf=conf, here=here):
                self.put(".kit/app.json", json.dumps(conf)), self.put(".work/app/here.json", json.dumps(here or {}))
                self.assertIs(follow.walk_holds(self.place), want)
        (self.top / ".kit/app.json").unlink()
        self.assertIs(follow.walk_holds(self.place), False)

    def test_which_files_never_change_the_app(self):
        some, ours = ["docs/a.md", "tools/kit/kit.py", ".kit/ci.json", ".opencode/agents/x.md", "src/read.md"], [*follow.IDLE]
        for patterns, changed, want in ((ours, some, True), (ours, [*some, "src/a.py"], False), (ours, [], False), (ours, ["docs2/a.py"], False),
                                        (["web/VERSION", "tests/**"], ["web/VERSION", "tests/a/b.py"], True),
                                        (["web/VERSION"], ["web/VERSIONS"], False), ([], ["a.md"], False),
                                        (["web/[id]/*.txt"], ["web/[id]/a.txt"], True), (["web/[id]/*.txt"], ["web/i/a.txt"], False)):
            with self.subTest(patterns=patterns, changed=changed):
                self.assertEqual(follow.idle(changed, patterns), want)

    def test_no_port_of_anybody_s_app(self):
        """Tests ask the system for a free one; a fixed number is the port of an app that somebody has open."""
        for path in (CORE / "app").rglob("*.py"):
            self.assertEqual(re.findall(r"(?<![\w.])[4-9]\d{3}(?![\w.])", path.read_text(encoding="utf-8")), [], path.name)

    def test_kit_app(self):
        """The kit's own command, from a job's checkout: the app of the one that has `main`, its files in the shared `.work/`."""
        self.version("one")
        self.git("worktree", "add", "-q", "-b", "job", str(self.dir / "job"))
        call = "import sys; sys.path.insert(0, sys.argv.pop(1)); from app import cli; import common\n" \
               "try: sys.exit(cli.main(sys.argv[1:]))\nexcept common.Refused as e: print(e); sys.exit(e.code)"

        def kit(*a, code=0):
            done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", call, str(CORE), "app", *a], cwd=self.dir / "job", capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, code, done.stdout + done.stderr)
            return done.stdout
        self.assertIn("kit app", kit("--help"))
        self.assertIn("fix: kit app kick", kit("what", code=2))
        self.assertIn("app: ok", kit("run"))
        self.assertEqual((self.page(), "app: ok" in kit("status")), ("one", True))


if __name__ == "__main__":
    unittest.main()
