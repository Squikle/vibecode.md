"""`cli.main`: each word reaches its file, with `kit.py`'s command word in front and without it."""
import contextlib
import io
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from test_gate import core  # noqa: F401 - the guard, and the gate's folder on the path
import cli
import gate_flow
import gate_hold
import lock


class Words(unittest.TestCase):
    def setUp(self):
        none = mock.patch.object(cli, "project_gate", return_value="")
        none.start()
        self.addCleanup(none.stop)

    def test_a_word_goes_to_its_file(self):
        gate = types.SimpleNamespace(main=None, parser=cli.gate_file().parser)
        for argv, file, rest in ((["run", "HEAD"], gate, ["run", "HEAD"]), (["flow", "--days", "1"], gate_flow, ["--days", "1"]),
                                 (["hold"], gate_hold, []), (["lock", "a", "b"], lock, ["a", "b"])):
            for front in ([], ["gate"]):
                with self.subTest(front + argv), mock.patch.object(file, "main", return_value=7) as called, \
                        mock.patch.object(cli, "gate_file", return_value=gate):
                    self.assertEqual(cli.main(front + argv), 7)
                    called.assert_called_once_with(rest, **({"heard": False} if file is gate else {}))  # only a `ship` with the owner's word is heard

    def test_as_kit_py_calls_it(self):
        """As the package's `gate.cli`: the name `gate` is taken by the package, and `gate.py` still answers."""
        core_dir = Path(__file__).resolve().parents[2]
        call = f"import sys, importlib; sys.path.insert(0, {str(core_dir)!r}); " \
               "sys.exit(importlib.import_module('gate.cli').main(['gate', 'bogus']))"
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", "-c", call], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 2)
        self.assertIn("invalid choice: 'bogus'", done.stderr)

    def test_a_refusal_never_reads_as_a_red_gate(self):
        gate = types.SimpleNamespace(main=None, parser=cli.gate_file().parser)
        for raised, code in (("no such commit", 2), (2, 2), (None, 0)):
            with self.subTest(raised), mock.patch.object(gate, "main", side_effect=SystemExit(raised)), \
                    mock.patch.object(cli, "gate_file", return_value=gate):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(cli.main(["gate", "run"]), code)


if __name__ == "__main__":
    unittest.main()
