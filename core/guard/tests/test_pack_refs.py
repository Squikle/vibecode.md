"""`main_hook.mjs` on real git: `pack-refs` and `gc`, which move `main` from its own file into `packed-refs`, pass; a real
deletion of `main` is refused however `main` is stored at that moment. `main` in any letter case is `main`, and a file of
refs that cannot be read lets nothing pass. A scratch repository in the temp folder."""
import contextlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

import guard_run

PACK = (("pack-refs", "--all"), ("gc", "-q"), ("gc", "-q", "--prune=now"))
NAMES = ("refs/heads/Main", "refs/heads/MAIN", "refs/Heads/main", "refs/head\u017f/main", "REFS/heads/main", "ref\u017f/heads/main")
DELETE = (("branch", "-D", "main"), ("update-ref", "-d", "refs/heads/main"), ("update-ref", "--no-deref", "-d", "refs/heads/main"))


@contextlib.contextmanager
def held(file):
    """`file` cannot be read, as on Windows while another git replaces it. Gives the call that ends that."""
    if sys.platform != "win32":
        mode = file.stat().st_mode
        file.chmod(0)
        yield lambda: file.chmod(mode)
        return file.chmod(mode)
    import ctypes
    k = ctypes.WinDLL("kernel32")
    k.CreateFileW.restype, k.CloseHandle.argtypes = ctypes.c_void_p, [ctypes.c_void_p]
    handle = [k.CreateFileW(str(file), 0x80000000, 0, None, 3, 0, None)]  # read, shared with nobody
    assert handle[0] != ctypes.c_void_p(-1).value, file
    free = lambda: handle and k.CloseHandle(handle.pop())
    try:
        yield free
    finally:
        free()


