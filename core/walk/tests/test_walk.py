"""`kit walk` with a small real app in a scratch project, on free ports of its own. No browser: the steps are run by a small program
that asks the app for pages and answers as a browser runner does. With a real browser: `by_hand.py`."""
import contextlib
import datetime
import io
import json
import os
import random
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

CORE = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(CORE))
import common  # noqa: E402
import selftest  # noqa: E402
from walk import cli, walk  # noqa: E402 - it puts its own folder on the path
import walk_copy  # noqa: E402
import walk_door  # noqa: E402
import walk_report  # noqa: E402
import walk_turn  # noqa: E402

CAME = datetime.datetime(2026, 1, 2, 3, 4, 5, 500000, datetime.timezone.utc).timestamp()  # when the browser of a made-up report was at the copy
NEVER = {4096, 5173, 5273, 8787, 8887}
ALONE = {"creationflags": 0x08000200} if walk_copy.WIN else {"start_new_session": True}  # so that it can be ended with all its children
PY = f'"{sys.executable}" -I'
# The app. It notes when it starts and what it is asked for; `/gone` ends it. Files in `src/` change it: `broken` and `mute` how it
# starts, `host` where it listens, `away` where it sends whoever asks for a path in there. With
# `+<port>` as its last argument it has a second port.
SERVE = selftest.ENDS + """import http.server, os, socket, sys, time
from pathlib import Path
notes, port = Path(sys.argv[1]), int(sys.argv[2])
note = lambda text: open(notes / "seen", "a").write(f"{port} {text}\\n")
if Path("src/broken").exists(): sys.exit("cannot read the prices")
if Path("src/mute").exists(): time.sleep(600)
if len(sys.argv) > 3: (Path(sys.argv[3]) / "data").write_text(str(os.getpid()))
class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        note(self.path)
        if self.path == "/gone": os._exit(1)
        away = dict(x.split() for x in Path("src/away").read_text().splitlines()) if Path("src/away").exists() else {}
        if self.path in away: self.send_response(302); self.send_header("Location", away[self.path].replace("{port2}", sys.argv[-1][1:])); self.end_headers(); return
        self.send_response(200 if self.path in ("/", "/basket") else 404); self.end_headers(); self.wfile.write(b"3 apples")
    def log_message(self, *a): pass
class S(http.server.ThreadingHTTPServer):
    allow_reuse_address = sys.platform != "win32"
    address_family = socket.AF_INET6 if Path("src/host").exists() else socket.AF_INET
    def server_bind(self):
        if self.address_family == socket.AF_INET6: self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()
note("up")
if sys.argv[-1][0] == "+":
    import threading
    threading.Thread(target=S(("127.0.0.1", int(sys.argv[-1])), H).serve_forever, daemon=True).start()
S((Path("src/host").read_text() if S.address_family == socket.AF_INET6 else "127.0.0.1", port), H).serve_forever()
"""
# An `up` that ends, and the `down` for it: as `docker compose` does it. With `src/stuck` it cannot.
AWAY = selftest.END + """import os, signal, subprocess, sys
from pathlib import Path
if sys.argv[1] == "down":
    if Path("src/stuck").exists(): sys.exit("the engine does not answer")
    try: end(Path(sys.argv[4]) / "data")
    except OSError: pass  # nothing there: that is what it is for
    open(Path(sys.argv[2]) / "seen", "a").write(sys.argv[3] + " down\\n")
else:
    new = {"creationflags": 0x08000200} if sys.platform == "win32" else {"start_new_session": True}
    subprocess.Popen([sys.executable, "-I", "serve.py", *sys.argv[2:]], stdin=-3, stdout=-3, stderr=-3, **new)
"""
# The steps: a line `<path> <words to be seen there>` each. `json` behind the command makes it write a runner's report. It has no
# browser, but goes where WALK_RULES sends one.
STEPS = """import datetime, json, os, re, sys, time, urllib.error, urllib.request
from pathlib import Path
url, spec, out, rows = sys.argv[1], sys.argv[2], Path(sys.argv[3]), []
door = "http://" + re.search(rf"MAP localhost:{url.rsplit(':', 1)[1]} ([^,]+)", os.environ["WALK_RULES"])[1]
assert url == os.environ["WALK_URL"] and Path(os.environ["WALK_WORK"]).is_dir()
assert os.name != "nt" or Path(os.environ["TEMP"]) == Path(os.environ["TMP"]) == Path(os.environ["WALK_WORK"]).parent / "temp"
for line in Path(spec).read_text().splitlines():
    path, words = line.split(" ", 1)
    began = datetime.datetime.now(datetime.timezone.utc).isoformat()
    if path == "wait": time.sleep(float(words))
    if path == "later": sys.exit(75)
    if path == "write": Path(words.split()[0]).write_text(words.split(" ", 1)[1] + "\\n")
    if not path.startswith("/"): continue
    try: page = urllib.request.urlopen(door + path, timeout=5).read().decode()
    except (OSError, urllib.error.URLError) as e: page = str(e)
    if words not in page:
        (out / "seen.png").write_bytes(b"a picture")
        rows.append((path, f"Error: {path} shows {page!r}, not {words!r}", began))
    else: rows.append((path, "", began))
if len(sys.argv) > 4:
    result = lambda why, at: {"startTime": at, "duration": 1200, "errors": [{"message": why}] if why else []}
    tests = [{"title": p, "line": n, "tests": [{"status": "unexpected" if why else "expected", "results": [result(why, at)]}]} for n, (p, why, at) in enumerate(rows, 1)]
    Path(os.environ["WALK_CHECKS"]).write_text("\\n".join(json.dumps({"start": at, "steps": [{"kind": "expect", "title": "", "ended": True}]}) for *_, at in rows))
    Path(os.environ["PLAYWRIGHT_JSON_OUTPUT_FILE"]).write_text(json.dumps({"suites": [{"title": spec, "specs": tests}]}))
print("walking", spec)
bad = [why for _, why, _ in rows if why]
print("\\n".join(bad))
sys.exit(bool(bad))
"""

# A runner as Playwright is one: a Node program that starts a browser. The file of steps says where to go (nothing: the copy) and who goes:
# a browser with this switch, or `node`: the runner itself, `mine`: the same, to a server of its own, `idle`: nobody. Whatever comes back, it says that all is well.
NODE = """const fs = require('fs'), { spawn } = require('child_process'), [, , spec, out] = process.argv, startTime = new Date().toISOString();
const { to = '/basket', who } = JSON.parse(fs.readFileSync(spec)), at = new URL(to, process.env.WALK_URL).href;
const walk = (to, who) => new Promise((done) => spawn(process.execPath, ['browser.cjs', out, to, who, '--host-resolver-rules=MAP a b'], { env: { ...process.env, NODE_OPTIONS: '' } }).on('exit', done));
const ask = (to) => fetch(to).then((r) => r.text(), String).then((x) => fs.writeFileSync(out + '/said', x));
const own = require('http').createServer((_, r) => r.end('mine'));
(async () => {
  if (who[0] === '-') await walk(at, who);
  if (who === 'node' || who === 'mine') await walk(process.env.WALK_URL, '--remote-debugging-pipe');
  if (who === 'node') await ask(at);
  if (who === 'mine') await new Promise((done) => own.listen(0, '127.0.0.1', done)).then(() => ask('http://127.0.0.1:' + own.address().port));
  fs.writeFileSync(process.env.WALK_CHECKS, JSON.stringify({ start: startTime, steps: [{ kind: 'expect', title: '', ended: true }] }));
  fs.writeFileSync(process.env.PLAYWRIGHT_JSON_OUTPUT_FILE, JSON.stringify({ suites: [{ title: spec, specs: [{ title: 'buy', line: 1, tests: [{ status: 'expected', results: [{ startTime, duration: 1 }] }] }] }] }));
  own.close();
})();
"""
# The browser: it goes where the rules send it, the first one that fits, as Chromium does; another kind reads no rules.
BROWSER = """const fs = require('fs'), [, , out, base, who, ...args] = process.argv;
const rules = args.filter((a) => a.startsWith('--host-resolver-rules=')).pop().slice(22).split(',').map((r) => r.split(' ').slice(1));
const bare = (to) => to.hostname.replace(/^\\[|\\]$/g, '');
const fits = (want, name) => new RegExp('^' + want.split('*').map((x) => x.replace(/[^\\w]/g, '\\\\$&')).join('.*') + '$').test(name);
(async () => {
  let to = new URL(base), said;
  for (let n = 0; n < 3 && said === undefined; n++) {
    const [, there] = who === '-juggler-pipe' ? [] : rules.find(([want]) => fits(want, bare(to)) || fits(want, to.host)) || [];
    const [host, port] = there ? there.split(':') : [bare(to), to.port];
    await new Promise((done) => require('http').get({ host, port, path: to.pathname, headers: { host: to.host } }, async (got) => {
      if (got.statusCode === 302) to = new URL(got.headers.location);
      else for await (const x of got) said = (said || '') + x;
      done();
    }));
  }
  fs.writeFileSync(out + '/said', said), fs.writeFileSync(out + '/args', args.join('\\n'));
})();
"""


