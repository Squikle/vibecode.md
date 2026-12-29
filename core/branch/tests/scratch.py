"""A scratch project for the tests of `branch/`, with its hidden folder. Its main tree and its main checkout are two folders. `core/kit.py`
of the hidden folder is a stub in place of the other parts: it notes each call in `.work/calls/`, answers by `.work/stub.json` and
runs the real `kit check`. gate-green.json and gate-red.json are real files of the gate."""
import atexit
import contextlib
import functools
import io
import json
import os
import shutil
import tempfile
import time
import unittest
from pathlib import Path

import common
from branch import cli, shared, state

HERE = Path(__file__).resolve().parent
DAY = "2026-12-21T"
STUB = '''import json, os, sys, time
sys.path.insert(0, {core!r})
import common
common.HOME = common.Path(__file__).resolve().parents[1]  # as the kit's own `common.py` there would say
argv, work, tree = sys.argv[1:], common.work(), common.place()
stub = common.read(work / "stub.json") or {{}}
common.write(work / "calls" / f"{{time.time_ns()}}-{{os.getpid()}}", " ".join(argv))  # one file: two may call at once
if argv[0] == "check":
    from branch import cli
    sys.exit(cli.main(argv))
if argv[0] == "level":
    head = common.git("rev-parse", "HEAD", cwd=work.parent / "jobs" / argv[1])
    common.write(work / argv[1] / "level.json", {{"head": stub.get("head", head), "level": stub.get("level", "full"), "fixed": False,
        "why": [], "tests_edited": [], "tests_gone": stub.get("gone", []), "no_test": stub.get("no_test", []), "raised": None, "lowered": None}})
if argv[:2] in (["gate", "run"], ["gate", "wait"]):
    answers = stub.get("gate") or [{{"kind": "green"}}]
    calls = sum(common.read(x).startswith("gate run") for x in (work / "calls").glob("[0-9]*")) + (argv[1] == "wait")
    now = answers[min(calls, len(answers)) - 1]
    time.sleep(now.get("sleep", 0))
    if now.get("kind"):
        rec = json.loads(open({here!r} + "/gate-" + now["kind"] + ".json", encoding="utf-8").read())
        common.write(work / "ci" / (argv[2][:8] + ".json"), {{**rec, "sha": argv[2], "at": time.time(),
            "since": now.get("since") or common.git("merge-base", "refs/heads/main", argv[2], cwd=tree)}})
    print("GATE " + argv[2][:8] + " " + str(now))
    sys.exit(now.get("exit", {{"green": 0, "red": 1}}.get(now.get("kind"), 1)))
if argv[:2] == ["gate", "ship"] and stub.get("ship"):
    print("gate: " + stub["ship"], file=sys.stderr)
    sys.exit(1)
if argv[0] == "spawn" and stub.get("spawn"):
    print("gate: " + stub["spawn"], file=sys.stderr)
    sys.exit(1)
'''
REPORT = "# x\n\n## What changed\nit\n\n## Try\nit\n\n## Left out\nnothing\n\n## Removed tests\n"


def commit(text: str, files: dict | None = None, *, cwd) -> str:
    """In that folder alone. It never asks where the process stands: before a test has moved, that is the project of whoever started it."""
    for name, what in (files or {}).items():
        path = Path(cwd) / name
        if what is None:
            path.unlink()
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(what.encode("utf-8"))
    common.git("add", "-A", cwd=cwd)
    common.git("commit", "-q", "--allow-empty", "-m", text, cwd=cwd)
    return common.git("rev-parse", "HEAD", cwd=cwd)


@functools.cache
def template(with_files: bool) -> tuple[Path, list[str]]:
    """(a repository each test copies, the commits of its `main`): made once, as it takes a second."""
    tree = Path(tempfile.mkdtemp()).resolve() / "template"
    atexit.register(shutil.rmtree, tree.parent, True)
    common.run(["git", "init", "-q", "-b", "main", tree], 60)
    shas = [commit(f"main {n}", cwd=tree) for n in range(5)]
    top = tree / common.HIDDEN
    common.run(["git", "init", "-q", "-b", "main", top], 60)
    commit("the kit", {".gitignore": "/.work/\n/jobs/\n"}, cwd=top)
    (tree / ".git/info/exclude").write_text(f"/{common.HIDDEN}/\n", encoding="utf-8")
    if with_files:
        kit = common.HERE.relative_to(common.root(common.HERE)).as_posix() + "/kit.py"
        commit("its settings", {kit: STUB.format(core=str(common.HERE), here=str(HERE)), ".kit/kit.json": '{"engine": "fake", "links": ["web/modules"]}'}, cwd=top)
        commit("the project", {".gitignore": "modules/\ncache/\n", "web/page.txt": "page\n",
            "tests/old.txt": "old\n"}, cwd=tree)
    common.git("switch", "-q", "-c", "trunk", cwd=tree)
    return tree, shas


