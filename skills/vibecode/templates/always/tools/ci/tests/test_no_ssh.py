import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import no_ssh

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hosts  # noqa: E402

HOST = {"name": "box", "ssh": "nobody@host.invalid", "folder": "ci/gate", "os": "linux"}  # .invalid never resolves


class NoSsh(unittest.TestCase):
    def test_what_reaches_another_machine(self):
        stand = str(Path(tempfile.gettempdir()) / "t" / "ssh")
        for argv, refused in ((hosts.carrier(HOST), True), (["C:\\Windows\\System32\\OpenSSH\\ssh.exe", "box"], True),
                              (["scp", "a", "box:b"], True), (["rsync", "-a", "x", "box:y"], True),
                              (["sh", "-c", "cd x && ssh box true"], True), (["cmd", "/c", "echo x & scp a b:c"], True),
                              (["bash", "-c", "echo 'ssh: connect to host box port 22' >&2; exit 255"], False),
                              (["git", "status"], False), ([stand, "box"], False), ([], False)):
            with self.subTest(argv=argv):
                self.assertEqual(bool(no_ssh.reach(argv)), refused)

    def test_a_run_is_refused_before_it_starts(self):
        for run in (lambda: subprocess.run(hosts.ssh(HOST, "status")), lambda: os.system("ssh nobody@host.invalid true")):
            with self.assertRaisesRegex(PermissionError, "no_ssh: a test reached for another machine"):
                run()

    def test_git_never_runs_ssh(self):
        done = subprocess.run(["git", "ls-remote", "nobody@host.invalid:repo"], capture_output=True, text=True,
                              timeout=60)
        self.assertNotEqual(done.returncode, 0)
        self.assertRegex(done.stderr, r"transport 'ssh' not allowed")

    def test_each_test_file_carries_the_guard(self):
        """A new root file that forgets the import would run unguarded."""
        for f in sorted(Path(__file__).parent.glob("test_*.py")):
            with self.subTest(f.name):
                self.assertRegex(f.read_text(encoding="utf-8"), re.compile(r"^(import no_ssh|from test_gate import)",
                                                                           re.M))


if __name__ == "__main__":
    unittest.main()