def answer(url):
    return walk_copy.ask(url)[0]


def free_port():
    """Below the ports that a system hands out by itself: one of those can go to any program between two walks."""
    while True:
        port = random.randrange(20000, 30000)
        if port not in NEVER and not walk_copy.taken(port):
            with contextlib.suppress(OSError), socket.socket() as s:
                s.bind(("127.0.0.1", port))
                return port


class World(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp()).resolve()
        self.top, self.notes, self.out, self.turns = (self.dir / x for x in ("my shop", "notes", "my shop/.work/job", "turns"))
        self.own, self.port, self.started = free_port(), free_port(), []
        self.copies = self.turns / "copies"
        self.addCleanup(self.clear)
        self.notes.mkdir(), (self.top / "src").mkdir(parents=True)
        for name, text in (("serve.py", SERVE), ("away.py", AWAY), ("steps.py", STEPS), (".gitignore", ".work/\n"), ("try/basket.try.txt", "/basket 3 apples\n"), ("try/help.txt", "no steps\n")):
            self.put(name, text)
        self.git("init", "-q", "-b", "main")
        self.stays = {"up": f'{PY} serve.py "{self.notes}" {{port}} {{work}}', "port": self.port}
        self.ends = {**{x: f'{PY} away.py {x} "{self.notes}" {{port}} {{work}}' for x in ("up", "down")}, "port": self.port}
        self.say()
        self.commit("one")
        self.place = walk.Place(self.top, self.top / ".kit/app.json", self.top / ".work/app/here.json", self.out, self.turns, "job")

    def clear(self):
        for proc in self.started:
            walk_copy.stop(proc.pid, walk_copy.born(proc.pid))
            proc.wait()
        for one in walk_copy.running(at=self.copies):  # a red test may leave one that no `down` ends
            answer(f"{one.url}/gone")
        walk_copy.tidy(self.copies)
        walk_copy.remove(self.dir)

    def put(self, path, text):
        (self.top / path).parent.mkdir(parents=True, exist_ok=True)
        (self.top / path).write_bytes(text.encode())

    def git(self, *a):
        return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com", *a], cwd=self.top, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, text):
        self.git("add", "-A"), self.git("commit", "-q", "--allow-empty", "-m", text)
        return self.git("rev-parse", "HEAD")

    def say(self, **more):
        conf = {"up": "x", "url": f"http://127.0.0.1:{self.own}", "second": self.stays, "walk": f"{PY} steps.py {{url}} {{spec}} {{out}} json", "walks": "try", **more}
        self.put(".kit/app.json", json.dumps({k: v for k, v in conf.items() if v is not None}))

    def owner(self, **more):
        """The owner's own app runs, at its port."""
        self.started.append(subprocess.Popen([sys.executable, "-I", "serve.py", str(self.notes), str(self.own)], cwd=self.top, **ALONE, **more))
        self.assertTrue(walk_copy.until(lambda: "up" in self.seen(self.own) and walk_copy.taken(self.own), 20))

    def walk(self, code, place=None, **more):
        """Its exit code is `code`; answers what walk.json says then."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            got = walk.do(place or self.place, **more)
        self.said = out.getvalue()
        self.assertEqual(got, code, self.said)
        return walk_copy.read((place or self.place).out / "walk.json")

    def seen(self, port=None):
        lines = (self.notes / "seen").read_text().splitlines() if (self.notes / "seen").exists() else []
        return [x.split(" ", 1)[1] for x in lines if port in (None, int(x.split()[0]))]

    def gone(self):
        """Nothing of the copy is left."""
        return not walk_copy.taken(self.port) and not [p for p in self.copies.glob("*") if p.is_dir()]

    def begin(self, *more, job="job"):
        """A walk as a program of its own."""
        proc = subprocess.Popen([sys.executable, "-I", "-X", "utf8", str(CORE / "walk/walk.py"), "run", "--top", str(self.top), "--settings", str(self.place.settings), "--out",
                                 str(self.out.with_name(job)), "--turns", str(self.turns), "--name", job, *more], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                **ALONE)
        self.started.append(proc)
        return proc


class Walk(World):
    def test_a_right_and_a_broken_step(self):
        """With a runner's report and without; with a copy that stays and one that `up` leaves behind. The owner's app is never asked."""
        self.owner()
        self.put("try/price.spec.txt", "/ 3 apples\n/price 2 euros\n")
        for second, report in ((self.stays, " json"), (self.ends, ""), ({**self.stays, "port": self.own}, " json")):
            with self.subTest(second=second["up"][-40:], report=report):
                self.say(second=second, walk=f"{PY} steps.py {{url}} {{spec}} {{out}}{report}")
                self.commit("next")
                v = self.walk(1)
                self.assertEqual([(r["file"], r["ok"]) for r in v["steps"]], [("try/basket.try.txt", True if report else None), *[("try/price.spec.txt", True)] * bool(report), ("try/price.spec.txt", False)])
                bad = v["steps"][-1]
                self.assertRegex(bad["error"], "^/price shows '.*404.*', not '2 euros'")
                self.assertEqual((v["verdict"], bad["step"], Path(bad["picture"]).read_bytes()), ("FAIL", "/price" if report else "price.spec.txt", b"a picture"))
                self.assertTrue(self.gone(), self.turns)
                self.assertIn(f"BROKEN: try/price.spec.txt: {bad['step']}", self.said)
        self.assertEqual(self.seen(self.own), ["up"])
        self.assertIn("down", self.seen(self.port))
        self.put("try/price.spec.txt", "/ 3 apples\n"), self.commit("right")
        self.assertEqual((self.walk(0)["verdict"], walk_copy.taken(self.own)), ("PASS", True))

    def test_what_can_go_wrong(self):
        """(what the project does, the exit code, the verdict, what is said, the steps). Afterwards nothing is left, each time."""
        other = free_port()
        cases = {"up fails": (dict(src="src/broken"), 1, "FAIL", "did not start: `up` ended with 1: cannot read the prices", []),
                 "up is mute": (dict(src="src/mute"), 1, "CUT", "did not answer 200", []),
                 "no such page": (dict(conf={"answers": "/health"}), 1, "CUT", "did not answer 200 at /health", []),
                 "a step hangs": (dict(steps="wait 600\n"), 1, "CUT", "try/a.try.txt: no end in", [None]),
                 "not now, later": (dict(steps="/ 3 apples\n", then="later x\n"), 3, "YIELDED", "the steps cannot run now", [True]),
                 "the app dies": (dict(steps="/gone 3 apples\n"), 1, "FAIL", "the copy stopped answering in try/a.try.txt", [False]),
                 "it sits at another port": (dict(conf={"second": {**self.stays, "up": self.stays["up"].replace("{port}", str(other)) + " {port}"}}), 1, "CUT", "does `up` really use {port}?", []),
                 "it sits at the owner's port": (dict(conf={"second": {**self.stays, "up": self.stays["up"].replace("{port}", str(self.own)) + " {port}"}}), 1, "FAIL", f"the copy took port {self.own}", []),
                 "it sends on to the owner's": (dict(src="src/away", text=f"/ http://127.0.0.1:{self.own}/"), 1, "FAIL", f"on to http://127.0.0.1:{self.own}/, which is not the copy", []),
                 "the runner breaks": (dict(conf={"walk": f"{PY} none.py {{spec}} {{url}}"}), 1, "FAIL", "none.py", [False]),
                 "it cannot be stopped": (dict(conf={"second": self.ends}, src="src/stuck"), 1, "FAIL", "did not go: `down` ended with 1: the engine does not answer", [True]),
                 "an empty file": (dict(steps=" \n"), 1, "UNJUDGED", "a.try.txt: the file is empty", [None, True]),
                 "no report": (dict(conf={"walk": f"{PY} steps.py {{url}} {{spec}} {{out}}"}), 1, "UNJUDGED", "the steps left no report", [None]),
                 "no steps": (dict(conf={"walks": "none"}), 0, "SKIP", "no file of steps", [])}
        for name, (does, code, verdict, said, steps) in cases.items():
            with self.subTest(name), mock.patch.multiple(walk_copy, UP_S=4, ROOM_S=2, ANSWER_S=2), mock.patch.multiple(walk, STEP_S=3, GIVE_UP_S=0):
                self.say(**does.get("conf", {}))
                for path, text in (("try/a.try.txt", does.get("steps")), ("try/b.try.txt", does.get("then")), (does.get("src"), does.get("text", "x"))):
                    if path and text:
                        self.put(path, text)
                self.commit(name)
                v = self.walk(code)
                self.assertEqual((v["verdict"], [r["ok"] for r in v["steps"]][:len(steps) or 1]), (verdict, steps))
                self.assertIn(said, v["why"])
                self.assertEqual(self.gone(), "left" not in v)
                for path in ("try/a.try.txt", "try/b.try.txt", "src/broken", "src/mute", "src/away", "src/stuck"):
                    (self.top / path).unlink(missing_ok=True)
                self.assertEqual((walk_copy.tidy(self.copies), self.gone()), ("", True))
                self.assertFalse(walk_copy.taken(self.own) or walk_copy.taken(other))

    def test_no_password_of_its_log_goes_on(self):
        self.put("up.py", "import sys; sys.exit('x' * 170 + ' postgres://shop:%s@db:5432/shop is away')" % "Zebr1aGnu4Okapi7Zebr1aGnu4Okapi7")
        self.say(second={**self.stays, "up": f"{PY} up.py {{port}}"}), self.commit("away")
        v = self.walk(1)
        self.assertIn("`up` ended with 1: xxx", v["why"])
        self.assertNotIn("Zebr", str(v))
        self.assertEqual(walk_report._lines("Error: DB_PASSWORD=Zebr1aGnu4\nat a.js"), ["Error: DB_PASSWORD=<masked>", "at a.js"])  # what walks the steps said

    def test_somebody_else_at_the_port_is_not_the_copy(self):
        """He answers there, and the `up` that did not get the port ends a moment later."""
        self.put("late.py", "import socket, subprocess, sys, time\nsubprocess.run([sys.executable, 'away.py', *sys.argv[1:]], check=True)\n"
                            "while True:\n    try: socket.create_connection(('127.0.0.1', int(sys.argv[3])), 1).close(); break\n    except OSError: time.sleep(0.05)\ntime.sleep(0.6)\nsys.exit('the port is in use')\n")
        self.say(second={**self.ends, "up": self.ends["up"].replace("away.py", "late.py")}), self.commit("late")
        v = self.walk(1)
        self.assertEqual((v["verdict"], v["steps"], self.gone()), ("FAIL", [], True))
        self.assertIn("did not start: `up` ended with 1: the port is in use", v["why"])

    def test_a_copy_that_cannot_start_now_is_asked_again(self):
        self.put("up.py", "import os, sys\nfrom pathlib import Path\nn = Path(sys.argv[1], 'asked')\nn.write_text(n.read_text() + 'x' if n.exists() else 'x')\nif len(n.read_text()) < 3: sys.exit(75)\n"
                          "import runpy\nsys.argv[0] = 'serve.py'\nrunpy.run_path('serve.py', run_name='__main__')\n")
        self.say(second={**self.stays, "up": self.stays["up"].replace("serve.py", "up.py")}), self.commit("busy")
        with mock.patch.object(walk, "AGAIN_S", 0.1):
            self.assertEqual((self.walk(0)["verdict"], (self.notes / "asked").read_text()), ("PASS", "xxx"))

    @unittest.skipUnless(shutil.which("node"), "no Node here")
    def test_only_a_browser_at_the_copy_counts(self):
        """Whoever names another address of this machine, and even when the owner uses his app at that moment: nobody there is asked for anything, and the walk is red."""
        self.put("runner.cjs", NODE), self.put("browser.cjs", BROWSER), (self.top / "try/basket.try.txt").unlink()
        other = free_port()
        self.started.append(subprocess.Popen([sys.executable, "-I", "serve.py", str(self.notes), str(other)], cwd=self.top, **ALONE))  # his second server
        self.assertTrue(walk_copy.until(lambda: self.seen(other), 20))  # two that write one file at once may lose a line
        self.owner()
        self.put("src/away", f"/own http://localhost:{self.own}/basket\n/other http://localhost:{other}/basket\n/two http://localhost:{{port2}}/basket\n")
        chromium, firefox, stopped, apples = "--remote-debugging-pipe", "-juggler-pipe", walk_door.PAGE, "3 apples"
        own, second = f"it went to the owner's own app at port {self.own}, and was stopped there", f"it went to port {other} on this machine, which is not the copy's, and was stopped there"
        cases = (("the copy", "/basket", chromium, "PASS", "", apples), ("his app", f"http://localhost:{self.own}", chromium, "FAIL", own, stopped),
                 ("by its number", f"http://127.0.0.1:{self.own}", chromium, "FAIL", own, stopped), ("at the new kind of address", f"http://[::1]:{self.own}", chromium, "FAIL", own, stopped),
                 ("the copy sends on to it", "/own", chromium, "FAIL", own, stopped), ("his second server", f"http://localhost:{other}", chromium, "FAIL", second, stopped),
                 ("that by its number", f"http://127.0.0.1:{other}", chromium, "FAIL", second, stopped), ("that at the new kind of address", f"http://[::1]:{other}", chromium, "FAIL", second, stopped),
                 ("that with a dot", f"http://localhost.:{other}", chromium, "FAIL", second, stopped), ("a name below it with a dot", f"http://shop.localhost.:{other}", chromium, "FAIL", second, stopped),
                 ("this machine's name with a dot", f"http://{socket.gethostname()}.:{other}", chromium, "FAIL", second, stopped), ("that by its old number in a new one", f"http://[::ffff:127.0.0.1]:{other}", chromium, "FAIL", second, stopped),
                 ("the runner asks it with a dot", f"http://localhost.:{other}", "node", "FAIL", second, stopped), ("the runner asks its old number in a new one", f"http://[::ffff:127.0.0.1]:{other}", "node", "FAIL", second, stopped),
                 ("the copy sends on to that", "/other", chromium, "FAIL", second, stopped), ("the copy's own second port", "/two", chromium, "PASS", "", apples),
                 ("the runner asks his app", f"http://localhost:{self.own}", "node", "FAIL", own, stopped), ("the runner asks his second server", f"http://[::1]:{other}", "node", "FAIL", second, stopped),
                 ("the runner asks the copy", "/basket", "node", "PASS", "", apples), ("the runner asks a server of its own", "/", "mine", "PASS", "", "mine"),
                 ("a browser that nobody can watch", "/basket", firefox, "UNJUDGED", "a browser that nobody can watch, Firefox or WebKit", apples), ("no browser", "/", "idle", "UNJUDGED", "nobody saw its browser at the copy", None))
        for n, (_, to, who, *_) in enumerate(cases, 1):
            self.put(f"try/{n:02d}.try.json", json.dumps({"to": to, "who": who}))
        self.say(walk="node runner.cjs {spec} {out}", second={**self.stays, "up": self.stays["up"] + " +{port2}"}), self.commit("all")
        v = self.walk(1)
        for n, (name, _, who, verdict, why, page) in enumerate(cases, 1):
            with self.subTest(name):
                rows, out = [r for r in v["steps"] if r["file"] == f"try/{n:02d}.try.json"], Path(v["log"]) / f"{n:02d}"
                self.assertEqual(walk_report.verdict(rows), verdict, rows)
                self.assertIn(why, walk_report.why(rows))
                self.assertEqual((out / "said").read_text() if page else None, page)
                rule = (out / "args").read_text() if page else ""
                self.assertEqual(f"MAP *:{self.own} 127.0.0.1:" in rule and rule.endswith(",MAP a b"), who not in (firefox, "idle"))
        self.assertEqual((v["verdict"], self.seen(self.own), self.seen(other)), ("FAIL", ["up"], ["up"]))

    def test_what_an_attempt_left_that_said_not_now(self):
        """Its report does not count for the next attempt, which wrote none."""
        self.put("twice.py", "import os, runpy, sys\nfrom pathlib import Path\nif Path(sys.argv[1], 'asked').exists(): sys.exit(0)\nPath(sys.argv.pop(1), 'asked').write_text('x')\n"
                             "try: runpy.run_path('steps.py', run_name='__main__')\nexcept SystemExit: sys.exit(75)\n")
        self.say(walk=f'{PY} twice.py "{self.notes}" {{url}} {{spec}} {{out}} json'), self.commit("twice")
        with mock.patch.object(walk, "AGAIN_S", 0.1):
            v = self.walk(1)
        self.assertEqual((v["verdict"], [r["ok"] for r in v["steps"]]), ("UNJUDGED", [None]))
        self.assertIn("left no report", v["why"])

    def test_an_app_at_the_new_kind_of_address(self):
        """As Node's `listen(port)` has it (`::`), and its `localhost` (`::1`): it is walked, seen when it stays behind, and its port is not given away."""
        if not socket.has_ipv6:
            self.skipTest("no such addresses here")
        for host in ("::", "::1"):
            self.put("src/host", host)
            for second, code in ((self.stays, 0), ({k: v for k, v in self.ends.items() if k != "down"}, 1)):
                with self.subTest(host=host, code=code), mock.patch.multiple(walk_copy, UP_S=20, ROOM_S=1, ANSWER_S=20):
                    self.say(second=second), self.commit("next")
                    v = self.walk(code)
                    self.assertEqual(([r["ok"] for r in v["steps"]], f"port {self.port} is still in use" in v["why"]), ([True], bool(code)))
                    if code:
                        self.assertTrue(walk_copy.taken(self.port))
                        self.assertNotEqual(walk_copy.free_port(self.port, ()), self.port)
                        answer(f"http://[::1]:{self.port}/gone")
                    self.assertEqual((walk_copy.tidy(self.copies), self.gone()), ("", True))

    def test_a_file_changed_meanwhile_is_no_pass(self):
        """(which file, what it holds then, for whom, the verdict). The commit's own steps are red; its last file is mended while the first one runs."""
        main_ = self.place._replace(main=True, name="main", out=self.out.with_name("app"))
        for place, path, verdict in ((self.place, "try/z.try.txt", "UNJUDGED"), (main_, "try/z.try.txt", "UNJUDGED"), (main_, "serve.py", "UNJUDGED"), (main_, "notes.md", "PASS")):
            with self.subTest(place.name, path=path):
                self.git("checkout", "-q", "--", ".")
                self.put("notes.md", "a\n"), self.put("try/z.try.txt", "/basket 9 pears\n" if path.startswith("try") else "/ 3 apples\n")
                self.put("try/a.try.txt", f"/ 3 apples\nwrite {path} /basket 3 apples\n")
                head = self.commit("red" if path.startswith("try") else "green")
                self.walk(0 if verdict == "PASS" else 1, place)
                v = walk_copy.read(place.out / ("walk.json" if place.main else "walk-dirty.json"))
                self.assertEqual((v["head"], v["verdict"]), (head, verdict))
                self.assertIn("" if verdict == "PASS" else f"changed meanwhile: {path}", v["why"])
                self.assertFalse((self.out / "walk.json").exists())
        self.git("checkout", "-q", "--", "."), self.put("try/a.try.txt", "/ 3 apples\n"), self.commit("quiet")
        for path, verdict in (("notes.md", "PASS"), ("serve.py", "UNJUDGED")):  # what lies there in no commit from the start
            with self.subTest(path):
                self.commit("next"), self.put(path, (self.top / path).read_text() + "\n")
                self.assertEqual(self.walk(0 if verdict == "PASS" else 1, main_)["verdict"], verdict)

    def test_killed_in_the_middle(self):
        """Whoever kills the walk, alone or with all its children, leaves no copy. Where the process beside it dies too, the next walk clears up."""
        self.put("try/basket.try.txt", "wait 600\n")
        for second, how in ((self.stays, "alone"), (self.ends, "alone"), (self.ends, "tree"), (self.stays, "beside it too")):
            with self.subTest(how=how, stays=second is self.stays):
                self.say(second=second), self.commit("next")
                before = self.seen(self.port).count("up")
                with contextlib.ExitStack() as patched:
                    proc = self.begin()
                    self.assertTrue(walk_copy.until(lambda: [len(x.holds["pids"]) for x in walk_copy.running(at=self.copies)] == [2], 30))
                    self.assertEqual(self.seen(self.port).count("up"), before + 1)
                    if how == "beside it too":
                        for pid in self.beside():
                            with contextlib.suppress(OSError):  # that of the case before may end by itself just now
                                os.kill(pid, 9)
                            self.assertTrue(walk_copy.until(lambda: not walk_copy.born(pid), 30), pid)  # noqa: B023 - it is asked at once
                    if how == "tree":
                        walk_copy.stop(proc.pid, walk_copy.born(proc.pid))
                    else:
                        proc.kill()
                    proc.wait(), patched.close()
                if how == "beside it too":
                    time.sleep(1)
                    self.assertFalse(self.gone())
                    self.put("try/basket.try.txt", "/basket 3 apples\n"), self.commit("right")
                    self.assertEqual(self.walk(0)["verdict"], "PASS")
                self.assertTrue(walk_copy.until(self.gone, 40), how)

    def beside(self):
        """The processes that wait for the end of a walk of this test."""
        if walk_copy.WIN:
            ask = f"Get-CimInstance Win32_Process -Filter \"Name like 'python%' and CommandLine like '%walk_copy.py%watch%'\" | Where-Object CommandLine -like '*{self.dir.name}*' | ForEach-Object ProcessId"
            said = subprocess.run(["powershell", "-NoProfile", "-Command", ask], capture_output=True, text=True).stdout
        else:
            said = "\n".join(x.split()[0] for x in subprocess.run(["ps", "-axo", "pid=,args="], capture_output=True, text=True).stdout.splitlines() if "watch" in x and self.dir.name in x)
        self.assertTrue(said.split())
        return [int(x) for x in said.split()]


