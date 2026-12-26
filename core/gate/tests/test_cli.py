"""`kit gate` as it is called, in a scratch project with the gate in it: whose `ci.json` counts, and the forward."""
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Repo, core, gate_ship, gate_slots, lock

GATE = Path(__file__).resolve().parents[1]
PY = f'"{sys.executable}"'


def ci(script: str, **more) -> str:
    return json.dumps({"parts": [{"name": "unit", "cmd": f"{PY} {script}", "paths": ["*"], "junit": "out.xml"}],
                       "cpu_slots": 0, "cache": False, **more})


def suite(red: bool) -> str:
    """A test command that writes its report: one test, `t::a`."""
    body = '<failure message="broken"/>' if red else ""
    return (f"open('out.xml', 'w').write('<testsuite><testcase classname=\"t\" name=\"a\">{body}</testcase></testsuite>')\n"
            f"raise SystemExit({int(red)})\n")


class Project(unittest.TestCase):
    """One scratch project for a class; each row makes a lane of its own."""
    BRANCH = "main"

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.main = Repo(cls.root / "main")
        cls.main.git("symbolic-ref", "HEAD", f"refs/heads/{cls.BRANCH}")
        shutil.copytree(GATE, cls.main.root / "kit/gate", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        shutil.copy(GATE.parent / "common.py", cls.main.root / "kit")
        shutil.copy(GATE.parent / "kit.py", cls.main.root / "kit")
        for part in ("roles", "engine", "deploy", "find"):  # `ship` asks the first two whose words it goes by, and `roles` needs the third; `find` hides passwords in a red log
            shutil.copytree(GATE.parent / part, cls.main.root / "kit" / part, ignore=shutil.ignore_patterns("tests", "__pycache__"))
        cls.main.commit("start", {".gitignore": "kit/\n.work/\n", "t.py": suite(False), ".kit/ci.json": ci("t.py")})

    def lane(self, name: str, files: dict) -> Repo:
        tree = self.root / name
        self.main.git("worktree", "add", "-q", "-b", name, str(tree), "main")
        lane = Repo.__new__(Repo)
        lane.root = tree
        for path in [f for f, text in files.items() if text is None]:
            lane.git("rm", "-q", path)
        lane.commit(name, {f: text for f, text in files.items() if text is not None})
        return lane

    def gate(self, cwd: Path, *words, **env) -> tuple[int, str, str]:
        done = subprocess.run([*self.kit(), *words], cwd=cwd, capture_output=True, input="typed", text=True,
                              encoding="utf-8", timeout=120, env={**os.environ, **env})
        return done.returncode, done.stdout, done.stderr

    def kit(self) -> list[str]:
        return [sys.executable, "-I", "-X", "utf8", str(self.main.root / "kit/gate/cli.py")]


class WhoseCi(Project):
    def test_a_lanes_commands_are_its_own_its_excuses_are_mains(self):
        listed = json.dumps({"reds": [{"part": "unit", "test": "t::a", "kind": "red", "machines": ["any"], "why": "x",
                                       "source": "x"}]})
        start = self.main.git("rev-parse", "main")
        for name, files, code, out, err in (
                ("renamed", {"t.py": None, "new.py": suite(False), ".kit/ci.json": ci("new.py")}, 0, " GREEN ", ""),
                ("its-own-red-listed", {"t.py": suite(True), ".kit/known-reds.json": listed}, 1, " NEW-RED ", ""),
                ("no-ci-json", {".kit/ci.json": None}, 0, " GREEN ", "no .kit/ci.json: main's is used"),
                ("broken", {".kit/ci.json": "{"}, 6, " PRECHECK - .kit/ci.json: ", "")):
            with self.subTest(name):
                lane = self.lane(name, files)
                got = self.gate(lane.root, "run", "HEAD")
                self.assertEqual(got[0], code, got)
                self.assertIn(out, got[1])
                self.assertIn(err, got[2])
                path = self.main.root / f".work/ci/{lane.git('rev-parse', 'HEAD')[:8]}.json"
                self.assertEqual(path.exists(), code != 6)
                if code != 6:  # `since`, a sha, also when `base` is a word that moves
                    result = json.loads(path.read_text(encoding="utf-8"))
                    self.assertEqual((result["base"], result["since"]), ("main", start))
        with self.subTest("the same red listed in main's checkout"):
            (self.main.root / ".kit/known-reds.json").write_text(listed, encoding="utf-8")
            self.addCleanup((self.main.root / ".kit/known-reds.json").unlink)
            code, out, _ = self.gate(self.root / "its-own-red-listed", "run", "HEAD")
            self.assertEqual((code, " KNOWN-RED " in out), (0, True), out)

    def test_a_list_that_cannot_be_read_ends_it_before_any_part(self):
        lane, ran = self.lane("lists", {"t.py": "import os\nopen(os.environ['RAN'], 'w').close()\n"}), self.root / "ran"
        for name, text, said in (("blind-ok.json", "{", "cannot be read"), ("blind-ok.json", '{"blind": [{"id": "a"}, {"reason": "x"}]}', "entry 2 of `blind` in "),
                                 ("known-reds.json", "[]", "cannot be read"), ("known-reds.json", '{"reds": [{"part": "unit"}]}', "entry 1 of `reds` in ")):
            with self.subTest(name=name, text=text):
                path = self.main.root / ".kit" / name
                path.write_text(text, encoding="utf-8")
                try:
                    code, out, err = self.gate(lane.root, "run", "HEAD", RAN=str(ran))
                finally:
                    path.unlink()
                self.assertEqual((code, f".kit/{name}" in err, said in err, "Traceback" in err, ran.exists()), (2, True, True, False, False), out + err)

    def test_a_red_that_is_open_is_in_every_answer(self):
        """The part is not the diff's: a gate by hand that leaves it out, `wait`, `status`, the next gate, and a gate for
        which the part is gone."""
        parts = [{"name": "unit", "cmd": f"{PY} t.py", "paths": ["src/*"], "junit": "out.xml"},
                 {"name": "lint", "cmd": f'{PY} -c ""', "paths": ["*"]}]
        lane = self.lane("open-red", {"t.py": suite(True), ".kit/ci.json": json.dumps({"parts": parts, "cache": False})})
        gone = self.root / "gone.json"
        gone.write_text(json.dumps({"parts": parts[1:]}), encoding="utf-8")
        for words, code, says in (
                (("run",), 0, " GREEN "), (("run", "HEAD", "--only", "unit"), 1, " NEW-RED "),
                (("run", "HEAD", "--parts", "lint"), 1, " NOT-GREEN: "), (("wait",), 1, " NOT-GREEN: "),
                (("status",), 1, " NOT-GREEN: "), (("--config", str(gone), "run"), 6, " PRECHECK - "),
                (("run",), 1, " NEW-RED ")):
            with self.subTest(" ".join(words[:4:2])):
                got = self.gate(lane.root, *words)
                self.assertEqual((got[0], says in got[1].splitlines()[0]), (code, True), got)

    def test_which_keys_a_commit_sets(self):
        """A key's value in main, in the commit and on this machine (None: not there), and the one that counts."""
        own = self.root / "machine.json"
        config = {**core.DEFAULTS, "main": str(self.main.root)}

        def of_commit(text, **mains):
            shown = subprocess.CompletedProcess([], 0, text, "")
            with mock.patch.object(core, "run", return_value=shown):
                return core.of_commit({**config, **mains}, "a" * 40, str(own))
        for key, mains, commits, machines, want in (
                ("gate_slots", 2, 9, None, 2), ("ship", {"deploy": "a"}, {"deploy": "b"}, None, {"deploy": "a"}),
                ("stop_reds", 5, 7, None, 7), ("stop_reds", 5, 7, 3, 3),
                ("precheck", "a", None, None, core.DEFAULTS["precheck"]), ("setup", "a", None, None, None),
                ("docker", {"service": "a"}, {"service": "b"}, {"x": 1}, {"service": "b", "x": 1})):
            with self.subTest(key=key, commits=commits, machines=machines):
                own.write_text(json.dumps({key: machines} if machines else {}), encoding="utf-8")
                text = json.dumps({"parts": [], **({key: commits} if commits else {})})
                self.assertEqual(of_commit(text, **{key: mains}).get(key), want)
        for text in ("", "{}", "[]", '{"parts": {}}'):
            with self.subTest(text), self.assertRaises(ValueError):
                of_commit(text, parts=[{"name": "unit"}])
            self.assertEqual(of_commit(text)["parts"], [])  # main names none either: the same as an empty list

    def test_the_end_of_a_gate_ends_what_it_started(self):
        """A part whose command starts two more processes; the gate is stopped as Ctrl+C does, its time is up, or it is
        killed by the pid in its `gate.pid`. Within seconds none of them is left."""
        # a file each: when two programs append to one at the same moment, Windows can lose a line
        child = "import os,time;open(os.environ['PIDS']+'.'+str(os.getpid()),'w').close();time.sleep(25)"
        lane = self.lane("slow", {"t.py": "import subprocess, sys\n"
                                          f"subprocess.Popen([sys.executable, '-c', {child!r}])\n"
                                          f"subprocess.run([sys.executable, '-c', {child!r}])\n"})
        sha = lane.git("rev-parse", "HEAD")
        pressed = """import _thread, os, sys, threading, time
def press():
    while not os.path.exists(os.environ['PIDS'] + '.stop'):
        time.sleep(0.1)
    if 'ctrl-c' in os.environ['PIDS']:
        _thread.interrupt_main()
    elif 5.4 < (sys.modules['lock'].END_AT[0] - time.time()) / 3600 <= 5.5:
        sys.modules['lock'].END_AT[0] = 0
threading.Thread(target=press, daemon=True).start()
sys.path.insert(0, sys.argv.pop(1))
import cli
sys.exit(cli.main(sys.argv[1:]))"""
        py, own = [sys.executable, "-I", "-X", "utf8"], str(self.main.root / "kit/gate")
        for name, start in (("ctrl-c", [*py, "-c", pressed, own]), ("time-up", [*py, "-c", pressed, own]),
                            ("killed", self.kit())):
            with self.subTest(name):
                pids = self.root / f"{name}.pids"
                gate = subprocess.Popen([*start, "run", sha], cwd=lane.root, env={**os.environ, "PIDS": str(pids)},
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.addCleanup(gate.stdout.close)

                def there():
                    return [(f"pid {p.suffix[1:]}", p.stat().st_mtime) for p in self.root.glob(f"{name}.pids.[0-9]*")]
                if not self.until(lambda: len(there()) == 2, 30):
                    gate.kill()  # else the next row finds a gate of this commit that still runs, and is red by this one
                    try:
                        said = gate.communicate(timeout=30)[0].decode("utf-8", "replace")
                    except subprocess.TimeoutExpired:
                        said = "(nothing came within 30 s)"
                    self.fail(f"the part did not start: {len(there())} of its 2 programs. The gate said: {said}")
                running = there()
                if name == "killed":
                    pid = core.PID.search((self.main.root / f".work/ci/{sha[:8]}/gate.pid").read_text(encoding="utf-8"))
                    os.kill(int(pid[1]), signal.SIGTERM)  # on Windows no signal: it ends that process, at once
                else:
                    pids.with_name(pids.name + ".stop").touch()
                self.assertTrue(self.until(lambda: all(lock.gone(*x) for x in running), 10), "still running")
                code = gate.wait(20)
                if name != "killed":
                    self.assertEqual(code, 3)
                    self.assertIn(f"GATE {sha[:8]} STOPPED", gate.stdout.read().decode())
                    self.assertEqual((self.main.root / f".work/ci/{sha[:8]}.json").exists(), name == "time-up")

    def test_what_an_ended_part_left_running_goes_with_the_gate(self):
        """The first part leaves a process and is done; the second waits. At the gate's end, by its time, by a cancel or
        by itself, both are gone, and not before the second part ran."""
        left = ("import os, subprocess, sys\nfolder = os.environ['PIDS']\n"
                "with open(os.path.join(folder, 'left.txt'), 'w') as out:\n"
                "    p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'], stdin=subprocess.DEVNULL,\n"
                "                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)\n    out.write(str(p.pid))\n")
        waits = ("import os, time\nfolder = os.environ['PIDS']\nopen(os.path.join(folder, 'in.txt'), 'w').close()\n"
                 "while not os.path.exists(os.path.join(folder, 'go.txt')):\n    time.sleep(0.1)\n")
        parts = [{"name": n, "cmd": f"{PY} {n}.py", "paths": ["*"]} for n in ("left", "waits")]
        lane = self.lane("left", {"left.py": left, "waits.py": waits,
                                  ".kit/ci.json": json.dumps({"parts": parts, "cpu_slots": 0, "cache": False})})
        sha = lane.git("rev-parse", "HEAD")
        for name, code in (("done", 0), ("cancel", None)):
            with self.subTest(name):
                folder = self.root / f"{name}-pids"
                folder.mkdir()
                gate = subprocess.Popen([*self.kit(), "run", sha], cwd=lane.root, env={**os.environ, "PIDS": str(folder)},
                                        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
                self.addCleanup(gate.stdout.close)
                self.addCleanup((folder / "go.txt").touch)  # the second part waits for it, also when this test fails
                self.assertTrue(self.until((folder / "in.txt").exists, 30), "the second part did not start")
                child = f"pid {(folder / 'left.txt').read_text()}", (folder / "left.txt").stat().st_mtime
                self.assertFalse(lock.gone(*child), "it ended before the gate")
                if name == "cancel":
                    got = self.gate(lane.root, "cancel", sha)
                    self.assertEqual((got[0], " CANCELLED: " in got[1]), (0, True), got)
                else:
                    (folder / "go.txt").touch()
                said = gate.communicate(timeout=30)[0].decode()
                self.assertEqual(gate.returncode if code is not None else None, code, said)
                self.assertTrue(self.until(lambda: lock.gone(*child), 5), "still running")

    @staticmethod
    def until(true, seconds: float) -> bool:
        end = time.monotonic() + seconds
        while not (got := true()) and time.monotonic() < end:
            time.sleep(0.1)
        return bool(got)


def link(at: Path, to: Path) -> None:
    """A link to the folder `to`; on Windows a junction, which needs no rights."""
    if os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(to), str(at))
    else:
        at.symlink_to(to, target_is_directory=True)


class Checkout(Project):
    def test_an_only_run_beside_the_whole_gate_of_one_sha(self):
        """The whole gate's part waits until the `--only` run has ended, then looks for the files of its commit."""
        hold = ("import os, time\nat = os.environ.get('HOLD')\nif at:\n    open(at + '.in', 'w').close()\n"
                "    while not os.path.exists(at + '.go'):\n        time.sleep(0.1)\n"
                "    assert os.path.exists('seen.txt') and os.path.exists('t.py')\n")
        lane = self.lane("both", {"t.py": hold + suite(False), "seen.txt": "x"})
        sha, at = lane.git("rev-parse", "HEAD"), self.root / "hold"
        whole = subprocess.Popen([*self.kit(), "run", sha], cwd=lane.root, env={**os.environ, "HOLD": str(at)},
                                 stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(whole.stdout.close)
        try:
            self.assertTrue(WhoseCi.until(at.with_name("hold.in").exists, 30), "the part did not start")
            code, out, err = self.gate(lane.root, "run", sha, "--only", "unit")
        finally:
            at.with_name("hold.go").touch()
        self.assertEqual((code, " GREEN " in out), (0, True), out + err)
        said = whole.communicate(timeout=60)[0].decode()
        self.assertEqual((whole.returncode, " GREEN " in said), (0, True), said)
        self.assertEqual(sorted(p.name for p in (self.main.root / ".work/ci/src").iterdir()), [])

    def test_a_part_without_tests_whose_files_went_is_not_green(self):
        lint = json.loads(ci("lint.py"))
        lint["parts"][0].pop("junit")
        for name, gone, code, said in (("nothing", "", 0, " GREEN "), ("a file", "os.remove('seen.txt')", 1, "seen.txt"),
                                       ("the checkout", "[os.remove(f) for f in os.listdir('.') if os.path.isfile(f)]", 1,
                                        "all of it")):
            with self.subTest(name):
                lane = self.lane(name.replace(" ", "-"), {".kit/ci.json": json.dumps(lint), "seen.txt": "x",
                                                          "lint.py": f"import os\n{gone}\n"})
                got = self.gate(lane.root, "run", "HEAD")
                self.assertEqual((got[0], said in got[1]), (code, True), got)

    def test_the_checkout_is_the_commits_whole_tree(self):
        """The main tree shows some folders only (a sparse checkout), or git shows another commit in this one's place."""
        lint = json.loads(ci("lint.py"))
        lint["parts"][0].pop("junit")
        lane = self.lane("whole", {".kit/ci.json": json.dumps(lint), "web/x.js": "BAD",
                                   "lint.py": "import pathlib, sys\nsys.exit('BAD' in pathlib.Path('web/x.js').read_text()\n"
                                              "         if pathlib.Path('web').exists() else 0)\n"})
        bad = lane.git("rev-parse", "HEAD")
        lane.git("reset", "-q", "--soft", "HEAD^")
        good = lane.commit("good", {"web/x.js": "fine"})
        self.addCleanup(self.main.git, "sparse-checkout", "disable")
        for name, before in (("sparse", lambda: self.main.git("sparse-checkout", "set", ".kit")),
                             ("replaced", lambda: (self.main.git("sparse-checkout", "disable"), self.main.git("replace", bad, good)))):
            with self.subTest(name):
                before()
                code, out, err = self.gate(self.main.root, "run", bad, "--base", "main")
                self.assertEqual((code, " NEW-RED " in out), (1, True), out + err)

    def test_a_checkout_that_lacks_a_file_is_refused(self):
        config, sha = {**core.DEFAULTS, "main": str(self.main.root)}, self.main.git("rev-parse", "HEAD")
        with mock.patch.object(gate_slots, "missing", lambda *a: "t.py"), self.assertRaises(SystemExit) as said:
            gate_slots.export(sha, config, "lacks")
        self.assertIn("t.py", str(said.exception))
        self.assertFalse((self.main.root / ".work/ci/src/lacks").exists())

    def test_a_lane_whose_folder_is_away_keeps_its_work(self):
        """A drive not plugged in, here a folder renamed: git's data of that lane, its staged work, stays; the gate's own
        entry goes, also when only the entry is left of a gate that was killed."""
        lane, config = self.lane("away", {"t.py": suite(False)}), {**core.DEFAULTS, "main": str(self.main.root)}
        (lane.root / "staged.txt").write_text("a day of work", encoding="utf-8")
        lane.git("add", "staged.txt")
        lane.root.rename(self.root / "elsewhere")
        sha = self.main.git("rev-parse", "HEAD")
        try:
            self.assertEqual(self.gate(self.main.root, "run", sha, "--only", "unit")[0], 0)
            shutil.rmtree(gate_slots.export(sha, config, "killed"))
            gate_slots.remove(gate_slots.export(sha, config, "killed"))
        finally:
            (self.root / "elsewhere").rename(lane.root)
        self.assertEqual(lane.git("diff", "--cached", "--name-only"), "staged.txt")
        self.assertNotIn(".work/ci/src", self.main.git("worktree", "list", "--porcelain"))

    def test_what_a_link_points_at_is_never_deleted(self):
        """Links in a run's folder and in a left checkout, the checkout itself a link, a file that is read-only."""
        config, sha = {**core.DEFAULTS, "main": str(self.main.root)}, self.main.git("rev-parse", "HEAD")
        ours, logs = self.root / "ours", self.root / "logs"
        ours.mkdir()
        (ours / "work.txt").write_text("a day of work", encoding="utf-8")
        tree = self.main.root / ".work/ci/src/x"

        def logs_cleared():
            (logs / "deep").mkdir(parents=True)
            link(logs / "straight", ours)
            link(logs / "deep/er", ours)
            gate_ship.clear(logs)
            return list(logs.iterdir())

        def checkout_left():
            gate_slots.export(sha, config, "x")
            (tree / "sub").mkdir()
            link(tree / "sub/modules", ours)
            (tree / "sub/fixed").write_text("x", encoding="utf-8")
            (tree / "sub/fixed").chmod(stat.S_IREAD)
            if os.name != "nt":
                (tree / "sub").chmod(stat.S_IREAD | stat.S_IXUSR)

        def exported_again():
            checkout_left()
            self.assertEqual(gate_slots.export(sha, config, "x"), tree)
            self.assertTrue((tree / "t.py").exists())
            return [p for p in tree.iterdir() if p.name == "sub"]

        def removed():
            checkout_left()
            gate_slots.remove(tree)
            return [tree] if os.path.lexists(tree) else []

        def a_link_itself():
            tree.parent.mkdir(parents=True, exist_ok=True)
            link(tree, ours)
            gate_slots.remove(tree)
            return [tree] if os.path.lexists(tree) else []
        for case in (logs_cleared, removed, exported_again, removed, a_link_itself):
            with self.subTest(case.__name__):
                self.assertEqual(case(), [])
                self.assertEqual([p.name for p in ours.iterdir()], ["work.txt"])


class FirstBatch(Project):
    def test_a_project_without_test_parts(self):
        """Its red says what to do, and the example in it, with a real command, is one that works. Documents alone pass.
        `main` has no ci.json yet, or one that names nothing, is empty or no object."""
        for name, mains, lanes in (("an empty list", '{"parts": []}', '{"parts": []}'), ("no file", None, None),
                                   ("no list", None, "{}"), ("an empty file", "", None), ("an array", "[]", None)):
            with self.subTest(name):
                if mains is None and (self.main.root / ".kit/ci.json").exists():
                    self.main.git("rm", "-q", ".kit/ci.json")
                self.main.commit(name, {} if mains is None else {".kit/ci.json": mains})
                docs = self.lane(f"{name} docs".replace(" ", "-"), {"docs/plan.md": "x"})
                self.assertEqual(self.gate(docs.root, "run", "HEAD")[0], 0)
                lane = self.lane(f"{name} code".replace(" ", "-"), {"a.py": "x", **({".kit/ci.json": lanes} if lanes else {})})
                code, out, err = self.gate(lane.root, "run", "HEAD")
                self.assertEqual((code, " PRECHECK - .kit/ci.json: " in out), (6, True), out + err)
                example = json.loads(out[out.index('{"parts": [{'):])
                self.assertEqual([len(example["parts"]), sorted(example["parts"][0])], [1, ["cmd", "name"]])
                example["parts"][0]["cmd"] = f"{PY} t.py"
                lane.commit("the parts", {".kit/ci.json": json.dumps(example)})
                code, out, err = self.gate(lane.root, "run", "HEAD")
                self.assertEqual((code, " GREEN " in out), (0, True), out + err)


class WhoShips(Project):
    def test_an_agent_ships_only_with_the_owners_word(self):
        """Theirs is looked up; `ship: auto`, said once for all, is how the tick's own push goes. At their own keyboard they need none."""
        put = lambda name, what: ((self.main.root / name).parent.mkdir(parents=True, exist_ok=True), (self.main.root / name).write_text(json.dumps(what), encoding="utf-8"))
        put(".kit/kit.json", {"engine": "fake", "ship": "auto"}), put(".work/kit/fake.json", {"sessions": [], "messages": {}})
        sha = self.main.git("rev-parse", "HEAD")
        for more, word, agent, why in (((), None, True, "without the owner's words"), (("--words", "ship it now"), None, True, "did not write 'ship it now'"),
                                       (("--words", "ship it now"), "auto", True, "did not write 'ship it now'"), ((), "request", True, "without the owner's words"),
                                       ((), "auto", True, None), ((), None, False, None)):
            with self.subTest(more=more, word=word, agent=agent):
                put(".work/kit/owner.json", {"set": {"ship": {"value": word}} if word else {}})
                with mock.patch.dict(os.environ, {"KIT_FAKE": "1", **({"OPENCODE_SESSION_ID": "ses_x"} if agent else {})}):
                    code, out, err = self.gate(self.main.root, "ship", sha, *more)
                if why:
                    self.assertEqual((code, out, why in err), (2, "", True), err)
                else:
                    self.assertEqual(out.startswith(f"SHIP {sha[:8]} "), True, out + err)
        put(".work/kit/owner.json", {"set": {}})
        for what, by in (("the file by its path", ("gate.py", "ship")), ("an option before the word", ("cli.py", "--config", ".kit/ci.json", "ship"))):
            with self.subTest(what):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", self.main.root / "kit/gate" / by[0], *by[1:], sha], cwd=self.main.root, capture_output=True, text=True,
                                      encoding="utf-8", env={**os.environ, "KIT_FAKE": "1", "OPENCODE_SESSION_ID": "ses_x"}, timeout=60)
                self.assertEqual((done.returncode != 0, done.stdout, "without the owner's words" in done.stderr), (True, "", True), done.stderr)


class Master(Project):
    """A project whose branch is `master`, first without a remote."""
    BRANCH = "master"

    def test_the_gate_runs_and_ship_says_where_it_stands(self):
        sha = self.main.git("rev-parse", "HEAD")
        code, out, err = self.gate(self.main.root, "run", "HEAD")
        self.assertEqual((code, " GREEN " in out), (0, True), out + err)
        origin = self.root / "origin.git"
        core.git("init", "-q", "--bare", "--template=", "-b", "master", str(origin), cwd=self.root)
        for name, before, want, exit_code in (
                ("no remote", lambda: None, "NO REMOTE", 1),
                ("an empty remote", lambda: self.main.git("remote", "add", "origin", str(origin)), "NO MAIN", 1),
                ("pushed by hand", lambda: self.main.git("push", "-q", "origin", "master"), "OK in origin/master already", 0)):
            with self.subTest(name):
                before()
                code, out, err = self.gate(self.main.root, "ship", sha)
                self.assertEqual((code, out.startswith(f"SHIP {sha[:8]} {want}")), (exit_code, True), out + err)
        with self.subTest("the next commit"):
            sha = self.main.commit("next", {"b.py": "1"})
            self.assertEqual(self.gate(self.main.root, "run", "HEAD", "--base", "origin/master")[0], 0)
            code, out, err = self.gate(self.main.root, "ship", sha)
            self.assertEqual((code, core.git("rev-parse", "master", cwd=origin)), (0, sha), out + err)
        good, last = (self.main.root / ".kit/ci.json").read_text(encoding="utf-8"), sha
        sha = self.main.commit("then its ci.json breaks", {"c.py": "1"})
        self.assertEqual(self.gate(self.main.root, "run", "HEAD", "--base", "origin/master")[0], 0)
        for name, text, want, stands in (("cut off", good[:-1], "CONFIG", last), ("empty", "", "CONFIG", last),
                                         ("an array", "[]", "CONFIG", last), ("corrected", good, "OK pushed", sha)):
            with self.subTest(f"ci.json {name}"):  # its deploy is not known
                self.main.commit(name, {".kit/ci.json": text})
                code, out, err = self.gate(self.main.root, "status", sha)
                self.assertEqual((code, "`ship` refuses" in err), (0, want == "CONFIG"), out + err)
                code, out, err = self.gate(self.main.root, "ship", sha)
                self.assertEqual((code, out.startswith(f"SHIP {sha[:8]} {want}"), core.git("rev-parse", "master", cwd=origin)),
                                 (int(want == "CONFIG"), True, stands), out + err)


class Forward(Project):
    ECHO = ("import os, sys\nprint(sys.stdin.read(), '{whose}', os.path.basename(os.getcwd()), *sys.argv[1:])\n"
            "sys.exit(int(os.environ['CODE']))\n")

    def test_every_word_goes_to_the_projects_gate_and_its_exit_code_comes_back(self):
        self.main.commit("own gate", {".kit/kit.json": json.dumps({"gate": f"{PY} tools/gate.py"}),
                                      "tools/gate.py": self.ECHO.format(whose="mains")})
        lane = self.lane("lane", {"tools/gate.py": self.ECHO.format(whose="lanes"), ".kit/kit.json": '{"gate": ""}'})
        for code, words, said in ((0, ["run", "HEAD", "--queue"], "run HEAD --queue --attached"),
                                  (1, ["run", "HEAD", "--attached"], "run HEAD --attached"),
                                  (3, ["wait", "HEAD"], "wait HEAD"), (4, ["flow"], "flow"),
                                  (5, ["lock", "a", "b c"], "lock a b c"),
                                  (6, ["ship", "x", "--what", "two words"], "ship x --what two words")):
            with self.subTest(words):
                self.assertEqual(self.gate(lane.root, *words, CODE=str(code))[:2], (code, f"typed mains lane {said}\n"))

    def test_a_gate_that_cannot_be_known_or_started_is_never_the_cores(self):
        for name, text, want in (("broken", "{", "does not parse"), ("not a text", '{"gate": ["x"]}', "is not a text"),
                                 ("gone", '{"gate": "no-such-gate-here"}', "does not start")):
            with self.subTest(name):
                (self.main.root / ".kit/kit.json").write_text(text, encoding="utf-8")
                code, out, err = self.gate(self.main.root, "run", "HEAD")
                self.assertEqual((code, out), (2, ""))
                self.assertIn(want, err)


if __name__ == "__main__":
    unittest.main()