@unittest.skipIf(guard_run.NODE is None or shutil.which("git") is None, "no node or git")
class PackRefs(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root, self.lane = self.tmp / "r", self.tmp / "lane"
        self.root.mkdir()
        self.ok("init", "-q", "-b", "main")
        self.ok("commit", "-q", "--allow-empty", "-m", "a")
        self.ok("branch", "side")
        self.ok("worktree", "add", "-q", "-b", "lane", str(self.lane))
        done = subprocess.run([guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "install", str(self.root)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.assertTrue(done.stdout.startswith("installed: "), done.stdout + done.stderr)

    def git(self, *a, at=None):
        env = {k: v for k, v in os.environ.items() if k not in ("VIBECODE_MAIN", "GIT_DIR")}
        return subprocess.run(["git", "-C", str(at or self.root), "-c", "user.name=t", "-c", "user.email=t@t", *a], env=env,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def ok(self, *a, at=None):
        done = self.git(*a, at=at)
        self.assertEqual((done.returncode, "main-guard" in done.stderr), (0, False), f"{a}: {done.stderr}")
        return done.stdout.strip()

    def stored(self):  # (main in its own file, main in `packed-refs`)
        packed = self.root / ".git" / "packed-refs"
        return ((self.root / ".git" / "refs" / "heads" / "main").exists(),
                packed.exists() and " refs/heads/main\n" in packed.read_text(encoding="utf-8"))

    def refused(self, state):
        self.assertEqual(self.stored(), state)
        head = self.ok("rev-parse", "main")
        self.ok("switch", "-q", "side")  # git itself keeps a branch that is checked out
        for at in (self.root, self.lane):
            for call in DELETE:
                with self.subTest(state=state, at=at.name, call=call):
                    done = self.git(*call, at=at)
                    self.assertNotEqual(done.returncode, 0)
                    self.assertIn("main-guard (git hook): `main` moves to nothing: a deletion", done.stderr)
                    self.assertEqual((self.ok("rev-parse", "refs/heads/main"), self.stored()), (head, state))
        self.ok("switch", "-q", "main")

    def test_packing_passes_and_a_deletion_of_main_never_does(self):
        self.refused((True, False))
        for n, call in enumerate(PACK):
            for at in (self.root, self.lane):
                self.ok("commit", "-q", "--allow-empty", "-m", f"{n} {at.name}")
                head = self.ok("rev-parse", "main")
                with self.subTest(call=call, at=at.name):
                    self.ok(*call, at=at)
                    self.assertEqual((self.ok("rev-parse", "main"), self.stored()), (head, (False, True)))
        self.refused((False, True))
        self.ok("commit", "-q", "--allow-empty", "-m", "past the packed one")
        self.refused((True, True))
        self.ok("pack-refs", "--all", "--no-prune")  # in both places, at the same commit
        self.refused((True, True))

    def asked(self, old, new, name="refs/heads/main", at=None):  # the hook alone, on the update git would show it
        file = self.tmp / "asked"
        file.write_bytes(f"{old} {new} {name}\n".encode())
        return self.git("hook", "run", f"--to-stdin={file}", "reference-transaction", "--", "prepared", at=at)

    def lanes_commit(self):
        self.ok("commit", "-q", "--allow-empty", "-m", "lane", at=self.lane)
        return self.ok("rev-parse", "lane")

    def test_main_in_another_spelling_is_main(self):
        self.ok("commit", "-q", "--allow-empty", "-m", "b")
        self.lanes_commit()
        self.ok("fetch", "-q", ".", "main:old", "side:first")
        self.ok("switch", "-q", "side")
        self.ok("init", "-q", "--bare", "-b", "main", str(self.tmp / "o.git"))
        self.ok("push", "-q", str(self.tmp / "o.git"), "main")
        head = self.ok("rev-parse", "refs/heads/main")
        for packed in (False, True):
            for name in NAMES:
                if packed:
                    self.ok("pack-refs", "--all")
                for call in (("fetch", ".", f"lane:{name}"), ("fetch", ".", f"+first:{name}"), ("update-ref", name, "first"),
                             ("branch", "-D", name[11:]), ("update-ref", "-d", name)):
                    with self.subTest(packed=packed, call=call):
                        done = self.git(*call, at=self.lane)
                        self.assertEqual(self.git("rev-parse", "-q", "--verify", "refs/heads/main").stdout.strip(), head)
                        if name in NAMES[:4] and call[0] != "branch":  # `branch -D Main` does not find a packed `main`
                            self.assertIn("main-guard (git hook): ", done.stderr)
                    if self.git("rev-parse", "-q", "--verify", "refs/heads/main").stdout.strip() != head:
                        self.git("-c", "core.hooksPath=none", "update-ref", "refs/heads/main", head)
        for name in NAMES[:4]:
            with self.subTest(push=name):
                self.assertIn("main-guard (git hook): a push of", self.git("push", str(self.tmp / "o.git"), f"lane:{name}").stderr)

    def test_refs_that_cannot_be_read_let_nothing_pass(self):
        first = self.ok("rev-parse", "main")
        self.ok("commit", "-q", "--allow-empty", "-m", "b")
        main, git = self.ok("rev-parse", "main"), self.root / ".git"
        self.ok("switch", "-q", "--detach", at=self.lane)
        self.ok("reset", "-q", "--soft", main, at=self.lane)
        self.ok("switch", "-q", "-C", "lane", at=self.lane)
        lane = self.lanes_commit()
        own = self.ok("commit-tree", "-m", "new", "-p", main, "main^{tree}")  # what a commit on `main` shows the hook
        for at in ("packed-refs", "refs/heads/main", "refs/heads/lane"):
            self.ok("pack-refs", "--all", "--no-prune")
            if at != "packed-refs":
                self.ok("pack-refs", "--all")
                (git / at).parent.mkdir(parents=True, exist_ok=True)
                (git / at).write_text((main if at.endswith("main") else lane) + "\n", encoding="utf-8")
            for what, old, new in (("a rewind", main, first), ("a rewind with no old value", "0" * 40, first),
                                   ("a lane's commit", main, lane), ("a lane's commit with no old value", "0" * 40, lane)):
                with self.subTest(held=at, move=what), held(git / at):
                    done = self.asked(old, new)
                    self.assertEqual(done.returncode, 1, done.stderr)
                    if at == "packed-refs":
                        self.assertRegex(done.stderr, "could not be read.*run it again")
            with self.subTest(held=at, move="a commit on `main`, the file free again after 0.6 s"), held(git / at) as free:
                threading.Timer(0.6, free).start()
                done = self.asked(main, own)
                self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.ok("-c", "core.hooksPath=none", "update-ref", "-d", "refs/heads/main")
        self.ok("-c", "core.hooksPath=none", "update-ref", "refs/heads/main", main)
        for at, stored in (("refs/heads/main", (True, False)), ("packed-refs", (False, True))):
            if at == "packed-refs":
                self.ok("pack-refs", "--all")
            self.assertEqual(self.stored(), stored)
            with self.subTest("held, and `main` nowhere else", held=at), held(git / at):
                self.assertEqual(self.asked("0" * 40, first).returncode, 1)
        with self.subTest("no `main` yet"):
            self.ok("-c", "core.hooksPath=none", "update-ref", "-d", "refs/heads/main")
            self.assertEqual(self.asked("0" * 40, own).returncode, 0)

    def test_what_git_shows_for_a_prune_passes_only_with_main_packed_and_no_lock(self):
        lock = self.root / ".git" / "packed-refs.lock"

        def hook(head):
            return self.asked(head, "0" * 40).returncode

        head = self.ok("rev-parse", "main")
        self.assertEqual(hook(head), 1, "only in its own file")
        self.ok("pack-refs", "--all", "--no-prune")
        self.assertEqual(hook(head), 0, "in both places")
        self.assertEqual(hook("0" * 40), 1, "no old value")
        lock.write_bytes(b"")
        self.assertEqual(hook(head), 1, "somebody holds the lock: a deletion")
        lock.unlink()
        self.ok("commit", "-q", "--allow-empty", "-m", "b")
        self.assertEqual((hook(self.ok("rev-parse", "main")), hook(head)), (1, 1), "packed at an older commit")


if __name__ == "__main__":
    unittest.main()