class Turns(World):
    def test_two_walks_take_turns_and_one_walk_of_main_waits_for_all(self):
        self.put("try/basket.try.txt", "wait 2\n/basket 3 apples\n"), self.commit("slow")
        first = self.begin(job="a")
        self.assertTrue(walk_copy.until(lambda: "up" in self.seen(), 30))
        waits = lambda n: walk_copy.until(lambda: len(list((self.turns / "queue").glob("*.json"))) == n, 30)
        second = self.begin("--main", job="b")
        self.assertTrue(waits(1))
        third = self.begin("--main", job="c")
        self.assertEqual(third.wait(30), 0)  # the one that waits takes its commit along
        self.assertEqual((first.wait(60), second.wait(60)), (0, 0))
        self.assertEqual([x for x in self.seen() if x != "/"], ["up", "/basket"] * 2)  # never two copies at once
        self.assertEqual([(self.out.with_name(x) / "walk.json").exists() for x in "abc"], [True, True, False])
        log = (self.turns / "queue.log").read_text(encoding="utf-8")
        self.assertRegex(log, r"a took waited 0s\n(.|\n)*c left waited \d+s another walk(.|\n)*b took waited \d+s")

    def test_who_waits_and_who_leaves(self):
        """(tickets before this one, is the lock held, what moves at which second, how it ends)"""
        stall = walk_turn.STALL_S
        cases = {"free": ([], False, {}, "", 0), "a dead one's ticket": ([("x", None, False)], False, {}, "", 0), "a live one goes first": ([("x", None, True)], False, {4: "goes"}, "", 4),
                 "nothing moves": ([], True, {}, "stalled", stall), "it moves": ([("x", None, True)], True, {stall - 100: "goes", stall + 200: "free"}, "", stall + 200),
                 "main waits already": ([("main", "main x", True)], True, {}, "covered", 0), "main has the turn": ([], True, {8: "free"}, "", 8)}
        for name, (tickets, held, moves, want, waited) in cases.items():
            with self.subTest(name), contextlib.ExitStack() as stack:
                folder, clock, open_ = self.dir / name, [0.0], []
                (folder / "queue").mkdir(parents=True)
                for n, (who, same, live) in enumerate(tickets):
                    ticket = folder / "queue" / f"{n:020d}-1.json"
                    ticket.write_text(json.dumps({"who": who, "same": same}))
                    os.utime(ticket, (time.time() - 60,) * 2)
                    if live:
                        open_.append((ticket, one := walk_turn.grabbed(ticket)))
                        self.assertTrue(one.__enter__())
                lock = walk_turn.grabbed(folder / "run.lock")
                if held:
                    self.assertTrue(lock.__enter__())

                def leave(ticket=None, one=lock):
                    one.__exit__(None, None, None)
                    ticket and ticket.unlink()

                def sleep(s):
                    was, clock[0] = clock[0], clock[0] + s
                    for at, what in moves.items():
                        if was < at <= clock[0]:
                            leave() if what == "free" else leave(*open_.pop())
                with walk_turn.turn(folder, "me", "main x", lambda _: None, sleep, lambda: clock[0]) as (end, _):
                    self.assertEqual((end, clock[0]), (want, waited))
                    with walk_turn.grabbed(folder / "run.lock") as free:
                        self.assertEqual(free, want == "covered" and not held)
                if held and "free" not in moves.values():
                    leave()
                for one in open_:
                    leave(*one)
                self.assertEqual(list((folder / "queue").glob("*")), [])

    def test_a_ticket_that_another_walk_reads_at_this_moment(self):
        """Windows does not delete it then. The walk goes on, whether it gets it a moment later or never."""
        unlink = Path.unlink
        for misses in (3, 10 ** 6):
            left = [misses]

            def held(path, **more):
                if path.parent.name == "queue" and left[0]:
                    left[0] -= 1
                    raise PermissionError(13, "in use")
                unlink(path, **more)
            with self.subTest(misses), mock.patch.object(Path, "unlink", held), walk_turn.turn(self.turns, "me", say=lambda _: None) as (end, _):
                self.assertEqual(end, "")
        for ticket in (self.turns / "queue").glob("*"):
            os.utime(ticket, (time.time() - 60,) * 2)
        with walk_turn.turn(self.turns, "next", say=lambda _: None) as (end, _):
            self.assertEqual((end, list((self.turns / "queue").glob("*"))), ("", []))


