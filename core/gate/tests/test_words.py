"""`cli.main`: each word reaches its file, with `kit.py`'s command word in front and without it."""
import contextlib
import io
import unittest
from unittest import mock

from test_gate import core  # noqa: F401 - the guard, and the gate's folder on the path
import cli
import gate_flow
import gate_hold
import lock


class Words(unittest.TestCase):
    def test_a_word_goes_to_its_file(self):
        import gate
        for argv, file, rest in ((["run", "HEAD"], gate, ["run", "HEAD"]), (["flow", "--days", "1"], gate_flow, ["--days", "1"]),
                                 (["hold"], gate_hold, []), (["lock", "a", "b"], lock, ["a", "b"])):
            for front in ([], ["gate"]):
                with self.subTest(front + argv), mock.patch.object(file, "main", return_value=7) as called:
                    self.assertEqual(cli.main(front + argv), 7)
                    called.assert_called_once_with(rest)

    def test_a_refusal_never_reads_as_a_red_gate(self):
        import gate
        for raised, code in (("no such commit", 2), (2, 2), (None, 0)):
            with self.subTest(raised), mock.patch.object(gate, "main", side_effect=SystemExit(raised)):
                with contextlib.redirect_stderr(io.StringIO()):
                    self.assertEqual(cli.main(["gate", "run"]), code)


if __name__ == "__main__":
    unittest.main()
