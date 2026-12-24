"""The few lines that stand at the older place of four command files: they run the new one, as an import and as a program,
from the clone and from an installed skill that has no machine/ yet."""
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

TOP = Path(__file__).resolve().parents[3]
OLD = TOP / "skills/vibecode/scripts"
NAMES = ("kit_install.py", "kit_update.py", "projects.py", "vibecode_cli.py")


@unittest.skipUnless((OLD / NAMES[0]).is_file(), "the older kit is gone")
class Moved(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.t, ignore_errors=True)

    def load(self, path):
        spec = importlib.util.spec_from_file_location(path.stem, path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_one_text_and_the_new_files_names(self):
        self.assertEqual(len({(OLD / name).read_bytes() for name in NAMES}), 1)
        for name, has in zip(NAMES, ("install_global", "update", "core_root", "install")):
            with self.subTest(name):
                mod = self.load(OLD / name)
                self.assertEqual((Path(mod.__file__), callable(getattr(mod, has))), (TOP / "machine/command" / name, True))
                with mock.patch.object(mod, has, "patched"):  # one namespace: a patch reaches the new code
                    self.assertEqual(vars(mod)[has], "patched")

    def test_an_installed_copy_without_machine_finds_the_clone(self):
        """By `vibecode` on PATH: the clone's own bin, or the file that `vibecode install` wrote. None: one line, no trace."""
        skill = self.t / "opencode/skills/vibecode/scripts"
        skill.mkdir(parents=True)
        for name in NAMES:
            shutil.copy2(OLD / name, skill / name)
        shim, nt = self.t / "bin", os.name == "nt"
        shim.mkdir()
        file = shim / ("vibecode.cmd" if nt else "vibecode")
        file.write_text(f'@echo off\ncall "{TOP}\\bin\\vibecode.cmd" %*\n' if nt else f'#!/bin/sh\nexec "{TOP}/bin/vibecode" "$@"\n')
        file.chmod(0o755)
        for what, path, rc in (("his shim", shim, 0), ("the clone's bin", TOP / "bin", 0), ("none", self.t, 1)):
            with self.subTest(what):
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(skill / "vibecode_cli.py"), "--help"], capture_output=True,
                                      text=True, encoding="utf-8", env={**os.environ, "PATH": str(path)})
                self.assertEqual((done.returncode, "Traceback" in done.stderr), (rc, False), done.stdout + done.stderr)
                self.assertEqual("start `vibecode` once" in done.stderr, bool(rc), done.stderr)


if __name__ == "__main__":
    unittest.main()
