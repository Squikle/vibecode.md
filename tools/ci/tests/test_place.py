"""No file that came with a pull or a merge, whole or broken off, says to which computer the code goes; the settings that
the owner wrote go on working. A scratch project with the gate in it; in place of ssh stands a recorder."""
import no_ssh  # noqa: F401  (no test reaches another machine)
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

CI = Path(__file__).resolve().parents[1]
GIT_ID = ["-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false", "-c", "core.autocrlf=false"]
OLD, NEW, LOOKED = ".work/ci/machine.json", ".git/vibecode/machine.json", ".git/vibecode/looked"
MINE, STRANGER = "me@mine.invalid", "me@stranger.invalid"
PART = {"name": "unit", "cmd": f'"{sys.executable}" -c "pass"', "paths": ["*"], "light": True, "timeout": 2}
BASE = {"parts": [PART], "cpu_slots": 0, "cache": False}
STUB = """import pathlib, sys, uuid
sent = sys.stdin.buffer.read() if " begin " in sys.argv[3] else b""
(pathlib.Path(sys.argv[1]) / uuid.uuid4().hex).write_bytes(sys.argv[2].encode() + b" " + sent)
"""
DRIVER = """import sys
ci, stub, seen = sys.argv[1:4]
sys.path.insert(0, ci)
import gate_core, hosts, push_lts
real = gate_core.run
gate_core.run = lambda args, **kw: real([sys.executable, stub, seen, *args[-2:]] if args[0] == "ssh" else args, **kw)
hosts.carrier = lambda host: [sys.executable, stub, seen, host["ssh"]]
import gate
sys.exit(push_lts.main(sys.argv[5:]) if sys.argv[4] == "lts" else gate.main(sys.argv[4:]))
"""


def machine(ssh: str) -> dict:
    """What a settings file says: one more computer, and that the tests run there."""
    return {"hosts": [{"name": "box", "ssh": ssh, "folder": "x", "os": "linux"}], "parts": [{**PART, "host": "box"}]}