class Copies(World):
    """What another part of the kit calls: nothing about walking."""

    def up(self, **more):
        self.conf = walk_copy.settings(self.place.settings, self.place.own)
        return walk_copy.up(self.top, self.conf, self.dir / "copy.log", at=self.copies, **more)

    def test_two_at_once_on_ports_of_their_own(self):
        """Also when the second one begins while the first has not taken its port yet."""
        self.say(walk=None, second={**self.stays, "up": self.stays["up"] + " {port2}"})
        with self.up() as one, self.up(never=[one.port2 + 1]) as two:
            ports = [one.port, one.port2, two.port, two.port2]
            self.assertEqual((len(set(ports)), one.port2 + 1 in ports), (4, False))
            self.assertEqual([(answer(x.url), x.answers(), (x.work / "data").is_file()) for x in (one, two)], [(200, True, True)] * 2)
            self.assertEqual({x.id for x in walk_copy.running(self.top, self.copies)}, {one.id, two.id})
            with self.assertRaisesRegex(walk_copy.Wrong, "belongs to a program that still runs"):
                next(x for x in walk_copy.running(at=self.copies) if x.id == two.id).end()
            self.assertEqual((walk_copy.tidy(self.copies), one.end(), one.end(), two.answers()), ("", "", "", True))
        self.assertEqual((one.left, two.left, walk_copy.running(at=self.copies)), ("", "", []))
        self.say(walk=None)
        with mock.patch.object(walk_copy, "taken", lambda _: False), mock.patch.object(walk_copy.Copy, "_up"), self.up() as one, self.up() as two:
            self.assertEqual((one.port, two.port, one.port2), (self.port, self.port + 1, None))

    def test_one_that_stays(self):
        """It outlives the program that began it, whether its `up` stays or ends, and any other program can end it."""
        for second in (self.stays, self.ends):
            with self.subTest(second["up"][-40:]):
                self.say(walk=None, second=second)
                code = (f"import sys; sys.path.insert(0, {str(CORE / 'walk')!r}); import walk_copy as w; from pathlib import Path as P\n"
                        f"print(w.up(P({str(self.top)!r}), w.settings(P({str(self.place.settings)!r})), P({str(self.dir / 'copy.log')!r}), stays=True, at=P({str(self.copies)!r})).url)")
                url = subprocess.run([sys.executable, "-I", "-c", code], check=True, capture_output=True, text=True).stdout.strip()
                time.sleep(1.5)  # the process beside it has had its time
                self.assertEqual((walk_copy.tidy(self.copies), answer(url)), ("", 200))
                (one,) = walk_copy.running(self.top, self.copies)
                self.assertEqual((one.url, one.end(), self.gone()), (url, "", True))
        one = self.up(stays=True)
        self.kill_left()  # by another hand: the next one forgets it
        self.assertEqual((walk_copy.until(self.gone, 10), one.end()), (True, ""))

    def kill_left(self):
        answer(f"http://127.0.0.1:{self.port}/gone")
        self.assertTrue(walk_copy.until(lambda: not walk_copy.taken(self.port), 30))  # a copy whose port is still in use is passed over
        walk_copy.tidy(self.copies)

    def test_one_whose_down_fails_is_not_forgotten(self):
        """It stays on record, each next walk tries again and says so, once; when `down` works again it is gone."""
        self.say(second=self.ends)
        for stays in (False, True):
            with self.subTest(stays=stays), mock.patch.multiple(walk_copy, ROOM_S=1):
                self.put("src/stuck", "x"), self.commit("stuck")
                self.assertIn("the engine does not answer", self.up(stays=stays).end())
                for _ in range(2):
                    v = self.walk(1)
                    (said,) = [x for x in v["notes"] if f"an earlier copy at port {self.port} did not go" in x]
                    self.assertEqual((self.said.count(f"walk: job: {said}"), answer(f"http://127.0.0.1:{self.port}/")), (1, 200))
                    self.assertIn(self.port, [x.port for x in walk_copy.running(at=self.copies)])
                (self.top / "src/stuck").unlink(), self.commit("it works again")
                v = self.walk(0)
                self.assertEqual((v["notes"], self.gone(), walk_copy.running(at=self.copies)), ([], True, []))


