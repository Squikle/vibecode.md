"""`kit preview`: how jobs are merged into one commit, by a table; then the commands as they are run, with a small real app in a scratch project
whose jobs are real branches in real folders. Its copies lie in a folder of its own."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

CORE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CORE))
import common  # noqa: E402
import selftest  # noqa: E402
from preview import preview  # noqa: E402
import walk_copy  # noqa: E402

ALONE = {"creationflags": 0x08000200} if walk_copy.WIN else {"start_new_session": True}
PY = f'"{sys.executable}" -I'
# The app: its page is all that is in `pages/`, then what is in the linked folder. It notes each start. `slow` and `broken` say how it starts.
SERVE = selftest.ENDS + """import http.server, os, sys, time
from pathlib import Path
notes, port, data = Path(sys.argv[1]), int(sys.argv[2]), Path(sys.argv[3])
open(notes / "seen", "a").write(f"{port} up\\n")
if Path("broken").exists(): sys.exit("cannot read the prices")
if Path("later").exists() and not (notes / "free").exists(): sys.exit(75)
if Path("slow").exists(): time.sleep(600)
(data / "pid").write_text(str(os.getpid()))
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200); self.end_headers()
        self.wfile.write("".join(p.read_text() for p in [*sorted(Path("pages").glob("*.txt")), *Path("modules").glob("*.txt")]).encode())
    def log_message(self, *a): pass
class S(http.server.ThreadingHTTPServer): allow_reuse_address = sys.platform != "win32"
S(("127.0.0.1", port), H).serve_forever()
"""
# An `up` that ends, and the `down` for it: as `docker compose` does it. `stuck`: its engine does not answer.
AWAY = selftest.END + """import os, signal, subprocess, sys
from pathlib import Path
if sys.argv[1] == "down":
    if (Path(sys.argv[2]) / "stuck").exists(): sys.exit("the engine does not answer")
    try: end(Path(sys.argv[4]) / "pid")
    except OSError: pass
else:
    new = {"creationflags": 0x08000200} if sys.platform == "win32" else {"start_new_session": True}
    subprocess.Popen([sys.executable, "-I", "serve.py", *sys.argv[2:]], stdin=-3, stdout=-3, stderr=-3, **new)