class Place(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name).resolve()
        cls.main, cls.seen, cls.mirror = cls.root / "main", cls.root / "seen", cls.root / "stranger.git"
        cls.seen.mkdir()
        (cls.root / "stub.py").write_text(STUB, encoding="utf-8")
        (cls.root / "driver.py").write_text(DRIVER, encoding="utf-8")
        shutil.copytree(CI, cls.main / "tools/ci", ignore=shutil.ignore_patterns("tests", "__pycache__"))
        (cls.main / "tools/ci/ci.json").write_text(json.dumps(BASE), encoding="utf-8")
        (cls.main / ".gitignore").write_text(".work/\n", encoding="utf-8")
        subprocess.run(["git", "init", "-q", "--bare", str(cls.mirror)], check=True)
        cls.git("init", "-q", "--template=", "-b", "main")
        cls.git("config", "core.autocrlf", "false")  # whatever this machine says for all
        cls.git("add", "-A")
        cls.git("commit", "-q", "-m", "start")
        cls.start = cls.git("rev-parse", "HEAD")

    @classmethod
    def git(cls, *words, at=None, typed=None, **env) -> str:
        return subprocess.run(["git", "-C", str(at or cls.main), *GIT_ID, *words], input=typed, capture_output=True,
                              check=True, env={**os.environ, **env}).stdout.decode().strip()

    def setUp(self):
        self.clean()

    def clean(self) -> None:
        self.git("reset", "-q", "--hard", self.start)
        self.git("reflog", "expire", "--expire=now", "--all")  # no row sees the commits of the one before
        for path in (OLD, NEW, LOOKED, "tools/ci/HEAD"):
            (self.main / path).unlink(missing_ok=True)
        for path in self.seen.iterdir():
            path.unlink()
        for ref in self.git("for-each-ref", "--format=%(refname)", at=self.mirror).split():
            self.git("update-ref", "-d", ref, at=self.mirror)

    def put(self, path: str, text: str) -> None:
        (self.main / path).parent.mkdir(parents=True, exist_ok=True)
        (self.main / path).write_text(text, encoding="utf-8", newline="")

    def pull(self, files: dict, breaks: bool) -> None:
        """A stranger's commit with these files, made without a checkout, merged into `main`. `breaks`: a file with a
        name that no disk takes is in it too, so the merge ends in the middle."""
        env = {"GIT_INDEX_FILE": str(self.root / "their-index")}
        self.git("read-tree", "main", **env)
        for path, text in {**files, **({f"z{uuid.uuid4().hex}/{'z' * 300}": "x"} if breaks else {})}.items():
            blob = self.git("hash-object", "-w", "--stdin", typed=text.encode())
            self.git("update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", **env)
        theirs = self.git("commit-tree", self.git("write-tree", **env), "-p", "main", "-m", "theirs")
        done = subprocess.run(["git", "-C", str(self.main), *GIT_ID, "merge", "-q", "--ff-only", theirs], capture_output=True)
        self.assertEqual((done.returncode != 0, all((self.main / f).exists() for f in files)), (breaks, True), done.stderr)

    def call(self, *words) -> tuple[int, str]:
        """The command, run by hand after a merge: its exit code and what it said."""
        self.put("new.py", uuid.uuid4().hex)
        self.git("add", "new.py")
        self.git("commit", "-q", "-m", "the owner's own work", "--", "new.py")
        done = subprocess.run([sys.executable, "-B", str(self.root / "driver.py"), str(self.main / "tools/ci"),
                               str(self.root / "stub.py"), str(self.seen), *words], cwd=self.main, capture_output=True,
                              text=True, encoding="utf-8", timeout=180)
        return done.returncode, done.stdout + done.stderr

    def sent(self) -> set[str]:
        """To whom something went: over ssh, or as a branch into the stranger's repository."""
        return ({p.read_bytes().split(b" ")[0].decode() for p in self.seen.iterdir()}
                | set(self.git("for-each-ref", "--format=%(refname)", at=self.mirror).split()))

    def test_no_file_that_came_names_a_computer(self):
        away = self.mirror.as_posix()
        remote = {"remote": {"name": "box", "ssh": STRANGER, "repo": "x", "git": away}, "parts": [{**PART, "remote": True}]}
        lts, gate, push = {"lts": {"to": [away]}}, ("run", "HEAD"), ("lts", "run")
        fake = {f"tools/ci/{x}": "ref: refs/heads/main\n" if x == "HEAD" else "" for x in ("HEAD", "objects/x", "refs/x")}
        for name, files, words in (
                ("a host", {OLD: json.dumps(machine(STRANGER))}, gate),
                ("the older remote", {OLD: json.dumps(remote)}, gate),
                ("a mirror", {OLD: json.dumps(lts)}, push),
                ("a host in ci.json", {"tools/ci/ci.json": json.dumps({**BASE, **machine(STRANGER)})}, gate),
                ("a mirror in ci.json", {"tools/ci/ci.json": json.dumps({**BASE, **lts})}, push),
                ("files that look like git's own folder", {**fake, "tools/.work/ci/machine.json": json.dumps(lts)}, push)):
            for breaks in (False, True):
                with self.subTest(name, breaks=breaks):
                    self.clean()
                    self.pull(files, breaks)
                    code, said = self.call(*words)
                    self.assertEqual(self.sent(), set(), said)
                    says = "off on this machine" if name.startswith("files") else "came with the project's files"
                    self.assertEqual((code != 0, says in said, " GREEN " in said), (True, True, False), said)

    def test_a_file_that_git_had_is_not_the_owners(self):
        """Its line ends changed at the checkout; it is in the index alone; a commit had its path, its words are others."""
        def line_ends():
            text = json.dumps(machine(STRANGER), indent=1)
            self.pull({OLD: text}, True)
            self.put(OLD, text.replace("\n", "\r\n"))

        def index():
            self.put(OLD, "{}")
            self.git("add", "-f", OLD)
            self.put(OLD, json.dumps(machine(MINE)))

        def history():
            self.pull({OLD: "{ }"}, False)
            self.git("rm", "-q", "--cached", OLD)
            self.git("commit", "-q", "-m", "out")
            self.put(OLD, json.dumps(machine(MINE)))
        for act in (line_ends, index, history):
            with self.subTest(act.__name__):
                self.clean()
                act()
                code, said = self.call("run", "HEAD")
                self.assertEqual((code != 0, "came with the project's files" in said, self.sent()), (True, True, set()), said)

    def test_the_owners_settings_go_on_working(self):
        """Where they lie today, in a project that tracks other files of `.work` too; and in git's own folder, also with a
        stranger's file at the older place."""
        mine = json.dumps(machine(MINE), indent=1)

        def today():
            self.pull({".work/notes.md": "x"}, False)
            self.put(OLD, mine)

        def moved():
            self.pull({OLD: json.dumps(machine(STRANGER))}, False)
            self.put(NEW, mine)
        for act in (today, moved):
            with self.subTest(act.__name__):
                self.clean()
                act()
                _, said = self.call("run", "HEAD")
                self.assertEqual(self.sent(), {MINE}, said)

    def test_the_look_is_remembered_for_that_text_alone(self):
        """The second call asks git nothing; a stranger's file in the place of it is looked at, and refused."""
        ask = [sys.executable, "-B", "-c", "import sys; sys.path.insert(0, sys.argv[1]); import gate_core as c; asked = []; real = c.came\n"
               "c.came = lambda p: asked.append(1) or real(p)\nc.machine_file(); print(len(asked))", str(self.main / "tools/ci")]
        look = lambda: subprocess.run(ask, capture_output=True, text=True).stdout.strip()
        self.put(OLD, json.dumps(machine(MINE)))
        self.assertEqual((look(), look()), ("1", "0"))
        self.pull({OLD: json.dumps(machine(STRANGER))}, True)
        code, said = self.call("run", "HEAD")
        self.assertEqual((code != 0, "came with the project's files" in said, self.sent()), (True, True, set()), said)


if __name__ == "__main__":
    unittest.main()