class Records(World):
    def test_which_walk_counts_for_which_commit(self):
        first, main_ = self.git("rev-parse", "HEAD"), self.place._replace(main=True, name="main")
        self.assertEqual(self.walk(0, main_)["covers"], [first[:8]])
        second, third = self.commit("two"), self.commit("three")
        self.assertEqual(self.walk(0, main_)["covers"], [third[:8], second[:8]])
        self.assertEqual([(walk.covering(self.out, x) or {}).get("head") for x in (first, second[:7], third, "deadbeef", "de")], [first, third, third, None, None])
        self.put("try/basket.try.txt", "/basket 4 pears\n")
        red = self.commit("red")
        self.assertEqual(self.walk(1, main_)["verdict"], "FAIL")
        self.put("try/basket.try.txt", "wait 600\n"), self.put("loose.txt", "x")
        with mock.patch.object(walk, "STEP_S", 1):
            self.assertEqual(self.walk(1, main_)["verdict"], "FAIL")  # one that did not finish leaves the red of its commit
            self.commit("hangs")
            self.assertEqual(self.walk(1, main_)["verdict"], "CUT")
        self.put("try/basket.try.txt", "/basket 3 apples\n")
        last = self.commit("green")
        self.assertEqual(self.walk(0, main_)["covers"], [x[:8] for x in self.git("rev-list", f"{red}..{last}").split()])
        self.assertEqual([walk_copy.read(self.out / f"walk-{n}.json")["verdict"] for n in (1, 2, 3, 4)], ["PASS", "PASS", "FAIL", "CUT"])

    def test_changes_in_no_commit_some_files_and_another_commit(self):
        first = self.git("rev-parse", "HEAD")
        self.put("try/other.try.txt", "/ 3 apples\n")
        self.assertIsNone(self.walk(0))
        self.assertEqual(len(walk_copy.read(self.out / "walk-dirty.json")["steps"]), 2)
        head = self.commit("two")
        self.assertIsNone(self.walk(0, only=["other.try.txt"]))
        self.assertEqual([r["file"] for r in walk_copy.read(self.out / "walk-only.json")["steps"]], ["try/other.try.txt"])
        self.walk(2, only=["none.try.txt"])
        with self.assertRaisesRegex(walk.Wrong, f"is at {head[:8]}, not at {first[:8]}"):
            self.walk(0, sha=first)
        self.assertEqual(self.walk(0, sha=head[:9])["head"], head)
        self.put("try/shop/deep/buy.try.txt", "/ 3 apples\n"), self.put("try/shop/help.txt", "x"), self.commit("a folder below")
        self.assertEqual(self.walk(0)["notes"], ["not walked, for they lie in a folder below try: try/shop/deep/buy.try.txt"])

    def test_only_the_newest_folders_stay_and_the_one_that_is_spoken_of(self):
        kept = Path(self.walk(0)["log"])
        for n in range(walk.RUNS + 3):
            (kept.parent / f"29990101-0000{n:02d}-1").mkdir()
        self.walk(0, only=["basket.try.txt"])
        self.assertEqual((len(list(kept.parent.iterdir())), kept.is_dir()), (walk.RUNS + 2, True))

    def test_settings_that_cannot_be(self):
        cases = (("second", None), ("second", {"port": 3100}), ("second", {"up": "serve", "port": 3100}), ("second", {"up": "serve {port}"}), ("second", {**self.stays, "down": 3}),
                 ("walks", None), ("walks", "../try"), ("walk", "npx x"), ("second.down", {**self.ends, "down": "docker compose down -v"}), ("second.up", {**self.stays, "up": "set PORT={port}&& docker compose up -d"}),
                 ("second.down", {**self.ends, "down": "docker compose -p shop down {port}"}), ("second.down", {**self.ends, "down": "node stop.js"}),
                 ("url", "http://127.0.0.1:x"), ("url", "shop"), ("url", None), ("answers", "health"))
        for key, value in cases:
            with self.subTest(key=key, value=value):
                self.say(**{key.split(".")[0]: value})
                with self.assertRaisesRegex(walk.Wrong, rf'app\.json: "{key}.*; fix: ' + ("name the copy by {port}" if "." in key else "give")):
                    self.walk(1)
        with self.assertRaises(walk.Wrong):  # after a merge nobody reads what it prints
            self.walk(1, self.place._replace(main=True))
        self.assertIn('"answers"', walk_copy.read(self.out / "walk.json")["why"])
        self.say(walk=None)
        self.walk(0), self.assertIn("nothing is walked", self.said)
        self.say(second=None), self.put(".work/app/here.json", json.dumps({"second": self.stays}))
        self.assertEqual((self.commit("here"), self.walk(0)["verdict"])[1], "PASS")

    def test_commands_that_reach_only_the_copy(self):
        for command in ("docker compose -p shop-{port} up -d", "docker compose -f a.yml --project-name=shop{port} down -v", "docker-compose -p{port} up", "cd docker && ./up.sh {port}", "node stop.js {work}",
                        "docker build -t shop . && docker run -p {port}:80 --name shop-{port} shop"):
            self.assertIsNone(walk_copy._not_its_own(command, "down" in command or "stop" in command), command)
        for command in ("docker compose run -p {port}:80 web", "docker --context x compose -p shop up {port}", "docker rm -f shop; docker run -p {port}:80 shop", "docker stop info && ./up.sh {port}", '"C:/x/docker.exe" compose down {port}'):
            self.assertTrue(walk_copy._not_its_own(command, False), command)
        self.put("serve.py", SERVE.replace('note("up")', 'note("up " + os.environ["COMPOSE_PROJECT_NAME"])')), self.commit("one inside a script")
        self.assertEqual(self.walk(0)["notes"], []), self.assertIn(f"up kit-{self.port}", self.seen())
        self.say(walks="none", second={"up": "serve {port}", "port": self.port}), self.commit("no data folder")
        self.assertIn("does not use {work}", " ".join(self.walk(0)["notes"]))

    def test_filled_in(self):
        for command, value, want in (("a {x} {y}", "b/c.js", "a b/c.js {y}"), ("a {x}", r"C:\my shop\x", r'a "C:\my shop\x"'), ("a {x}", "Bücher(1)", 'a "Bücher(1)"'), ("a {x}", "http://[::1]:80", 'a "http://[::1]:80"'), ("a {x}", "a&b", None), ("a {x}", '"', None), ("a", "a&b", "a")):
            with self.subTest(value=value):
                if want is None:
                    self.assertRaisesRegex(walk.Wrong, "a shell would read", walk_copy.fill, command, {"x": value})
                else:
                    self.assertEqual(walk_copy.fill(command, {"x": value}), want)

    def test_kit_walk(self):
        """The kit's own command, for a job, for `main`, and what it shows."""
        import common
        from branch import shared, state
        job = {"id": "job", "tree": str(self.top), "state": "building"}

        def kit(code, *a):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                try:
                    got = cli.main(["walk", *a])
                except common.Refused as e:
                    got = e.code
                    print(e)
            self.assertEqual(got, code, out.getvalue())
            return out.getvalue()
        head = self.git("rev-parse", "HEAD")
        with contextlib.chdir(self.top) if hasattr(contextlib, "chdir") else _chdir(self.top), mock.patch.object(shared, "need", lambda x: {**job, "tree": job["tree"] if x == "job" else None}), \
                mock.patch.object(state, "of", lambda x: job if x == "job" else None), mock.patch.object(walk, "turns_folder", lambda: self.turns):
            self.assertIn("nothing walked", kit(0, "show"))
            self.assertIn("ok: try/basket.try.txt: /basket", kit(0, "job"))
            self.assertIn("walk: main at", kit(0, "main"))
            for which, said in (("job", "walk: job"), ("main", "walk: main"), (head[:7], "walk: main")):
                self.assertIn(said, kit(0, "show", which))
            self.assertEqual(len(kit(0, "show").splitlines()), 2)
            kit(1, "show", "deadbeef"), kit(1, "queued")
            for end, code in ("covered", 0), ("late", 3):  # it never had its turn
                with mock.patch.object(walk_turn, "turn", lambda *_: contextlib.nullcontext((end, "x"))):
                    self.assertIn("not walked", kit(code, "job"))
            for wrong in ((), ("-x",), ("main", head), ("job", "--only"), ("job", head, "x"), ("show", "job", "--only", "a")):
                self.assertIn("fix: kit walk <job>", kit(2, *wrong))
        self.assertTrue((self.top / ".work/job/walk.json").exists() and (self.top / ".work/app/walk.json").exists())


