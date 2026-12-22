"""common.py: which folder is which, records, the system lock, processes that end and processes that stay."""
import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path
from unittest import mock

import common
from scratch import CORE, Project, git

PY = [sys.executable, "-I", "-X", "utf8", "-c"]
HOLD = f"import sys,time; sys.path.insert(0, {str(CORE)!r}); import common\nwith common.lock('x'): print('in', flush=True); time.sleep(60)"


def until(true, seconds=20):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if true():
            return True
        time.sleep(0.05)
    return False


class Folders(Project):
    def test_each_checkout_finds_its_own_root_and_the_shared_main(self):
        (self.lane / "a" / "b").mkdir(parents=True)
        for at, top in ((self.main, self.main), (self.lane, self.lane), (self.lane / "a" / "b", self.lane)):
            with self.subTest(at=at.name):
                os.chdir(at)
                self.assertEqual((common.root(), common.main_tree(), common.main_checkout(), common.work()),
                                 (top, self.main, self.main, self.main / ".work"))

    def test_main_may_be_checked_out_in_another_folder_than_the_first(self):
        git(self.main, "switch", "-q", "-c", "other")
        with self.assertRaisesRegex(common.Refused, "main checked out"):
            common.main_checkout()
        git(self.lane, "switch", "-q", "main")
        self.assertEqual((common.main_tree(), common.main_checkout()), (self.main, self.lane))

    def test_a_project_without_main_is_told_what_to_paste(self):
        for branch, commit, on, steps in (("master", True, None, 1), ("master", False, None, 1), ("trunk", True, None, 1),
                                          ("master", True, "his", 2), ("main", True, "his", 1)):
            with self.subTest(branch=branch, commit=commit, on=on):
                top = self.main.with_name(f"{branch} {commit} {on}")
                top.mkdir()
                git(top, "init", "-q", "-b", branch)
                if commit:
                    git(top, "commit", "-q", "--allow-empty", "-m", "his work")
                if on:
                    git(top, "switch", "-q", "-c", on)
                for _ in range(steps):
                    with self.assertRaises(common.Refused) as no:
                        common.main_checkout(top)
                    self.assertEqual("needs its own rename first" in str(no.exception), "branch -m" in no.exception.fix)
                    subprocess.run(no.exception.fix, shell=True, check=True, capture_output=True, cwd=self.main.parent)
                self.assertEqual(common.main_checkout(top), top)
                if commit:
                    self.assertEqual(git(top, "log", "--format=%s", "main"), "his work")

    def test_a_folder_in_no_repository_is_refused(self):
        with self.assertRaises(common.Refused):
            common.root(self.main.parent)


class Records(Project):
    def test_the_owner_beats_kit_json_beats_the_default(self):
        put = lambda path, what: common.write(path, what)
        self.assertEqual((common.settings()["builders"], common.settings()["name"]), (4, "pro ject"))
        put(self.main / ".kit/kit.json", {"builders": 6, "own": 1})
        os.chdir(self.lane)
        self.assertEqual((common.owner("builders"), common.owner("own"), common.owner("top_model")), (6, 1, None))
        put(self.main / ".work/kit/owner.json", {"set": {"builders": {"value": 2, "words": "2"}}, "yes": {}})
        self.assertEqual(common.owner("builders"), 2)
        for bad in (0, 21, "4", True, None):  # edited by hand: the setting holds
            put(self.main / ".work/kit/owner.json", {"set": {"builders": {"value": bad}}})
            self.assertEqual(common.owner("builders"), 6)
        for bad in (0, 21, "4", True):
            with self.subTest(bad=bad):
                put(self.main / ".kit/kit.json", {"builders": bad})
                self.assertEqual(common.settings()["builders"], 4)

    def test_what_is_written_is_read_back(self):
        for name, what in (("a.json", {"id": "é", "n": [1, None]}), ("b.md", "one\ntwo é\n"), ("deep/er/c.json", [])):
            with self.subTest(name=name):
                common.write(self.main / name, what)
                self.assertEqual(common.read(self.main / name), what)
                self.assertNotIn(b"\r", (self.main / name).read_bytes())
        self.assertIsNone(common.read(self.main / "none.json"))
        self.assertEqual([p.name for p in self.main.rglob("*.tmp")], [])

    def test_a_bad_record_names_its_file(self):
        self.put(self.main / "a.json", '\ufeff{"id": {"x": 1}}')  # a byte order mark, as an editor may leave
        for want, read in (("no key 'head'", lambda: common.read(self.main / "a.json")["head"]),
                           ("no key 'y'", lambda: common.read(self.main / "a.json")["id"]["y"])):
            with self.assertRaisesRegex(KeyError, r"a\.json.*" + want):
                read()
        self.put(self.main / "b.json", "{")
        with self.assertRaisesRegex(common.Refused, r"b\.json"):
            common.read(self.main / "b.json")

    def test_a_file_that_stays_held_is_a_refusal_not_a_crash(self):
        path = self.main / "a.json"
        common.write(path, {})
        with mock.patch.object(common, "RETRY_S", 0.2), mock.patch.object(os, "replace", side_effect=PermissionError(13, "x")):
            with self.assertRaisesRegex(common.Refused, r"a\.json") as held:
                common.write(path, {"n": 1})
        self.assertEqual((held.exception.code, common.read(path), len(list(self.main.glob(".*.tmp")))), (3, {}, 0))

    def test_readers_and_writers_at_once_never_see_half_a_file(self):
        path, bad, stop = self.main / "r.json", [], threading.Event()
        common.write(path, {"n": 0, "pad": ""})

        def look():
            while not stop.is_set():
                try:
                    if len(common.read(path)["pad"]) not in (0, 50_000):
                        bad.append("half")
                except Exception as e:
                    bad.append(repr(e))
        readers = [threading.Thread(target=look) for _ in range(3)]
        for t in readers:
            t.start()
        for n in range(15):
            common.write(path, {"n": n, "pad": "x" * 50_000})
        stop.set()
        for t in readers:
            t.join()
        self.assertEqual(bad, [])


