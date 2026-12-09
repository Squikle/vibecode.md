"""gate.py's locks and CPU admission, with no git and no real CPU: `python3 -I -X utf8 -m unittest discover -s tools/ci/tests`."""
import contextlib
import importlib.util
import io
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

SPEC = importlib.util.spec_from_file_location("gate", Path(__file__).resolve().parents[1] / "gate.py")
gate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(gate)
lock = sys.modules["lock"]  # gate.py's own import: its `Lock` waits by `lock.WAIT_S`


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.main = Path(self.tmp.name)
        self.config = {"main": str(self.main), "lock_minutes": 50, "wait_minutes": 0.001, "cpu_max": 90}
        self.hooks = (gate.CPU, gate.ALIVE, gate.STARTED, gate.WAIT_S, lock.WAIT_S)
        gate.CPU, gate.ALIVE, gate.STARTED, gate.WAIT_S, lock.WAIT_S = (lambda: 10.0), (lambda pid: True), (lambda pid: None), 0.01, 0.01
        gate.SAY_LOG[:] = []

    def tearDown(self):
        gate.CPU, gate.ALIVE, gate.STARTED, gate.WAIT_S, lock.WAIT_S = self.hooks
        gate.SAY_LOG[:] = []
        self.tmp.cleanup()

    def slot_file(self, room: str, k: int, text: str) -> Path:
        path = self.main / ".work" / "ci" / room / f"slot{k}"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class Slots(Base):
    def test_dead_pid_and_reused_pid(self):
        path = self.slot_file("cpu", 1, "gate-aaaa 2026-01-01T00:00:00\npid 4242")
        self.assertTrue(gate.live(path, gate.hold_text(path)))
        gate.STARTED = lambda pid: time.time() + 60  # started after the slot was written: another process now
        self.assertFalse(gate.live(path, gate.hold_text(path)))
        gate.STARTED, gate.ALIVE = (lambda pid: None), (lambda pid: False)
        self.assertFalse(gate.live(path, gate.hold_text(path)))

    def test_one_liveness_rule_reads_a_crlf_pid_file(self):
        """`runs` is the slots' and `gate.pid`'s one rule; a file read as bytes keeps Windows' `\\r`."""
        t = time.time()
        self.assertTrue(gate.runs("pid 4242\r\nsession s\r\n", t - 10, t))
        self.assertFalse(gate.runs("pid 4242\r\n", t - 10, t, alive=lambda pid: False))
        self.assertFalse(gate.runs("pid 4242\r\n", t - 10, t, started=lambda pid: t))          # the pid reused
        self.assertFalse(gate.runs("pid 4242\n", t - gate.SLOT_STALE_S - 1, t))                # too old
        self.assertTrue(gate.runs("who\n", t - 5, t) and not gate.runs("who\n", t - 120, t))   # no pid yet

    def test_the_default_base_is_local_main(self):
        import subprocess
        repo = self.main / "repo"
        repo.mkdir()
        git = lambda *a: subprocess.run(["git", "-C", str(repo), *a], capture_output=True, check=True)
        git("init", "-q", "-b", "trunk")
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "x")
        self.assertEqual(gate.default_base(str(repo)), "origin/main")                      # no local main
        git("branch", "main")
        self.assertEqual(gate.default_base(str(repo)), "main")
        first = gate.git("rev-parse", "HEAD", cwd=str(repo))
        self.assertEqual(gate.merge_base(first, "main", cwd=str(repo)), gate.EMPTY_TREE)  # a root commit in main
        git("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "--allow-empty", "-m", "y")
        tip = gate.git("rev-parse", "HEAD", cwd=str(repo))
        self.assertEqual(gate.merge_base(tip, "main", cwd=str(repo)), first)    # a lane ahead of main: the fork
        git("branch", "-f", "main", tip)
        self.assertEqual(gate.merge_base(tip, "main", cwd=str(repo)), first)    # already in main: its first parent

    def test_full_slots_wait_then_waited(self):
        self.slot_file("cpu", 1, f"gate-aaaa 2026-01-01T00:00:00\npid {os.getpid()}")
        slot = gate.Slot(self.config, "cpu", 1, "gate-bbbb", "unit", top=90)
        waited = slot.take(time.monotonic() + 0.05)
        self.assertIn("1 of 1 cpu slots", waited)
        self.assertIsNone(slot.path)

    def test_dead_slot_taken_over(self):
        self.slot_file("cpu", 1, "gate-aaaa 2026-01-01T00:00:00\npid 4242")
        gate.ALIVE = lambda pid: False
        slot = gate.Slot(self.config, "cpu", 1, "gate-bbbb", "unit")
        self.assertIsNone(slot.take(time.monotonic() + 1))
        self.assertTrue(gate.hold_text(slot.path).startswith("gate-bbbb"))
        slot.release()
        self.assertFalse(slot.path and slot.path.exists())

    def test_cpu_holds_back_only_beside_another_run(self):
        gate.CPU = lambda: 97.0
        first = gate.Slot(self.config, "cpu", 3, "gate-aaaa", "unit", top=90)
        self.assertIsNone(first.take(time.monotonic() + 1))  # the first run is never held back
        second = gate.Slot(self.config, "cpu", 3, "gate-bbbb", "unit", top=90)
        self.assertIn("the CPU under 90%", second.take(time.monotonic() + 0.05))
        first.release()

    def test_release_frees_only_its_own(self):
        slot = gate.Slot(self.config, "cpu", 1, "gate-aaaa", "unit")
        self.assertIsNone(slot.take(time.monotonic() + 1))
        path = slot.path
        path.write_text("gate-cccc later\npid 1", encoding="utf-8")
        slot.release()
        self.assertEqual(gate.hold_text(path), "gate-cccc later\npid 1")

    def test_who_takes_a_slot(self):
        self.assertTrue(gate.loads({"name": "unit"}))
        self.assertFalse(gate.loads({"name": "types", "light": True}))
        self.assertFalse(gate.loads({"name": "mac", "remote": True}))  # another machine's run is not this one's load
        self.assertTrue(gate.software({"name": "e2e", "renderer": "software"}))
        self.assertFalse(gate.software({"name": "e2e", "renderer": "gpu"}))
        self.assertFalse(gate.software({"name": "mac", "renderer": "software", "remote": True}))

    def test_waits_go_to_the_gate_log(self):
        log = self.main / "gate.log"
        gate.SAY_LOG[:] = [log]
        self.slot_file("software", 1, f"gate-aaaa 2026-01-01T00:00:00\npid {os.getpid()}")
        gate.Slot(self.config, "software", 1, "gate-bbbb", "e2e").take(time.monotonic() + 0.03)
        gate.say("$ e2e", console=False)
        text = log.read_text(encoding="utf-8")
        self.assertIn("e2e: waiting for 1 of 1 software slots, held by gate-aaaa since 2026-01-01T00:00:00", text)
        self.assertTrue(text.endswith("$ e2e\n"))


class LiveRun(Base):
    """A second `run` of one commit while the first lives: refused, the first's logs and mark left whole."""

    def planted(self, text: str) -> Path:
        logs = self.main / ".work" / "ci" / "abcdef12"
        logs.mkdir(parents=True)
        (logs / "gate.log").write_text("the live gate's log\n", encoding="utf-8")
        (logs / "gate.pid").write_text(text, encoding="utf-8")
        return logs

    def run_main(self) -> tuple[int, str, bool]:
        ran = []
        hooks = (gate.load, gate.git, gate.build_plan, gate.do_run)
        gate.load, gate.git = (lambda path: {**self.config, "base": "main", "parts": []}), (lambda *a: "abcdef12" * 5)
        gate.build_plan = lambda *a: {"sha": "abcdef12" * 5, "mode": "auto"}
        gate.do_run = lambda *a: ran.append(a) or {"verdict": "PASS"}
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                code = gate.main(["run"])
        finally:
            gate.load, gate.git, gate.build_plan, gate.do_run = hooks
        return code, out.getvalue(), bool(ran)

    def test_a_run_beside_a_live_gate_of_its_commit_is_refused_and_wipes_nothing(self):
        logs = self.planted("pid 4242\nsession s\n")
        code, out, ran = self.run_main()
        self.assertEqual((code, ran), (gate.EXIT_LIVE, False))
        self.assertIn("GATE abcdef12 RUNNING", out)
        self.assertIn("pid 4242", out)
        self.assertEqual((logs / "gate.log").read_text(encoding="utf-8"), "the live gate's log\n")
        self.assertEqual((logs / "gate.pid").read_text(encoding="utf-8"), "pid 4242\nsession s\n")

    def test_a_dead_gates_mark_is_taken_over(self):
        gate.ALIVE = lambda pid: False
        logs = self.planted("pid 4242\n")
        self.assertTrue(gate.take(logs))
        self.assertIn(f"pid {os.getpid()}", (logs / "gate.pid").read_text(encoding="utf-8"))

    def test_a_mark_taken_after_it_was_judged_dead_stays(self):
        logs = self.planted("pid 4242\n")
        live = gate.live

        def judged_dead(path, text):  # another run replaces the dead mark between this run's read and its drop
            path.write_text("pid 4343\n", encoding="utf-8")
            return False
        gate.live = judged_dead
        try:
            self.assertFalse(gate.take(logs))
        finally:
            gate.live = live
        self.assertEqual((logs / "gate.pid").read_text(encoding="utf-8"), "pid 4343\n")

    def test_the_mark_is_made_once(self):
        logs = self.main / ".work" / "ci" / "abcdef12"
        self.assertTrue(gate.take(logs))
        self.assertFalse(gate.take(logs))  # its own live mark: a second taker is refused

    def test_the_run_clears_its_folder_but_keeps_its_mark(self):
        logs = self.planted(f"pid {os.getpid()}\n")
        (logs / "old").mkdir()
        gate.clear(logs)
        self.assertEqual(sorted(p.name for p in logs.iterdir()), ["gate.pid"])


class Commands(unittest.TestCase):
    def test_printable_on_a_cp1252_console(self):
        class Cp1252:
            encoding = "cp1252"
        self.assertEqual(gate.printable("GREEN → ✓ café", Cp1252()), "GREEN ? ? café")

    def test_docker_tmpdir_and_bounded_ssh(self):
        args, _, _ = gate.command({"docker": True}, {"docker": {}}, Path("tree"), "make test")
        self.assertEqual(args[args.index("TMPDIR=/tmp") - 1], "-e")
        self.assertLess(args.index("TMPDIR=/tmp"), args.index("ci"))  # a `run` option: before the service
        args, _, _ = gate.command({"remote": True}, {"remote": {"ssh": "box"}, "_sha": "a" * 40}, Path("tree"), "make")
        self.assertIn("BatchMode=yes", args)
        self.assertIn("ConnectTimeout=20", args)
        self.assertLess(args.index("ConnectTimeout=20"), args.index("box"))

    def test_git_over_ssh_is_bounded(self):
        cmd = gate.git_env({"PATH": "x"})["GIT_SSH_COMMAND"]
        self.assertTrue(cmd.startswith("ssh ") and "BatchMode=yes" in cmd and "ConnectTimeout=20" in cmd)
        self.assertEqual(gate.git_env({"GIT_SSH_COMMAND": "mine"})["GIT_SSH_COMMAND"], "mine")
        calls = {}
        step = lambda name, args, **kw: calls.setdefault(name, kw) and ""
        self.assertEqual(gate.remote_ff({"remote": {"git": "box:repo", "ssh": "box"}}, step, "abcd1234"), "ok")
        self.assertIn("GIT_SSH_COMMAND", calls["remote-push"]["env"])


class Locks(Base):
    def test_drop_if_keeps_a_hold_taken_since(self):
        path = self.main / "x.lock"
        path.write_text("new 2", encoding="utf-8")
        self.assertFalse(gate.drop_if(path, "old 1"))
        self.assertEqual(gate.hold_text(path), "new 2")
        self.assertTrue(gate.drop_if(path, "new 2"))
        self.assertFalse(path.exists())
        self.assertEqual([p.name for p in self.main.iterdir()], [])

    def test_stale_lock_taken_over_and_release_frees_only_its_own(self):
        lock = gate.Lock(self.config, ["e2e"], "gate-aaaa", tag="e2e")
        path = lock.paths[0]
        path.write_text("old 1", encoding="utf-8")  # one format on every OS (lock.py)
        os.utime(path, (time.time() - 3600 * 2,) * 2)
        self.assertIsNone(lock.take(time.monotonic() + 1))
        self.assertTrue(gate.hold_text(path).startswith("gate-aaaa"))
        lock.stop.set()
        path.write_text("other 3", encoding="utf-8")
        lock.release()
        self.assertEqual(gate.hold_text(path), "other 3")

    def test_full_gate_takes_any_free_stack(self):
        self.config.update({"parts": [{"name": "e2e", "lock": ["e2e", "e2e2"], "paths": ["*"]}]})
        keep = gate.changed_files, gate.merge_base
        gate.changed_files, gate.merge_base = (lambda sha, since: ["a.py"]), (lambda sha, base: "e" * 40)
        try:
            full = gate.build_plan(self.config, "f" * 40, "origin/main", None, None)
            pinned = gate.build_plan(self.config, "f" * 40, "origin/main", None, None, stack=2)
        finally:
            gate.changed_files, gate.merge_base = keep
        self.assertIn("since eeeeeeee (origin/main)", gate.describe(full).splitlines()[0])
        self.assertEqual(full["parts"][0]["try_locks"], ["e2e", "e2e2"])
        self.assertEqual(pinned["parts"][0]["try_locks"], ["e2e2"])


class History(Base):
    RUN = {"sha": "c389b513" * 5, "verdict": "NEW-RED", "mode": "full", "seconds": 241, "new_flaky": [],
           "parts": [{"name": "e2e", "machine": "mac", "passed": 40, "failed": 1,
                      "new": [{"id": "a::opens", "name": "opens the menu", "file": "e2e/a.spec.ts"}]}]}

    def test_each_run_appends_its_lines_under_one_header(self):
        gate.history(self.config, self.RUN)
        gate.history(self.config, self.RUN)
        text = (self.main / ".work" / "log" / "gate.md").read_text(encoding="utf-8")
        self.assertEqual(text.count("# Gate runs"), 1)
        self.assertEqual(text.count(" GATE verdict=NEW-RED sha=c389b513 mode=full seconds=241 new=1 flaky=0"), 2)
        self.assertEqual(text.count(' RED test="opens the menu" part=e2e machine=mac sha=c389b513 file="e2e/a.spec.ts"'), 2)

    def test_a_write_that_fails_never_fails_the_gate(self):
        (self.main / ".work").mkdir()
        (self.main / ".work" / "log").write_text("a file where the folder goes", encoding="utf-8")
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            gate.history(self.config, self.RUN)
            gate.history({}, self.RUN)
        self.assertEqual(err.getvalue().count("gate history not written"), 2)


class Run(unittest.TestCase):
    def test_a_timeout_kills_the_children_that_hold_the_pipes(self):
        """A plain timeout kills the command alone; its child (`git-remote-https`, `ssh`) kept the pipes and the read."""
        import subprocess
        import sys
        with tempfile.TemporaryDirectory() as tmp:
            pid = Path(tmp) / "child.pid"
            child = f"import os, time; open({str(pid)!r}, 'w').write(str(os.getpid())); time.sleep(60)"
            parent = f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); time.sleep(60)"
            started = time.monotonic()
            done = gate.run([sys.executable, "-c", parent], timeout=3)
            self.assertEqual((done.returncode, done.stderr), (-9, "timed out"))
            self.assertLess(time.monotonic() - started, 20)
            for _ in range(50):
                if not gate.alive(int(pid.read_text())):
                    break
                time.sleep(0.1)
            self.assertFalse(gate.alive(int(pid.read_text())))

    def test_an_empty_stdin_never_waits(self):
        import subprocess
        import sys
        done = gate.run([sys.executable, "-c", "import sys; print(len(sys.stdin.read()))"], timeout=20,
                        stdin=subprocess.DEVNULL)
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "0"))