@contextlib.contextmanager
def _chdir(to):  # contextlib has it from Python 3.11 on
    was = os.getcwd()
    os.chdir(to)
    try:
        yield
    finally:
        os.chdir(was)


class Report(unittest.TestCase):
    def test_the_rows_of_a_runner_s_report(self):
        shop = Path(os.path.abspath("/shop" if os.name != "nt" else "C:/shop"))
        at = {"location": {"file": str(shop / "try/a.spec.js"), "line": 42}}
        plain, timeout = {"message": "\x1b[31mError: not visible\x1b[39m\n\n  Locator: x\n1\n2\n3\n4", **at}, {"message": "Test timeout of 30000ms exceeded."}
        watcher = {"message": "Error: APP ERROR: GET /api answered 400"}
        when = {"startTime": "2026-01-02T03:04:05.000Z", "duration": 1500}
        test = lambda status, *errors, **more: {"status": status, "results": [{**when, "errors": list(errors), **more}]}
        step = lambda title, error=None, *inner: {"title": title, "duration": 100, **({"error": error} if error else {}), "steps": list(inner)}
        held = lambda kind="expect", *inner, **more: {"kind": kind, "title": "", "ended": True, "steps": list(inner), **more}
        cases = {"right": (test("expected"), [("t", True, None, None)]), "skipped": (test("skipped"), [("t", None, "skipped by the step file itself", None)]),
                 "broken": (test("unexpected", plain), [("t", False, "not visible", "try/a.spec.js:42")]),
                 "its place is unknown": (test("unexpected", timeout), [("t", False, "it was not done in 30 s", "try/a.spec.js:7")]),
                 "the cause before the wait": (test("unexpected", timeout, plain), [("t", False, "not visible", "try/a.spec.js:42")]),
                 "the watcher before all": (test("unexpected", timeout, plain, watcher), [("t", False, "APP ERROR: GET /api answered 400", "try/a.spec.js:7")]),
                 "right only at the second try": ({"status": "flaky", "results": [{"errors": [plain]}, when]}, [("t", False, "not visible", "try/a.spec.js:42")]),
                 "steps in a test": (test("unexpected", plain, steps=[step("open"), step("click", plain)]), [("t › open", True, None, None), ("t › click", False, "not visible", "try/a.spec.js:42")]),
                 "broken outside of its steps": (test("unexpected", watcher, steps=[step("open")]), [("t › open", True, None, None), ("t", False, "APP ERROR: GET /api answered 400", "try/a.spec.js:7")]),
                 "it expects to fail": ({**test("expected"), "expectedStatus": "failed"}, [("t", False, "the file itself says that it breaks (test.fail), so nobody can use it", "try/a.spec.js:7")]),
                 "it expects its step to fail": ({**test("expected", plain, steps=[step("open"), step("click", plain)]), "expectedStatus": "failed"}, [("t › open", True, None, None), ("t › click", False, "not visible", "try/a.spec.js:42")]),
                 "a step whose error the file catches": (test("expected", steps=[step("click", plain), step("close")]), [("t › click", False, "not visible", "try/a.spec.js:42"), ("t › close", True, None, None)]),
                 "one inside another": (test("expected", steps=[step("buy", None, step("open"), step("pay", plain))]), [("t › buy › pay", False, "not visible", "try/a.spec.js:42")]),
                 "it went well when repeated": (test("expected", steps=[step("click", plain), step("click"), step("buy", None, step("pay", plain), step("pay"))]), [("t › click", True, None, None), ("t › buy", True, None, None)]),
                 "it broke when repeated": (test("expected", steps=[step("click"), step("click", plain)]), [("t › click", True, None, None), ("t › click", False, "not visible", "try/a.spec.js:42")]),
                 "it skipped itself": (test("expected", steps=[step("open"), step("ask", None, step("wait"))]), [("t › open", True, None, None), ("t › ask › wait", None, "skipped by the step file itself", None)]),
                 "its only step skipped itself": (test("expected", steps=[step("ask", None, step("wait"))]), [("t › ask › wait", None, "skipped by the step file itself", None), ("t", True, None, None)])}
        for name, (one, want) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as out:
                top = Path(out).resolve()
                (top / "try").mkdir(), (top / "try/a.spec.js").write_text("test")
                one = json.loads(json.dumps(one).replace(json.dumps(str(shop))[1:-1], json.dumps(str(top))[1:-1]))
                report = {"suites": [{"title": "a.spec.js", "specs": [], "suites": [{"title": "", "specs": [{"title": "t", "line": 7, "tests": [one]}]}]}]}
                as_noted = lambda steps: [held("step", held(), *as_noted(s.get("steps", [])), title=s["title"], skipped=s["title"] == "wait") for s in steps]
                checks = [{"start": when["startTime"], "steps": [held(), *as_noted(one.get("results", [{}])[-1].get("steps", []))]}]
                got = walk_report.rows("try/a.spec.js", top, walk_report.Did(report, checks, int(one["status"] != "expected" and any(w[1] is False for w in want)), "", out, [CAME]))
                self.assertEqual([(r["step"].removeprefix(" › "), r["ok"], r.get("error"), r.get("where")) for r in got], want)
                self.assertTrue(all(len(r.get("lines", [])) <= walk_report.LINES for r in got))

    def test_a_pass_needs_a_check_that_held(self):
        """(the steps in Playwright's report, what walk_steps.cjs noted, the rows): `x` is an `expect` that held, `bad` one that failed."""
        x = {"kind": "expect", "title": "", "ended": True}
        bad, open_ = {**x, "error": {"message": "Error: no"}}, {**x, "ended": False}
        step = lambda title, *inner, **more: {"kind": "step", "title": title, "ended": True, "steps": list(inner), **more}
        hook = lambda *inner: {"kind": "hook", "title": "", "ended": True, "steps": list(inner)}
        nothing = lambda what: f"{what} checks nothing: {walk_report.SEE}"
        cases = {"a check that held": ([], [x], [("t", True, None)]), "none at all": ([], [], [("t", None, nothing("it"))]), "only in a hook": ([], [hook(x)], [("t", None, nothing("it"))]),
                 "swallowed": ([], [bad], [("t", False, "no")]), "swallowed, and right afterwards at the same place": ([], [bad, x], [("t", False, "no")]), "swallowed in a hook": ([], [hook(bad), x], [("t", False, "no")]),
                 "not waited for": ([], [x, open_], [("t", None, "it began a check and did not wait for it: is an await missing?")]),
                 "in each step": (["a", "b"], [step("a", x), step("b", step("c", x))], [("t › a", True, None), ("t › b", True, None)]),
                 "not in the second": (["a", "b"], [step("a", x), step("b"), x], [("t › a", True, None), ("t › b", None, nothing("step 2"))]),
                 "not in one inside another": (["a"], [step("a", step("b", x), step("c"))], [("t › a › c", None, nothing("it"))]),
                 "in a step of a hook": ([], [hook(step("a", x)), x], [("t", True, None)]), "not in a step of a hook": ([], [hook(step("a")), x], [("t", True, None), ("t › a", None, nothing("it"))]),
                 "not waited for in a step of a hook": ([], [hook(step("a", open_)), x], [("t", True, None), ("t › a", None, "it began a check and did not wait for it: is an await missing?")]),
                 "a step of a hook broke, swallowed": ([], [hook(step("a", x, error={"message": "Error: no"})), x], [("t", False, "no")]),
                 "a step of a hook skipped, a check outside": ([], [hook(step("a", skipped=True)), x], [("t", True, None), ("t › a", None, "skipped by the step file itself")]),
                 "swallowed in a step": (["a", "b"], [step("a", x), step("b", step("c", bad, x))], [("t › a", True, None), ("t › b › c", False, "no")]),
                 "swallowed between the steps": (["a"], [step("a", x), bad], [("t › a", True, None), ("t", False, "no")]),
                 "not waited for between the steps": (["a"], [step("a", x), open_], [("t › a", True, None), ("t", None, "it began a check and did not wait for it: is an await missing?")]),
                 "swallowed in a step that is repeated": (["a", "a"], [step("a", bad), step("a", x)], [("t › a", False, "no"), ("t › a", True, None)]),
                 "all skipped, a check outside": (["a"], [step("a", skipped=True), x], [("t › a", None, "skipped by the step file itself"), ("t", True, None)]),
                 "all skipped, none outside": (["a"], [step("a", skipped=True)], [("t › a", None, "skipped by the step file itself"), ("t", None, nothing("it"))]),
                 "it does not fit the report": (["a"], [x], [("t › a", None, walk_report.NO_WORD)]), "nobody noted it": (["a"], None, [("t › a", None, walk_report.NO_WORD)])}
        for name, (titles, noted, want) in cases.items():
            with self.subTest(name), tempfile.TemporaryDirectory() as top:
                (Path(top) / "a.spec.js").write_text("x")
                start = datetime.datetime.fromtimestamp(CAME - 1, datetime.timezone.utc).isoformat()
                errors = {"a": {"error": {"message": "Error: no"}}} if "repeated" in name else {}
                steps = [{"title": y, **(errors.pop(y, {}))} for y in titles]
                report = {"suites": [{"title": "a", "specs": [{"title": "t", "line": 1, "tests": [{"status": "expected", "results": [{"startTime": start, "steps": steps}]}]}]}]}
                got = walk_report.rows("a.spec.js", Path(top), walk_report.Did(report, [{"worker": 0, "start": start, "steps": noted}] if noted is not None else [], 0, "", ".none", [CAME]))
                self.assertEqual([(r["step"].removeprefix(" › "), r["ok"], r.get("error")) for r in got], want)
                self.assertEqual(walk_report.verdict(got), "FAIL" if any(w[1] is False for w in want) else "PASS" if all(w[1] for w in want) else "PARTLY" if name.endswith("outside") and "none" not in name else "UNJUDGED")

    def test_what_nobody_can_judge(self):
        """(the file, its tests, when the browser was at the copy, the rows). A test: (title, begin, worker, its steps), each with a check that held."""
        two = "test('see', async () => {});\ntest('buy', async () => {\n  await test.step('pay', async () => {});\n});\n"
        see, buy = ("see", 0, 0, ()), ("buy", 2, 0, ("pay",))
        ok, only = [("see", True, ""), ("buy › pay", True, "")], "it has an .only"
        cases = {"all seen": (two, (see, buy), (0.5, 2.5), ok), "one was not there": (two, (see, buy), (0.5, 1.5), [ok[0], ("buy › pay", None, "nobody saw its browser at the copy")]),
                 "it does not say when": (two, (("see", None, 0, ()), buy), (0.5, 2.5), [("see", None, "does not say when it ran"), ("buy › pay", None, "does not say when it ran")]),
                 "side by side": (two, (see, ("buy", 0.5, 1, ("pay",))), (0.7,), [("see", None, "walk with --workers=1"), ("buy › pay", None, "walk with --workers=1")]),
                 "an only": (two.replace("test('see'", "test.only('see'"), (see,), (0.5,), [ok[0], ("buy", None, "the report knows nothing of it"), ("a.spec.js", None, only)]),
                 "an only of a kind of its own": ("for (const x of all) test.describe.only(x.name, () => {});", (see,), (0.5,), [ok[0], ("a.spec.js", None, only)]),
                 "a step in a hook": ("test.beforeEach(async () => { await test.step('open', go); });\n" + two, (see, buy), (0.5, 2.5), ok),
                 "one that is no more": ("  // test.only('old', async () => {});\ngo(); // await test.step('older', go);\n" + two, (see, buy), (0.5, 2.5), ok),
                 "a step that nobody came to": (two, (see, buy[:3] + ((),)), (0.5, 2.5), [ok[0], ("buy", True, ""), ("pay", None, "nobody came to it")]),
                 "steps in a loop": ("for (const x of all) test(`see ${x}`, async () => { for (const y of x) await test.step(`it\\'s ${y}`, async () => {}); });", (("see 1", 0, 0, ("it's a", "it's b")),), (0.5,), [("see 1 › it's a", True, ""), ("see 1 › it's b", True, "")]),
                 "steps from an empty list": (two + "for (const x of []) await test.step(x.name, x.go);", (see, buy), (0.5, 2.5), [*ok, ("a.spec.js", None, "it makes a step from a list")]),
                 "steps from an empty list, a name with a plus": (two + "for (const x of []) await test.step('see ' + x, go);", (see, buy), (0.5, 2.5), [*ok, ("a.spec.js", None, "it makes a step from a list")]),
                 "tests from an empty list": (two + "for (const x of []) test(x.name, async () => {});", (see, buy), (0.5, 2.5), [*ok, ("a.spec.js", None, "it makes a test from a list")]),
                 "tests from a list": (two + "for (const x of all) test(x.name, async () => {}); if (/a/.test(url)) go();", (see, buy, ("sell", 4, 0, ())), (0.5, 2.5, 4.5), [*ok, ("sell", True, "")]),
                 "a skip that did not happen": (two.replace("{});\n});", "step.skip(!x, 'why'));\n});"), (see, buy), (0.5, 2.5), ok)}
        with tempfile.TemporaryDirectory() as top:
            for name, (text, tests, came, want) in cases.items():
                with self.subTest(name):
                    (Path(top) / "a.spec.js").write_text(text)
                    result = lambda at, worker, steps: {**({"startTime": datetime.datetime.fromtimestamp(CAME + at, datetime.timezone.utc).isoformat()} if at is not None else {}), "duration": 1, "parallelIndex": worker, "steps": [{"title": x} for x in steps]}
                    report = {"suites": [{"title": "a.spec.js", "specs": [{"title": x, "line": 1, "tests": [{"status": "expected", "expectedStatus": "passed", "results": [result(*more)]}]} for x, *more in tests]}]}
                    x = {"kind": "expect", "title": "", "ended": True}
                    checks = [{"worker": 0, "start": r.get("startTime"), "steps": [x, *({"kind": "step", "title": s["title"], "ended": True, "steps": [x]} for s in r["steps"])]} for spec in report["suites"][0]["specs"] for r in spec["tests"][0]["results"]]
                    if name == "a step in a hook":
                        checks[0]["steps"].insert(0, {"kind": "hook", "title": "", "ended": True, "steps": [{"kind": "step", "title": "open", "ended": True, "steps": [x]}]})
                    got = walk_report.rows("a.spec.js", Path(top), walk_report.Did(report, checks, 0, "", ".none", [CAME + x for x in came]))
                    self.assertEqual([(r["step"].removeprefix(" › "), r["ok"]) for r in got], [x[:2] for x in want])
                    for r, (*_, why) in zip(got, want):
                        self.assertIn(why, r.get("error", ""))
                    self.assertEqual(walk_report.verdict(got), "PASS" if all(x[1] for x in want) else "PARTLY" if name == "a step that nobody came to" else "UNJUDGED")

    def test_what_a_command_without_a_step_said(self):
        """(its report, exit code, output, is it broken or can nobody judge it, the reason). Never a pass."""
        cases = ((None, 0, "3 passed", None, "left no report"), (None, 0, "2 skipped", None, "left no report"), (None, 1, "a\nTraceback\n  File x\nAssertionError: no basket\nend", False, "no basket"),
                 (None, 1, "E   ValueError: x\n1 failed", False, "E   ValueError: x"), (None, 2, "one\nnot there", False, "not there"), (None, 1, "", False, "it printed nothing"),
                 (None, 1, "npm error npx canceled due to missing packages\nnpm error A complete log of this run can be found in: x", None, "is it installed? (npm error npx canceled"),
                 ({"suites": [], "errors": [{"message": "SyntaxError: x"}]}, 1, "", False, "x"), ({"suites": []}, 0, "", None, "no step in the file"),
                 ({"suites": [], "errors": [{"message": "Error: No tests found"}]}, 1, "", None, "no step in the file"))
        with tempfile.TemporaryDirectory() as top:
            (Path(top) / "a.txt").write_text("x"), (Path(top) / "empty.txt").write_text(" \n")
            for report, code, said, ok, why in cases:
                with self.subTest(said=said, report=report):
                    (row,) = walk_report.rows("a.txt", Path(top), walk_report.Did(report, [], code, said, ".none", []))
                    self.assertEqual((row["ok"], row.get("unsure", False)), (ok, ok is None))
                    self.assertTrue(row["error"].endswith(why) if ok is False else why in row["error"], row["error"])
            self.assertIn("the file is empty", walk_report.rows("empty.txt", Path(top), walk_report.Did(None, [], 0, "", ".none", []))[0]["error"])

    @unittest.skipIf(not shutil.which("node"), "no node")
    def test_what_playwright_did_is_written_down_for_the_judge(self):
        """`walk_steps.cjs`, as Playwright calls it. Only its line tells of a check that failed where the file of steps went on all the same."""
        with tempfile.TemporaryDirectory() as folder:
            steps = [{"category": "test.step", "title": "buy", "duration": 5, "steps": [
                         {"category": "expect", "title": "is there", "duration": 3, "error": {"message": "gone", "stack": "x"}, "location": {"line": 3},
                          "steps": [{"category": "pw:api", "title": "look", "duration": 1, "steps": []}]}]},
                     {"category": "pw:api", "title": "go", "duration": 1, "steps": [{"category": "expect", "title": "cut off", "duration": -1, "steps": []}]},
                     {"category": "test.step", "title": "later", "duration": 0, "annotations": [{"type": "skip"}], "steps": []},
                     {"category": "test.step", "title": "broken", "duration": 0, "annotations": [{"type": "fixme"}], "steps": []},
                     {"category": "fixture", "title": "page", "duration": 1, "steps": []}]
            call = "new (require(process.argv[1]))().onTestEnd({}, { workerIndex: 2, startTime: new Date(0), steps: JSON.parse(process.argv[2]) })"
            subprocess.run(["node", "-e", call, str(CORE / "walk/walk_steps.cjs"), json.dumps(steps)], check=True, env={**os.environ, "WALK_CHECKS": str(Path(folder) / "checks")}, **ALONE)
            step = lambda kind, title, ended=True, skipped=False, steps=(), **more: {"kind": kind, "title": title, "ended": ended, **more, "skipped": skipped, "steps": [*steps]}
            self.assertEqual([json.loads(x) for x in (Path(folder) / "checks").read_text(encoding="utf-8").splitlines()], [{"worker": 2, "start": "1970-01-01T00:00:00.000Z", "steps": [
                step("step", "buy", steps=[step("expect", "is there", error={"message": "gone", "location": {"line": 3}})]), step("expect", "cut off", ended=False),
                step("step", "later", skipped=True), step("step", "broken", skipped=True), step("hook", "page")]}])

    def test_the_verdict(self):
        row = lambda file, ok, error="": {"file": file, "ok": ok, "error": error}
        a, skipped, unsure = row("a", True), {**row("b", None, "skipped"), "step": "buy"}, {**row("a", None, "x"), "unsure": True}
        self.assertEqual(walk_report.why([a, *[skipped] * 5]), f"walked, but for: {'; '.join(['buy (skipped)'] * 3)}; and 2 more")
        for rows, want in (([a], "PASS"), ([a, skipped], "PARTLY"), ([skipped], "UNJUDGED"), ([skipped, row("a", False)], "FAIL"), ([a, skipped, unsure], "UNJUDGED"), ([a, unsure], "UNJUDGED"), ([unsure, row("b", False)], "FAIL"), ([], "UNJUDGED")):
            self.assertEqual(walk_report.verdict(rows), want, rows)
        for steps, verdict, want in (([a], "PASS", "all steps ok (1 ok,"), ([a, skipped], "PARTLY", "no pass (1 ok, 0 broken, 1 not walked)"), ([row("a", False)], "FAIL", "BROKEN"), ([a], "FAIL", "did not get to its end")):
            self.assertIn(want, walk.line({"job": "x", "head": "0" * 40, "at": "", "verdict": verdict, "why": "", "steps": steps}))

    def test_the_reason_in_plain_words(self):
        """What Playwright says, and what the owner reads."""
        expect = lambda what, *more: "\n".join([f"Error: expect(locator).{what}(expected) failed", "", *more, "Timeout:  500ms", "", "Call log:", "  - waiting for locator('h1')"])
        h1 = "Locator:  locator('h1')"
        cases = ((expect("toBeVisible", "Locator: getByText('Pay now')", "Expected: visible", "Error: element(s) not found"), '"Pay now" is not on the page'),
                 (expect("toHaveText", "Locator: getByRole('button', { name: 'Buy' })", 'Expected: "x"', "Error: element(s) not found"), 'the button "Buy" is not on the page'),
                 (expect("toBeVisible", h1, "Expected: visible", "Received: hidden"), "`h1` is on the page, but hidden"), (expect("toBeVisible", h1, "Expected: visible", "Received: undefined"), "expect(locator).toBeVisible(expected) failed"), (expect("not.toBeVisible", h1, "Expected: not visible", "Received: visible"), "`h1` is still on the page"),
                 (expect("toHaveText", h1, 'Expected: "Shop"', 'Received: "Stop"'), '`h1` is "Stop", not "Shop"'), (expect("toContainText", h1, 'Expected substring: "Shop"', 'Received string:    "None"'), '`h1` is "None", without "Shop"'),
                 (expect("toHaveCount", h1, "Expected: 3", "Received: 1"), "`h1` is there 1×, not 3×"), ('Error: expect(page).toHaveTitle(expected) failed\nExpected: "Shop"\nReceived: ""', 'the page\'s title is "", not "Shop"'),
                 ("TimeoutError: locator.click: Timeout 500ms exceeded.\nCall log:\n  - waiting for getByLabel('Name')", 'waited 0.5 s for the field "Name" to click it, in vain'), ("Test timeout of 1500ms exceeded.", "it was not done in 1.5 s"),
                 ("Error: page.goto: net::ERR_CONNECTION_REFUSED at http://127.0.0.1:1/x\nCall log:", "the page http://127.0.0.1:1/x does not open (ERR_CONNECTION_REFUSED)"),
                 ("Error: expect(received).toBe(expected) // Object.is equality\nExpected: 3\nReceived: 2", "a value is 2, not 3"), ("Error: APP ERROR: GET /api answered 400", "APP ERROR: GET /api answered 400"))
        for said, want in cases:
            self.assertEqual(walk_report.plain(walk_report._lines(said)), want)
        missing = walk_report._said({"message": "Error: browserType.launch: Executable doesn't exist at /x\n╔═╗"}, "a.js:1", Path("."))
        self.assertEqual((missing["ok"], "run `npx playwright install`" in missing["error"]), (None, True))


