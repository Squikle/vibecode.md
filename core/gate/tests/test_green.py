"""What a gate may call green: a part's result from its run, a known red by its whole id, a result file never half."""
import json
import os
import subprocess
import unittest
from pathlib import Path
from unittest import mock

from test_gate import Base, core, gate, gate_part, gate_reds, gate_ship

PASS, FAIL = '<testcase classname="t" name="a"/>', '<testcase classname="t" name="a"><failure message="no"/></testcase>'
SKIP = '<testcase classname="t" name="a"><skipped/></testcase>'


class Part(Base):
    def test_a_parts_result(self):
        """The command's exit code and the report it left (None: no file), and what the gate makes of them."""
        junit = {"junit": "out.xml"}
        for name, more, code, cases, verdict, said in (
                ("one test passed", junit, 0, PASS, "GREEN", ""),
                ("one failed", junit, 1, FAIL, "NEW-RED", ""),
                ("no report", junit, 0, None, "ERROR", "no JUnit report"),
                ("a report cut off", junit, 0, "<", "ERROR", "out.xml: "),
                ("it broke, and no test is red", junit, 1, PASS, "ERROR", "with no red test"),
                ("its time is over", junit, -9, PASS, "ERROR", "timed out after"),
                ("no test in the report", junit, 0, "", "ERROR", "ran no test"),
                ("every test skipped", junit, 0, SKIP, "ERROR", "ran no test"),
                ("marked as a part without tests", {**junit, "no_tests": True}, 0, "", "GREEN", ""),
                ("no `junit`: its exit code counts", {}, 0, None, "GREEN", ""),
                ("no `junit`, and it failed", {}, 1, None, "NEW-RED", "")):
            def ran(args, cwd=None, **_):
                if cases is not None:
                    (Path(cwd) / "out.xml").write_text(f"<testsuite>{cases}</testsuite>", encoding="utf-8")
                return subprocess.CompletedProcess(args, code, "", "")
            with self.subTest(name), mock.patch.object(core, "run", ran):
                part = {"name": "unit", "cmd": "x", "light": True, "machine": "dev", **more}
                (self.main / "out.xml").unlink(missing_ok=True)
                got = gate_part.run_part(part, {**self.config, "name": "dev"}, self.main, self.main, "a" * 40)
                gate_reds.rerun([got], [part], self.config, self.main, self.main, "a" * 40, [])
                self.assertEqual(gate_reds.verdict([got]), verdict, got)
                self.assertIn(said, got.get("error", ""))
                if verdict != "ERROR":  # the count makes a listed red KNOWN-RED, never GREEN
                    self.assertEqual(got["failed"], int(verdict == "NEW-RED"))

    def test_a_red_is_green_alone_only_when_that_test_passed(self):
        """The part's `t::a` is red; what each run of it alone leaves (None: no report) with exit 0."""
        other = PASS.replace('"a"', '"b"')
        for name, more, cases, want in (
                ("it passed", {}, PASS, "KNOWN-RED"), ("no report", {}, None, "NEW-RED"),
                ("a report without a test", {}, "", "NEW-RED"), ("another test passed", {}, other, "NEW-RED"),
                ("it was skipped", {}, SKIP, "NEW-RED"), ("red in the report", {}, FAIL, "NEW-RED"),
                ("a report cut off", {}, "<", "NEW-RED")):
            calls = []

            def ran(args, cwd=None, **_):
                calls.append(args)
                text = FAIL if len(calls) == 1 else cases
                if text is not None:
                    (Path(cwd) / "out.xml").write_text(f"<testsuite>{text}</testsuite>", encoding="utf-8")
                return subprocess.CompletedProcess(args, int(len(calls) == 1), "", "")
            with self.subTest(name), mock.patch.object(core, "run", ran):
                part = {"name": "unit", "cmd": "x", "rerun": "x {name}", "light": True, "machine": "dev",
                        "junit": "out.xml", **more}
                (self.main / "out.xml").unlink(missing_ok=True)
                got = gate_part.run_part(part, {**self.config, "name": "dev"}, self.main, self.main, "a" * 40)
                gate_reds.rerun([got], [part], self.config, self.main, self.main, "a" * 40, [])
                self.assertGreater(len(calls), 1)
                self.assertEqual(gate_reds.verdict([got]), want, got)

    def test_a_known_red_is_one_whole_test(self):
        red = {"id": "a.spec.ts::menu > login", "name": "menu > login", "classname": "a.spec.ts", "file": "a.spec.ts"}
        for entry, want in (({"test": "a.spec.ts::menu > login"}, True),
                            ({"test": "a.spec.ts", "title": "menu > login"}, True),
                            ({"test": "a.spec.ts", "title": "login"}, False), ({"test": "a.spec.ts"}, False),
                            ({"test": "b.spec.ts", "title": "menu > login"}, False)):
            with self.subTest(entry):
                self.assertEqual(bool(core.listed(red, {"name": "e2e", "machine": "dev"}, [entry])), want)


class ResultFile(Base):
    def test_a_write_that_breaks_leaves_the_earlier_result_whole(self):
        """The disk is full, the gate is killed: by the last step, the new file's rename, nothing is changed yet."""
        sha, path = "abcdef12" * 5, self.main / ".work" / "ci" / "abcdef12.json"
        old = {"sha": sha, "verdict": "GREEN", "seconds": 1, "parts": [], "skipped": [], "shipped": {}}
        plan = {"sha": sha, "mode": "auto", "base": "main", "since": "", "options": {}, "parts": [], "skipped": [],
                "why": {}, "files": 0}
        config = {**self.config, "parts": [], "docs_only": [], "base": "main"}

        def full(new, at, real=os.replace):
            if Path(at) == path:
                raise OSError("disk full")
            real(new, at)

        def shipped():
            with mock.patch.object(gate_ship, "under", return_value=True), \
                    mock.patch.object(core, "run", lambda args, **_: subprocess.CompletedProcess(args, 0, "origin", "")):
                gate_ship.ship(sha, mock.Mock(dry_run=False, config=None), {**config, "ship": {"tree": str(self.main)}})
        for name, write in (("the gate's end", lambda: gate.do_run(config, plan, False)),
                            ("the ship's note in it", shipped)):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(old), encoding="utf-8")
            with self.subTest(name), mock.patch.object(gate_reds, "load_known", return_value=[]):
                with mock.patch("os.replace", full), self.assertRaises(OSError):
                    write()
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), old)
                write()
                self.assertNotEqual(json.loads(path.read_text(encoding="utf-8")), old)


if __name__ == "__main__":
    unittest.main()