class Project(unittest.TestCase):
    files = False

    def setUp(self):
        here = os.getcwd()
        temp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, temp, True)
        self.addCleanup(os.chdir, here)
        self.tree, self.main = temp / "an example", temp / "beside" / "main"
        self.top = self.tree / common.HIDDEN
        self.wt, self.work = self.top / "jobs", self.top / ".work"
        made, self.shas = template(self.files)
        shutil.copytree(made, self.tree)
        os.chdir(self.tree)
        common.git("worktree", "add", "-q", self.main, "main")

    def commit(self, text: str, files: dict | None = None, cwd=None) -> str:
        """In the folder it stands in. The kit's settings go to the hidden one, unless it stands in a job's."""
        cwd, files = Path(cwd or os.getcwd()), files or {}
        ours = {} if cwd.is_relative_to(self.top) else {x: y for x, y in files.items() if x.startswith(".kit/")}
        if ours:
            commit(text, ours, cwd=self.top)
            if len(ours) == len(files):
                return common.git("rev-parse", "HEAD", cwd=cwd)
        return commit(text, {x: y for x, y in files.items() if x not in ours}, cwd=cwd)

    def put(self, path: str, what) -> None:
        if what is None:
            (self.work / path).unlink(missing_ok=True)
        else:
            common.write(self.work / path, what)

    def at(self, name="a") -> str:
        """The commit a job stands at: it is on no branch."""
        return common.git("rev-parse", "HEAD", cwd=self.wt / name)

    def kept(self, name="a") -> list[str]:
        """The commits that `kit drop` kept of a job."""
        path = self.work / "kit/kept" / f"{name}.bundle"
        return common.git("bundle", "list-heads", path).split()[::2] if path.is_file() else []

    def batch(self, name: str, **more) -> None:
        self.put(f"{name}/batch.json", {
            "id": name, "kind": "build", "plan": None, "title": name, "branch": name, "base": self.shas[4],
            "tree": (self.wt / name).as_posix(), "touch": [f"{name}/"], "at": f"{DAY}20:00:00", **more})


class Working(Project):
    """With a linked folder, `.gitignore`, the stub and the fake engine; the commands run in this process."""

    files = True

    def setUp(self):
        super().setUp()
        self.shared = self.tree / "web" / "modules"
        self.shared.mkdir(parents=True)
        (self.shared / "pkg.txt").write_text("shared", encoding="utf-8")
        self.put("brief.md", "Do it.\n\nFrom: `a wish`\n")

    def kit(self, *argv) -> tuple[int, str]:
        """(exit code, what it said) of one command."""
        out = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
            try:
                code = cli.main(list(argv))
            except common.Refused as e:
                print(e)
                code = e.code
            except SystemExit as e:
                code = e.code
        return code, out.getvalue().strip()

    def start(self, name: str, *more, touch=None) -> str:
        code, text = self.kit("start", name, "--title", name, "--brief", str(self.work / "brief.md"), "--touch",
                              touch or f"{name}/", *more)
        self.assertEqual(code, 0, text)
        return text

    def built(self, name="a", files=None) -> str:
        """A started batch with one commit and its report: its head."""
        self.start(name)
        self.put(f"{name}/report.md", REPORT)
        return self.commit(name, files or {f"{name}/x.txt": "x\n"}, cwd=self.wt / name)

    def merge(self, name: str) -> None:
        """As `kit merge` leaves it: one commit, the job's own ones in no history. It was handed in before."""
        head = self.at(name)
        if not (self.work / name / "ready.json").exists():
            self.put(f"{name}/ready.json", {"id": name, "base": self.shas[4], "head": head, "round": 1, "at": f"{DAY}20:30:00"})
        common.git("merge", "-q", "--squash", head, cwd=self.main)
        common.git("commit", "-q", "--allow-empty", "-m", name, cwd=self.main)
        self.put(f"{name}/merged.json", {
            "id": name, "head": head, "merge": common.git("rev-parse", "main"), "by": "kit", "gate": "GREEN", "review": 1,
            "unreviewed": None, "tests_edited": [], "untested": [], "gate_lists": None, "left_out": [], "after_error": None, "notes": [], "at": f"{DAY}21:00:00"})

    def calls(self, word: str) -> list[str]:
        every = [common.read(x) for x in sorted((self.work / "calls").glob("[0-9]*"))]
        return [x for x in every if x.startswith(word)]

    def record(self, path: str) -> dict:
        return common.read(self.work / path)

    def until(self, check, seconds=20):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if got := check():
                return got
            time.sleep(0.05)
        self.fail("it did not come: " + json.dumps({p.name: p.read_text("utf-8")[-400:]
                                                    for p in self.work.glob("*/check-*.log")}))

    def state(self, name="a") -> str:
        return state.of(name)["state"]
