"""The tools that run `opencode session export` pass it the whole command on every OS (E1: with `shell=True` and a
list, a POSIX shell ran the first word alone). A stand-in `opencode` first on PATH writes the arguments it got."""
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]


class Export(unittest.TestCase):
    def test_each_tool_gives_opencode_its_arguments(self):
        for tool, args in (("cache-ttl.py", ["ses_abc"]), ("tokens-since.py", ["--since", "2026-01-01T00:00:00+00:00",
                                                                                "lane=ses_abc"])):
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as tmp:
                got = Path(tmp) / "argv.txt"
                if os.name == "nt":
                    (Path(tmp) / "opencode.bat").write_text('@echo %*> "%FAKE_ARGV%"\r\n', encoding="utf-8")
                else:
                    (Path(tmp) / "opencode").write_text('#!/bin/sh\necho "$@" > "$FAKE_ARGV"\n', encoding="utf-8")
                    (Path(tmp) / "opencode").chmod(0o755)
                env = {**os.environ, "PATH": f"{tmp}{os.pathsep}{os.environ.get('PATH', '')}", "FAKE_ARGV": str(got)}
                subprocess.run([sys.executable, "-I", str(WORK / tool), *args], capture_output=True, env=env,
                               timeout=60)
                self.assertEqual(got.read_text(encoding="utf-8").strip() if got.exists() else "",
                                 "session export ses_abc")

    def test_no_opencode_on_path_is_refused_with_the_fix(self):
        for tool, args in (("cache-ttl.py", ["ses_abc"]), ("tokens-since.py", ["lane=ses_abc"]),
                           ("role_data.py", ["prices"])):
            with self.subTest(tool=tool), tempfile.TemporaryDirectory() as tmp:
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", str(WORK / tool), *args], capture_output=True,
                                      text=True, encoding="utf-8", env={**os.environ, "PATH": tmp}, timeout=60)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertIn("no `opencode` on PATH: install OpenCode or add its folder to PATH", done.stderr)


if __name__ == "__main__":
    unittest.main()