class Hidden(World):
    def test_main_and_a_job_are_walked_by_what_the_hidden_folder_says(self):
        """The kit's settings lie there and nowhere else, the app and its steps in the project. A walk that looked for them in the project
        found none, and said that all was well."""
        home, lane = self.top / common.HIDDEN, self.top / common.HIDDEN / "jobs/a"
        home.mkdir(), (self.top / ".kit").rename(home / ".kit")
        (self.top / ".git/info/exclude").write_text(f"/{common.HIDDEN}/\n", encoding="utf-8")
        head = self.commit("the kit's own files went")
        subprocess.run(["git", "init", "-q", "-b", "main", str(home)], check=True)
        self.git("worktree", "add", "-q", "-b", "a", str(lane))
        walk_copy.write(home / ".work/a/batch.json", {"id": "a", "kind": "build", "plan": None, "title": "a", "branch": "a", "base": head, "tree": lane.as_posix(), "touch": ["src/"], "at": "2026-01-01T20:00:00"})
        self.addCleanup(os.chdir, os.getcwd())
        for here, what, out in ((self.top, "main", "app"), (home, "main", "app"), (home, "a", "a"), (lane, "a", "a")):
            with self.subTest(what, here=here.name), mock.patch.object(walk, "turns_folder", lambda: self.turns), contextlib.redirect_stdout(io.StringIO()) as said, contextlib.redirect_stderr(io.StringIO()):
                (home / ".work" / out / "walk.json").unlink(missing_ok=True)
                os.chdir(here)
                self.assertEqual(cli.main(["walk", what]), 0)
                v = walk_copy.read(home / ".work" / out / "walk.json")
                self.assertEqual(v and (v["head"], v["verdict"]), (head, "PASS"), said.getvalue())


if __name__ == "__main__":
    unittest.main()