class ThisOs(unittest.TestCase):
    """The calls that branch by OS, run on the OS the suite runs on (Windows, macOS, Linux)."""

    def test_the_cpu_load_is_a_percent(self):
        self.assertTrue(0 <= gate.cpu_percent(0.2) <= 100)

    def test_the_process_list_holds_this_interpreter(self):
        self.assertTrue(any("python" in name for name in gate.processes()), sorted(gate.processes())[:20])

    def test_a_spawned_command_runs_on_after_the_call(self):
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import autodeploy
        with tempfile.TemporaryDirectory() as tmp:
            mark = Path(tmp) / "ran"
            autodeploy.spawn([sys.executable, "-c", f"import time; time.sleep(0.3); open({str(mark)!r}, 'w').close()"])
            self.assertFalse(mark.exists())  # detached: the call did not wait
            for _ in range(100):
                if mark.exists():
                    break
                time.sleep(0.1)
            self.assertTrue(mark.exists())

    def test_a_spawned_command_gets_no_git_vars_of_the_hook(self):
        """A post-merge hook's `GIT_DIR` would send the child's git into the hook's tree."""
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
        import autodeploy
        seen = []
        real = autodeploy.subprocess.Popen
        autodeploy.subprocess.Popen = lambda args, **kw: seen.append(kw.get("env"))
        old = {k: os.environ.get(k) for k in ("GIT_DIR", "KIT_HOOK_TEST")}
        os.environ.update(GIT_DIR="/elsewhere/.git", KIT_HOOK_TEST="kept")
        try:
            autodeploy.spawn([sys.executable, "-c", "0"])
        finally:
            autodeploy.subprocess.Popen = real
            for k, v in old.items():
                os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)
        self.assertEqual(len(seen), 1)
        self.assertFalse([k for k in seen[0] if k.upper().startswith("GIT_")])
        self.assertEqual(seen[0]["KIT_HOOK_TEST"], "kept")