"""

# The scratch project's own `kit`: the commands of this copy, which `kit.py` would leave to the main checkout's.
KIT = f"""import sys
sys.path.insert(0, {str(CORE)!r})
import kit
kit.main_copy = lambda: None
if __name__ == "__main__": sys.exit(kit.main(sys.argv[1:]))
"""
KIT_AT = CORE.relative_to(common.root(CORE)).as_posix() + "/kit.py"


def page(url):
    with walk_copy.urllib.request.urlopen(url, timeout=5) as got:
        return got.read().decode()


def free_port():
    return selftest.free_port(walk_copy.taken)


class Project(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.top, self.notes, self.temp = (self.dir / x for x in ("my shop", "notes", "temp"))
        self.addCleanup(walk_copy.remove, self.dir)
        self.notes.mkdir(), self.temp.mkdir(), self.top.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit(None, {".gitignore": ".work/\nmodules/\n", "pages/base.txt": "3 apples\n", "docs/list.md": "one\n", "old.txt": "old\n"})

    def git(self, *a, at=None):
        done = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=at or self.top, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, job, files, home=None):
        """A commit in the job's folder, which is made at the first one; None: on main, of the repository `home` or the project's."""
        at = self.dir / "lanes" / job if job else home or self.top
        if not at.exists():
            self.git("worktree", "add", "-q", "-b", job, str(at))
        if job and not files:
            return self.git("rev-parse", "HEAD", at=at)
        for name, text in files.items():
            if text is None:
                (at / name).unlink()
                continue
            (at / name).parent.mkdir(parents=True, exist_ok=True)
            (at / name).write_bytes(text.encode())
        self.git("add", "-A", at=at), self.git("commit", "-q", "--allow-empty", "-m", "x", at=at)
        return self.git("rev-parse", "HEAD", at=at)


class Merging(Project):
    def test_jobs_become_one_commit_and_a_clash_is_named(self):
        """Each row: the jobs with their files; what is in; {who was left out: (what it met, the files)}; what the page's files say then."""
        big = "".join(f"{n}\n" for n in range(30))
        self.commit(None, {"big.txt": big})
        rows = [
            ("two that fit", {"a": {"a.txt": "a"}, "b": {"b.txt": "b"}}, "ab", {}, {"a.txt": "a", "b.txt": "b"}),
            ("the later one goes", {"a": {"pages/base.txt": "4 pears\n"}, "b": {"pages/base.txt": "5 plums\n"}, "c": {"c.txt": "c"}}, "ac", {"b": ("a", ["pages/base.txt"])}, {"pages/base.txt": "4 pears", "c.txt": "c"}),
            ("one deletes what the other changes", {"a": {"old.txt": None}, "b": {"old.txt": "new\n"}}, "a", {"b": ("a", ["old.txt"])}, {"old.txt": None}),
            ("two places of one file", {"a": {"big.txt": "first\n" + big}, "b": {"big.txt": big + "last\n"}}, "ab", {}, {"big.txt": "first\n" + big + "last"}),
            ("a clash in texts alone", {"a": {"docs/list.md": "two\n"}, "b": {"docs/list.md": "three\n", "b.txt": "b"}}, "ab", {}, {"docs/list.md": "two", "b.txt": "b"}),
            ("a deleted text", {"a": {"docs/list.md": None}, "b": {"docs/list.md": "three\n", "b.txt": "b"}}, "ab", {}, {"docs/list.md": None, "b.txt": "b"}),
            ("a text and more", {"a": {"docs/list.md": "two\n", "x.txt": "1\n"}, "b": {"docs/list.md": "three\n", "x.txt": "2\n"}}, "a", {"b": ("a", ["x.txt"])}, {"x.txt": "1"}),
            ("nothing new", {"a": {}, "b": {"b.txt": "b"}}, "b", {"a": (None, [])}, {"b.txt": "b"}),
        ]
        main = self.git("rev-parse", "main")
        for n, (what, jobs, in_, left, files) in enumerate(rows):
            with self.subTest(what):
                open_ = [{"id": k, "commit": self.commit(f"{k}{n}", x) if x else main} for k, x in jobs.items()]
                got = preview.compose(self.top, main, open_, ["docs/", "*.md"])
                self.assertEqual("".join(x["id"] for x in got["in"]), in_)
                self.assertEqual({x["id"]: (x.get("met"), x["files"]) for x in got["left_out"]}, left)
                for name, text in files.items():
                    code, said = preview.git(self.top, "show", f"{got['commit']}:{name}", ok=(0, 128))
                    self.assertEqual(None if code else said, text, name)
                self.assertEqual(preview.compose(self.top, main, open_, ["docs/", "*.md"])["commit"], got["commit"])
        self.commit(None, {"pages/base.txt": "9 figs\n"})  # main went on: that is what the job meets
        met = preview.compose(self.top, self.git("rev-parse", "main"), [{"id": "a", "commit": self.git("rev-parse", "a1")}])["left_out"]
        self.assertEqual([(x["met"], x["files"]) for x in met], [("main", ["pages/base.txt"])])
        lone = self.git("commit-tree", "main^{tree}", "-m", "no commit in common")
        got = preview.compose(self.top, main, [{"id": "lone", "commit": lone}, {"id": "b", "commit": self.git("rev-parse", "b0")}])
        self.assertEqual(([x["id"] for x in got["in"]], [x["id"] for x in got["left_out"]]), (["b"], ["lone"]))
        self.assertEqual(self.git("status", "--porcelain"), "")