class Locks(Project):
    def test_a_lock_is_free_the_moment_its_holder_is_killed(self):
        self.assertFalse(common.locked("x"))
        holder = subprocess.Popen([*PY, HOLD], cwd=self.lane, stdout=subprocess.PIPE, text=True)
        self.addCleanup(holder.stdout.close)
        self.addCleanup(holder.wait)
        self.addCleanup(holder.kill)
        self.assertEqual(holder.stdout.readline().strip(), "in")
        self.assertTrue(common.locked("x"))
        with self.assertRaises(common.Held) as held:
            with common.lock("x", wait=0):
                self.fail("two holders")
        self.assertEqual(held.exception.code, 3)
        holder.kill()
        holder.wait()
        with common.lock("x"):
            self.assertTrue(common.locked("x"))
            self.assertFalse(common.locked("y"))
        self.assertFalse(common.locked("x"))


    def test_a_look_never_costs_a_taker_the_lock(self):
        stop = threading.Event()

        def look():
            while not stop.is_set():
                common.locked("x")
        looker = threading.Thread(target=look)
        looker.start()
        try:
            for _ in range(300):
                with common.lock("x", wait=0):
                    pass
        finally:
            stop.set()
            looker.join()


class Processes(Project):
    def test_run_gives_code_and_text(self):
        done = common.run([*PY, "import sys; print('é'); print('no', file=sys.stderr); sys.exit(3)"], 30)
        self.assertEqual((done.returncode, done.stdout, done.stderr), (3, "é\n", "no\n"))

    def test_at_its_limit_run_kills_the_whole_tree(self):
        beat = self.main / "beat"
        child = f"import time\nwhile 1: open({str(beat)!r}, 'a').write('x'); time.sleep(.05)"
        done = common.run([*PY, f"import subprocess,sys; subprocess.Popen({PY + [child]!r}).wait()"], 3)
        self.assertEqual(done.returncode, 124)
        self.assertIn("stopped after 3 s", done.stderr)
        time.sleep(0.5)  # the last beat may still be on its way when the kill returns
        size = beat.stat().st_size
        time.sleep(0.5)
        self.assertEqual(beat.stat().st_size, size)

    def test_run_does_not_wait_for_a_grandchild_that_stays(self):
        stay = [*PY, "import time; time.sleep(8)"]
        start = time.monotonic()
        # Not in the scratch folder: a process that stands in it keeps it from being removed.
        common.run([*PY, f"import subprocess; subprocess.Popen({stay!r})"], 30, cwd=CORE)
        self.assertLess(time.monotonic() - start, 6)

    def test_a_detached_child_outlives_its_caller_without_the_callers_marks(self):
        out = self.main / "out.json"
        child = f"import json,os,time; time.sleep(1); open({str(out)!r}, 'w').write(json.dumps(sorted(os.environ)))"
        code = f"import sys; sys.path.insert(0, {str(CORE)!r}); import common; common.detach({PY + [child]!r})"
        env = {**os.environ, "KIT_TICK": "1", "VIBECODE_MAIN": "1", "GIT_DIR": "x", "KEEP_ME": "1"}
        self.assertEqual(common.run([*PY, code], 30, cwd=CORE, env=env).returncode, 0)
        self.assertTrue(until(lambda: out.is_file() and out.stat().st_size))
        names = json.loads(out.read_text())
        self.assertIn("KEEP_ME", names)
        self.assertEqual([n for n in names if n in ("KIT_TICK", "VIBECODE_MAIN", "GIT_DIR")], [])

    def test_git_answers_or_refuses(self):
        self.put(self.lane / "é.txt", "x")
        self.assertEqual(common.git("status", "--short", cwd=self.lane), "?? é.txt")
        with self.assertRaisesRegex(common.Refused, "nonsense"):
            common.git("nonsense")
        self.put(self.main / ".gitignore", "x\n")  # git answers this one in four lines
        with self.assertRaises(common.Refused) as no:
            git(self.lane, "commit", "-q", "--allow-empty", "-m", "x")
            self.put(self.lane / ".gitignore", "y\n")
            self.commit(self.lane)
            common.git("merge", "lane")
        self.assertRegex(str(no.exception), r"^gate: git merge lane: .*\.gitignore.*; fix: .+$")

    def test_the_engine_is_the_one_of_kit_json(self):
        common.write(self.main / ".kit/kit.json", {"engine": "fake"})
        self.assertEqual(common.engine().__name__, "engine.fake")
        common.write(self.main / ".kit/kit.json", {"engine": "../x"})
        with self.assertRaises(common.Refused):
            common.engine()
        self.assertEqual(Path(common.kit_cmd()[-1]), CORE / "kit.py")