class ShipTry(unittest.TestCase):
    """`ship --dry-run`'s merge-log step takes the default Try from tools/work/cause.py `try_in`, merge-log.py's reader:
    the spec's `**Try:**`, else the report's."""
    CASES = [  # (name, the spec's text or None, the report's or None, what the ship line or merge-log step holds)
        ("spec only", "# x\n\n**Try:** open the spec's page\n", None, "--try open the spec's page --from"),
        ("spec before report", "# x\n\n**Try:** the spec's\n", "**Try it:** the report's\n", "--try the spec's --from"),
        ("report only", "# x\n", "From: `docs/specs/x.md`\n\n**Try it:** the report's\n", "--try the report's --from"),
        ("neither", "# x\n", None, "FAIL cause: NO TRY"),
    ]

    def test_the_spec_try_then_the_reports(self):
        tools = Path(__file__).resolve().parents[2]
        for name, spec, report, want in self.CASES:
            with self.subTest(name), tempfile.TemporaryDirectory() as tmp:
                origin, tree = Path(tmp) / "origin.git", Path(tmp) / "tree"
                g = lambda *a: gate.git(*a, cwd=tree)  # noqa: E731
                gate.git("init", "-q", "--bare", "-b", "main", str(origin), cwd=tmp)
                gate.git("clone", "-q", str(origin), str(tree), cwd=tmp)
                for rel, text in [("tools/work/cause.py", (tools / "work/cause.py").read_text(encoding="utf-8")),
                                  ("tools/vault/vault_parse.py", (tools / "vault/vault_parse.py").read_text(encoding="utf-8")),
                                  ("tools/vault/vault_text.py", (tools / "vault/vault_text.py").read_text(encoding="utf-8")),
                                  ("tools/work/merge-log.py", "# the step's tool: a dry run never runs it\n"),
                                  ("docs/MERGES.md", "# Merges\n"), ("docs/specs/x.md", spec)]:
                    (tree / rel).parent.mkdir(parents=True, exist_ok=True)
                    (tree / rel).write_text(text, encoding="utf-8")
                g("add", "-A")
                g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "start")
                g("push", "-q", "origin", "HEAD:main")
                (tree / "a.txt").write_text("a\n", encoding="utf-8")
                g("add", "a.txt")
                g("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "x")
                sha = g("rev-parse", "HEAD")
                if report:
                    (tree / ".work/x").mkdir(parents=True)
                    (tree / ".work/x/report.md").write_text(report, encoding="utf-8")
                config = {"main": str(tree), "docs_only": ["docs/*"], "ship": {"tree": str(tree)}}
                (tree / ".work/ci").mkdir(parents=True, exist_ok=True)
                (tree / f".work/ci/{sha[:8]}.json").write_text(
                    f'{{"sha": "{sha}", "verdict": "GREEN", "mode": "auto"}}', encoding="utf-8")
                a = type("A", (), {"batch": "x", "dry_run": True, "what": "w", "up": None, "from_": None, "try_": None,
                                   "no_roadmap": False})()
                out = io.StringIO()
                sys.modules.pop("cause", None)  # the tree's own cause.py, as a ship imports it
                with contextlib.redirect_stdout(out):
                    line = gate.ship(sha, a, config)
                self.assertIn(want, out.getvalue() + line, line)


if __name__ == "__main__":
    unittest.main()