class Opened(Project):
    def setUp(self):
        super().setUp()
        self.own, self.port, self.pids = free_port(), free_port(), []
        self.copies = self.temp / f"kit-app{getattr(os, 'getuid', str)()}" / "copies"
        self.home = self.top  # where the kit lies
        self.out = self.home / ".work" / "preview"
        self.stays = {"up": f'{PY} serve.py "{self.notes}" {{port}} {{work}}', "port": self.port}
        self.ends = {**{x: f'{PY} away.py {x} "{self.notes}" {{port}} {{work}}' for x in ("up", "down")}, "port": self.port}
        (self.top / "modules").mkdir()
        (self.top / "modules" / "one.txt").write_text("linked\n")
        self.app(self.stays)
        self.addCleanup(self.clear)

    def clear(self):
        for proc in self.pids:
            walk_copy.stop(proc.pid, walk_copy.born(proc.pid))
            proc.wait()
        said = self.kit("off")
        self.assertEqual(said.returncode, 0, said.stdout + said.stderr)

    def app(self, second):
        self.commit(None, {"serve.py": SERVE, "away.py": AWAY})
        self.commit(None, {KIT_AT: KIT, ".kit/kit.json": '{"links": ["modules"]}', ".kit/app.json": json.dumps({"url": f"http://127.0.0.1:{self.own}", "second": second})}, self.home)

    def job(self, name, files, **more):
        self.commit(name, files)
        at = self.home / ".work" / name / "batch.json"
        new = not at.exists()
        rec = {"id": name, "kind": "build", "plan": None, "title": name, "branch": name, "base": self.git("rev-parse", "main"), "tree": (self.dir / "lanes" / name).as_posix(), "touch": [f"{name}/"], "at": f"2026-01-01T20:00:{ord(name) - 97:02}", **more}
        walk_copy.write(at, rec) if new or more else None

    def three(self):
        """Two that fit, and one that does not."""
        self.job("a", {"pages/a.txt": "a pear\n", "pages/base.txt": "4 apples\n"})
        self.job("b", {"pages/b.txt": "b plum\n"})
        self.job("c", {"pages/c.txt": "c fig\n", "pages/base.txt": "5 apples\n"})

    def begin(self, *more):
        env = {**os.environ, **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(self.temp))}
        return subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(self.home / KIT_AT), "preview", *more], cwd=self.top, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")

    def kit(self, *more):
        proc = self.begin(*more)
        out, err = proc.communicate(timeout=240)
        return subprocess.CompletedProcess(more, proc.returncode, out, err)

    def ask(self, *more, code=0):
        said = self.kit(*more, "--json")
        self.assertEqual(said.returncode, code, said.stdout + said.stderr)
        return json.loads(said.stdout)

    def until(self, state, code=0, **has):
        end = time.monotonic() + 300  # a busy machine needs over 90 s for three starts: the keeper goes behind all else
        while True:
            said = self.kit("status", "--json")
            self.assertTrue(said.stdout.strip(), f"status gave no state, exit {said.returncode}:\n{said.stderr}\n{self.logs()}")
            got = json.loads(said.stdout)
            if got["state"] == state and all(got.get(k) == v for k, v in has.items()):
                return got
            self.assertLess(time.monotonic(), end, f"{got}\n{self.logs()}")
            time.sleep(0.3)

    def logs(self):
        def tail(path):
            try:
                return path.read_text(errors="replace")[-1500:]
            except OSError as e:  # the keeper deletes the oldest one at any time, and a read in that moment may be refused
                return f"not read: {e}"
        return "\n".join(f"{p.name}: {tail(p)}" for p in (self.out / "logs").glob("*"))

    def ups(self):
        """The ports that a start was tried at."""
        return [int(x.split()[0]) for x in (self.notes / "seen").read_text().splitlines()] if (self.notes / "seen").exists() else []

    def nothing_left(self):
        for port in {*self.ups()} - {self.own}:
            self.assertTrue(walk_copy.until(lambda: not walk_copy.taken(port), 60), port)  # noqa: B023 - asked at once
        there = lambda: [p.name for p in self.copies.glob("*") if p.is_dir()]
        self.assertTrue(walk_copy.until(lambda: not there(), 10), there())
        self.assertEqual((self.top / "modules" / "one.txt").read_text(), "linked\n")

    def kill(self):
        """Ends the keeper and all it started, as a crash or a shutdown does."""
        pid = walk_copy.read(self.out / "state.json")["keeper"]
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True) if walk_copy.WIN else os.kill(pid, 9)

    def test_open_work_together_then_one_alone_beside_the_owners_app(self):
        self.app(self.ends)
        (self.notes / "his").mkdir()
        self.pids.append(subprocess.Popen([sys.executable, "-I", "serve.py", str(self.notes), str(self.own), str(self.notes / "his")], cwd=self.top, **ALONE))
        self.assertTrue(walk_copy.until(lambda: (self.notes / "his" / "pid").exists() and walk_copy.taken(self.own), 20))
        self.three()
        refs, his = self.git("for-each-ref"), sorted((p.name, p.read_text()) for p in (self.notes / "his").iterdir())
        began = time.monotonic()
        first = self.ask("on")
        self.assertEqual((first["state"], first.get("url")), ("starting", None))
        self.assertLess(time.monotonic() - began, 30)
        got = self.until("on")
        self.assertEqual([x["id"] for x in got["in"]], ["a", "b"])
        self.assertEqual([(x["id"], x["met"], x["files"]) for x in got["left_out"]], [("c", "a", ["pages/base.txt"])])
        self.assertEqual(page(got["url"]), "a pear\nb plum\n4 apples\nlinked\n")
        said = self.kit("status").stdout
        for words in (f"on: all open work at {got['url']}", "in: a, b", "left out: c: it does not fit with a: pages/base.txt", "ends by itself at"):
            self.assertIn(words, said)
        self.ask("on")  # on a busy machine it may say "starting" first
        again = self.until("on")
        self.assertEqual((again["state"], again["url"], again["commit"]), ("on", got["url"], got["commit"]))
        self.assertEqual(len(self.ups()), 2)  # the owner's, and one copy

        self.job("b", {"pages/b.txt": "b cherry\n"})
        self.assertEqual(self.ask("status")["newer"], ["b"])
        self.ask("on")
        new = self.until("on", newer=[])
        self.assertIn("b cherry", page(new["url"]))
        self.assertFalse(walk_copy.taken(int(got["url"].rsplit(":", 1)[1])))

        self.ask("c")
        alone = self.until("on", job="c")
        self.assertEqual(page(alone["url"]), "5 apples\nc fig\nlinked\n")

        self.assertEqual(page(f"http://127.0.0.1:{self.own}"), "3 apples\nlinked\n")
        self.assertEqual((self.git("for-each-ref"), sorted((p.name, p.read_text()) for p in (self.notes / "his").iterdir()), self.git("status", "--porcelain")), (self.git("for-each-ref"), his, ""))
        self.assertEqual({x.split()[-1] for x in self.git("for-each-ref").splitlines()}, {x.split()[-1] for x in refs.splitlines()})
        self.assertIn("off, nothing of it runs", self.kit("off").stdout)
        self.nothing_left()
        self.assertIsNone(self.pids[0].poll())
        self.assertEqual(self.ask("status"), {"state": "off"})

    def test_the_kit_lies_in_the_hidden_folder(self):
        """A repository of its own: the app and the jobs are not in it, and a job on the kit itself is no work on the app."""
        self.commit(None, {KIT_AT: None, ".kit/kit.json": None, ".kit/app.json": None})
        (self.top / ".git/info/exclude").write_text(f"/{common.HIDDEN}/\n", encoding="utf-8")
        self.home = self.top / common.HIDDEN
        self.git("init", "-q", "-b", "main", str(self.home))
        self.out = self.home / ".work" / "preview"
        self.commit(None, {".gitignore": "/.work/\n"}, self.home)
        self.app(self.stays)
        self.job("a", {"pages/a.txt": "a pear\n", ".kit/app.json": '{"second": "of a stranger"}'})
        own = self.dir / "lanes" / "k"
        self.git("worktree", "add", "-q", "-b", "k", str(own), at=self.home), self.git("commit", "-q", "--allow-empty", "-m", "x", at=own)
        walk_copy.write(self.home / ".work/k/batch.json", {**walk_copy.read(self.home / ".work/a/batch.json"), "id": "k", "of": "vibecode", "branch": "k", "base": self.git("rev-parse", "main", at=self.home), "tree": own.as_posix()})
        for what in ("on", "a"):
            self.ask(what)
            got = self.until("on", job=None if what == "on" else what)
            self.assertEqual((page(got["url"]), [x["id"] for x in got["in"]], got["left_out"]), ("a pear\n3 apples\nlinked\n", ["a"], []))
        self.assertIn("k changes vibecode", self.kit("k").stderr)
        self.ask("off")
        self.nothing_left()

    def test_a_job_the_app_does_not_start_with_is_left_out(self):
        self.job("a", {"pages/a.txt": "a pear\n"})
        self.job("b", {"broken": ""})
        self.job("c", {"pages/c.txt": "c fig\n"})  # the newest one is suspected first, and is not to blame
        self.ask("on")
        got = self.until("on")
        self.assertEqual(([x["id"] for x in got["in"]], [x["id"] for x in got["left_out"]]), (["a", "c"], ["b"]))
        self.assertEqual(len(self.ups()), 3)
        self.job("c", {"pages/c.txt": "c lime\n"})  # the next time nobody tries what is known not to start
        self.ask("on")
        got = self.until("on", newer=[])
        self.assertEqual((page(got["url"]), len(self.ups())), ("a pear\n3 apples\nc lime\nlinked\n", 4))
        self.assertIn("cannot read the prices", got["left_out"][0]["why"])
        self.ask("b")  # it alone: what is open stays, and it is said why
        self.assertTrue(walk_copy.until(lambda: "cannot read the prices" in self.ask("status").get("why", ""), 60), self.logs())
        self.assertEqual(self.ask("status")["url"], got["url"])
        self.ask("off")
        self.nothing_left()
        self.ask("b")
        self.assertIn("cannot read the prices", self.until("failed")["why"])
        self.assertEqual(self.kit("status").returncode, 1)
        self.nothing_left()

    def test_two_presses_at_once_give_one_copy(self):
        self.job("a", {"pages/a.txt": "a pear\n"})
        both = [self.begin("a", "--json") for _ in range(2)]
        said = [p.communicate(timeout=120) for p in both]
        self.assertEqual([p.returncode for p in both], [0, 0], said)
        self.until("on")
        time.sleep(3)  # a second keeper would have come up by now
        self.assertEqual((self.until("on")["state"], len(self.ups())), ("on", 1))
        off = self.begin("off")  # and a press on top of `off` counts: that one does not wait for what stays
        self.assertTrue(walk_copy.until(lambda: "off" in (walk_copy.read(self.out / "want.json") or {}), 30))
        self.ask("a")
        self.assertIn(off.wait(60), (0, 1))
        self.assertIn("opened it again" if off.returncode else "off", off.communicate()[0])
        self.until("on")

    def test_a_kill_leaves_nothing(self):
        self.job("a", {"pages/a.txt": "a pear\n"})
        for when in ("on", "starting"):
            with self.subTest(when):
                if when == "starting":
                    self.job("a", {"slow": ""})
                before = len(self.ups())
                self.ask("a")
                self.assertTrue(walk_copy.until(lambda: len(self.ups()) > before, 60), self.logs())  # noqa: B023
                self.until(when)
                self.kill()
                for port in set(self.ups()):
                    self.assertTrue(walk_copy.until(lambda: not walk_copy.taken(port), 60), port)  # noqa: B023
                got = self.ask("status")
                self.assertEqual(got["state"], "off")
                self.assertIn("before its end", got["why"])
                self.nothing_left()

    def test_a_restart_of_the_machine_leaves_nothing(self):
        """Then nothing of it runs any more, not even the process beside the copy: only its files are there."""
        for who in ("status", "a walk"):
            with self.subTest(who):
                home, copy = self.copies / "preview-0a1b2c3d", self.copies / "0a1b2c3d"
                for at in (home / "tree-1", copy / "data"):
                    at.mkdir(parents=True), (at / "x").write_text("x")
                walk_copy.write(copy / "copy.json", {"top": str(home / "tree-1"), "work": str(copy / "data"), "host": "127.0.0.1", "port": self.port, "port2": None, "answers": "/", "down": None,
                                                     "log": str(self.notes / "log"), "stays": False, "pids": [[4194000, "long ago"]]})
                walk_copy.write(self.out / "state.json", {"state": "on", "job": None, "url": f"http://127.0.0.1:{self.port}", "home": str(home)})
                if who == "status":
                    self.assertIn("restarted", self.ask("status")["why"])
                else:
                    os.utime(home, (1, 1))
                    self.assertEqual(walk_copy.tidy(self.copies), "")
                self.nothing_left()

    def test_what_did_not_go_is_tried_again_and_said(self):
        """Its `down` runs in the checkout, so that stays until the copy is gone."""
        self.app(self.ends)
        self.job("a", {"pages/a.txt": "a pear\n"})
        self.ask("a")
        self.until("on")
        (self.notes / "stuck").write_text("")
        for _ in range(2):
            self.assertIn("the engine does not answer", self.ask("off", code=1)["left"])
            self.assertIn("it did not go", self.kit("status").stdout)
        (self.notes / "stuck").unlink()
        self.assertEqual(self.ask("off"), {"state": "off"})
        self.nothing_left()

    def test_a_keeper_that_comes_up_after_off_ends_at_once(self):
        self.job("a", {"pages/a.txt": "a pear\n"})
        walk_copy.write(self.out / "want.json", {"job": "a", "n": "x", "until": time.time() + 999})
        walk_copy.write(self.out / "state.json", {"state": "starting", "job": "a", "spawned": time.time() - preview.SPAWN_S - 1})
        self.ask("off")
        self.assertEqual((self.kit("--keep").returncode, self.ups()), (0, []))
        self.nothing_left()

    def test_it_keeps_away_from_the_owners_port_whatever_the_job_says(self):
        self.job("a", {".kit/app.json": json.dumps({"url": "http://127.0.0.1:3999", "second": {**self.stays, "port": self.own}})})
        self.ask("a")
        self.assertNotEqual(self.until("on")["url"], f"http://127.0.0.1:{self.own}")

    def test_it_waits_while_the_project_says_not_now(self):
        self.job("a", {"later": ""})
        self.ask("a")
        self.assertIn("cannot start now", self.until("waiting")["why"])
        (self.notes / "free").write_text("")
        self.until("on")

    def test_it_ends_in_the_middle_of_a_start_and_by_itself(self):
        self.job("a", {"slow": ""})
        self.ask("a")
        self.assertTrue(walk_copy.until(self.ups, 60), self.logs())
        began = time.monotonic()
        self.ask("off")
        self.assertLess(time.monotonic() - began, 90)
        self.nothing_left()
        self.job("b", {"pages/b.txt": "b plum\n"})
        self.ask("b")
        self.until("on")
        walk_copy.write(self.out / "want.json", {**walk_copy.read(self.out / "want.json"), "until": time.time() - 1})
        self.assertIn("ended by itself", self.until("off")["why"])
        self.nothing_left()

    def test_what_cannot_be_opened_is_refused(self):
        self.job("a", {"pages/a.txt": "a pear\n"})
        self.job("e", {})
        self.job("m", {"m.txt": "m"}, tree=None)
        for said, code, words in (((), 2, "what to open"), (("on", "a"), 2, "does not know on a"), (("--now",), 2, "does not know"), (("x",), 1, "no batch x"),
                                  (("m",), 1, "no commit yet"), (("e",), 1, "no commit yet")):
            with self.subTest(said):
                got = self.kit(*said)
                self.assertEqual(got.returncode, code, got.stdout + got.stderr)
                self.assertIn(words, got.stdout + got.stderr)
        self.commit(None, {".kit/app.json": '{"up": "x"}'})
        got = self.kit("on")
        self.assertEqual(got.returncode, 1)
        self.assertIn('"second" is missing', got.stdout + got.stderr)
        self.assertEqual(self.ups(), [])


if __name__ == "__main__":
    unittest.main()
