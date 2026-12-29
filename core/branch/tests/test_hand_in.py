"""What stands around a hand-in: how far a job is, a skipped test, what runs beside the gate, a reviewer's mend, a word to all."""
import os
import unittest
from unittest import mock

import common
from branch import ready, shared
from plan import rows
from scratch import REPORT, Working

KIT = common.HERE.relative_to(common.root(common.HERE)).as_posix()


class Reviewed(Working):
    def session(self, role, name="a"):
        return mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": common.engine().session_id(role, name)})

    def parts(self, *names, more=""):
        """The kit has these parts, and its stub does `more`."""
        stub = (self.top / KIT / "kit.py").read_text("utf-8")
        self.commit("parts", {f"{KIT}/{x}/cli.py": "" for x in names} | {f"{KIT}/kit.py": stub + more}, cwd=self.top)


class Mend(Reviewed):
    def test_no_mend_goes_in_unread(self):
        """Both ways in are shut for the reviewer too, before anything is written; its plain verdict counts as ever."""
        head = self.built(files={"a/x.txt": "one\ntwo\n"})
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.put("a/r.md", "Good.\nLooked at: all\nNot looked at: nothing\n")
        self.put("a/mend.patch", "--- a/a/x.txt\n+++ b/a/x.txt\n@@ -1,2 +1,2 @@\n-one\n+mended\n two\n")
        verdict, patch = ["review", "a", "--head", head, "--verdict", "ready", "--file", str(self.work / "a/r.md")], str(self.work / "a/mend.patch")
        there = lambda: (self.at(), sorted(x.name for x in (self.work / "a").glob("review-*")), shared.dirty(self.wt / "a"))
        before = there()
        with self.session("reviewer"):
            self.assertEqual(self.kit(*verdict, "--mend", patch), (1, "gate: no mend goes in unread; fix: name it in the review"))
            self.assertEqual(there(), before)
            self.assertEqual(self.kit(*verdict)[0], 0)
            judged = there()
            self.assertNotEqual(judged, before)
            self.assertEqual(self.kit("mend", "a", patch), (1, "gate: no mend goes in unread; fix: name it in the review"))
        self.assertEqual(there(), judged)


class HandIn(Reviewed):
    def test_a_test_that_is_skipped_now(self):
        self.built()
        self.parts(more="if argv[0] == 'level':\n    path = work / argv[1] / 'level.json'\n    common.write(path, {**common.read(path), 'tests_skipped': ['test_one', 'test_two']})\n")
        for lines, code, word in [("", 1, "does not say why: test_one, test_two;"), ("- test_one -> skipped: needs macOS\n- test_two -> skipped\n", 1, "why: test_two;"),
                                  ("- test_one -> skipped: needs macOS\n- `test_two` -> none: it comes back with b\n", 0, "READY FOR REVIEW a")]:
            with self.subTest(lines):
                self.put("a/report.md", REPORT + lines)
                got, text = self.kit("ready", "a")
                self.assertEqual((got, word in text), (code, True), text)

    def test_skips_as_the_guard_finds_them(self):
        """In Python, in a table, in JavaScript; the one that was skipped before stops nothing."""
        py, js = "import pytest\n\n\ndef test_%s():\n    assert 1\n", "test('%s', () => {\n  go()\n})\n"
        old = "import pytest\n\n\n@pytest.mark.skip\ndef test_old():\n    assert 1\n"
        table = "import pytest\n\n\n@pytest.mark.parametrize('n', [1, %s])\ndef test_table(n):\n    assert n\n"
        self.commit("tests", {"tests/test_one.py": py % "one", "tests/test_table.py": table % "2", "tests/test_old.py": old, "tests/conftest.py": "A = 1\n", "web/a.test.js": js % "page"}, cwd=self.main)
        self.parts(more="if argv[0] == 'level':\n    from guard import level\n    path, head = work / argv[1] / 'level.json', common.git('rev-parse', 'HEAD', cwd=work.parent / 'jobs' / argv[1])\n"
                        "    got = level.of(common.main_tree(), common.git('merge-base', 'main', head, cwd=tree), head)\n"
                        "    common.write(path, {**common.read(path), 'tests_gone': got['tests_gone'], 'tests_skipped': got['tests_skipped']})\n")
        self.built(files={"tests/test_one.py": (py % "one").replace("def ", "@pytest.mark.skip\ndef "), "tests/test_table.py": table % "pytest.param(2, marks=pytest.mark.skip)",
                          "tests/test_old.py": old + "    assert 2\n", "tests/conftest.py": "A = 1\ncollect_ignore = ['test_old.py']\n", "web/a.test.js": (js % "page").replace("test(", "test.skip(")})
        code, text = self.kit("ready", "a")
        names = text.partition("the report does not say why: ")[2].partition("; fix:")[0].split(", ")
        self.assertEqual((code, sorted(names)), (1, ["page", "test_one", "test_table", "tests/conftest.py"]), text)
        self.put("a/report.md", REPORT + "".join(f"- {x} -> skipped: needs a server\n" for x in names))
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_the_lines_that_a_report_owes(self):
        """A row that it covers is one; what the gate lets pass changes with a why, which the merge commit keeps."""
        self.commit("lists", {".kit/known-reds.json": "{}"}, cwd=self.main)
        head = self.built(files={".kit/known-reds.json": '{"reds": []}'})
        for lines, code, word in [("", 1, "does not say why: .kit/known-reds.json;"), ("Gate lists:\n", 1, "does not say why"), ("Gate lists: none.\n", 1, "does not say why"),
                                  ("Gate lists: one is healed\nCovers: gone-row\n", 1, "covers gone-row, and no row"), ("Gate lists: one is healed\nCovers:\n\nMore.\n", 1, "Covers: that names nothing"), ("- **Gate lists:** one is healed\nCovers: none\n", 0, "READY FOR REVIEW a")]:
            with self.subTest(lines):
                self.put("a/report.md", REPORT + lines)
                got, text = self.kit("ready", "a")
                self.assertEqual((got, word in text), (code, True), text)
        self.assertEqual(ready.allowed({"head": head, "tests_skipped": ["t"]}, "## Removed tests\n- t -> skipped: slow\n\nGate lists: healed\n"), {"skipped": ["t: slow"], "no_test": None, "gate_lists": "healed"})

    def test_a_row_that_it_covers_wants_a_review(self):
        """Also in a job so small that it would go in with none."""
        self.commit("rows", {"docs/BACKLOG.md": "| # | Batch | Status |\n|---|---|---|\n| 1 | `b` B | ready |\n| 2 | `c.d` C | ready |\n"}, cwd=self.top)
        self.put("stub.json", {"level": "quick"})
        self.built()
        for lines, want in ("", False), ("Covers: b\n", True):
            with self.subTest(lines):
                self.put("a/report.md", REPORT + lines)
                self.assertEqual(self.kit("ready", "a")[0], 0)
                self.assertEqual(any("--raise read" in x for x in self.calls("level")), want)
        for text, want in [("Covers: `b`, c.d.", ["b", "c.d"]), ("- **Covers:**\n- `b`\n- c.d\n\nMore.", ["b", "c.d"]), ("Covers: b\nCovers: c.d", ["b", "c.d"]), ("Covers: none.", []), ("Covers:\n\n- b\n\n- c.d\n\nMore.", ["b", "c.d"]),
                           ("- Covers:\n- Gate lists: none", []), ("- Covers:\n- b\n- Gate lists: none", ["b"]), ("- Covers:\n  - b, c.d\n- No test: x", ["b", "c.d"]), ("Covers: b, c.d, b.", ["b", "c.d"]),
                           ("- **Covers:**\n- **Gate lists:** x", []), ("It covers: b", [])]:
            with self.subTest(text):
                self.assertEqual(ready.covers(text), want)

    def test_a_number_written_by_hand_and_notes_that_break(self):
        self.built()
        with mock.patch.object(rows, "by_hand", lambda tree: ["docs/DECISIONS.md:9: 12"]):
            self.assertIn("docs/DECISIONS.md:9: 12; fix: write DNEW-a for it", self.kit("ready", "a")[1])
        self.parts("vault", more="if argv[0] == 'vault':\n    print('vault: a.md names b.md, which is not there')\n    sys.exit(1)\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)  # nobody built notes here
        self.put("kit/vault.json", {"rev": "x"}), self.commit("more", {"a/y.txt": "y"}, cwd=self.wt / "a")
        self.assertIn("a.md names b.md, which is not there; fix:", self.kit("ready", "a")[1])

    def test_a_doc_over_its_limit_is_named(self):
        """The limits lie in the hidden folder, and the lane of a project has none: no doc was ever named."""
        self.built()
        self.parts("docs", more="if argv[0] == 'docs':\n    print('over docs/a.md: 900 lines')\n")
        self.commit("limits", {".kit/docs.json": "{}"}, cwd=self.top)
        self.assertIn("over a limit, which stops nothing; the librarian's round trims it: docs/a.md: 900 lines", self.kit("ready", "a")[1])

    def test_what_runs_beside_the_gate(self):
        self.built()
        self.kit("ready", "a")
        self.assertEqual([self.calls(x) for x in ("prove", "pack", "walk", "ready")], [[], [], [], []])
        self.parts("pack", "walk", more="if argv[0] == 'prove':\n    sys.exit('gate: it broke; fix: none')\nif argv[0] == 'ready':\n    from branch import cli\n    sys.exit(cli.main(argv))\n")
        head = self.commit("more", {"a/y.txt": "y"}, cwd=self.wt / "a")
        for steps, want in ("it", ["prove a", "pack a", "walk a"]), ("nothing to see: a guard", ["prove a", "pack a"]):
            with self.subTest(steps):
                for call in (self.work / "calls").glob("[0-9]*"):  # not one that is just being written
                    call.unlink()
                self.put("a/report.md", REPORT.replace("## Try\nit", f"## Try\n{steps}"))
                self.assertEqual(self.kit("ready", "a")[0], 0)
                self.until(lambda: len(self.calls("p") + self.calls("walk")) == len(want), 90)
                self.assertEqual(self.calls("p") + self.calls("walk"), want)
                self.until(lambda: not common.locked("beside-a"), 90)
        self.assertIn(f"{head[:12]} kit prove: exit 1 gate: it broke", self.record("a/beside.log"))
        for call in (self.work / "calls").glob("[0-9]*"):  # not one that is just being written
            call.unlink()
        self.assertEqual((ready.run_beside("a", self.shas[0]), self.calls("p")), (0, []))  # the job is further by now

    def test_how_far_a_job_is(self):
        self.start("a"), self.start("b")
        self.assertIn("\n  0 ahead of main, 0 behind", self.kit("batch", "a")[1])
        for name in "ab":
            self.commit(name, {"web/page.txt": f"{name}\n"}, cwd=self.wt / name)
        self.merge("b")
        self.parts(more="if argv[:2] == ['gate', 'plan']:\n    print('PLAN x (auto)\\n  run  unit [host]: web\\n  skip e2e: nothing')\n")
        common.write(self.wt / "a/new.txt", "x")
        before = common.git("status", "--porcelain", cwd=self.wt / "a")
        self.assertEqual(self.kit("batch", "a")[1].splitlines()[1:], [
            "  1 ahead of main, 1 behind; not committed: new.txt", "  clashes with main in web/page.txt: its builder runs git merge main in the lane",
            "  the gate would run: unit [host]: web"])
        self.assertEqual(common.git("status", "--porcelain", cwd=self.wt / "a"), before)
        tip = self.at()
        self.put(f"ci/{tip[:8]}/gate.pid", f"pid {os.getpid()}\n"), self.put("e2e.lock", f"gate-1234abcd 10:00\npid {os.getpid()}\n"), self.put("old.lock", "x\n")
        os.utime(self.work / "old.lock", (1e9, 1e9))
        self.assertEqual(self.kit("batch", "a")[1].splitlines()[4:], ["  its gate is at work or waits", "  lock e2e: gate-1234abcd 10:00"])

    def test_a_word_to_everyone_at_work(self):
        self.built(), self.start("b"), self.start("c", "--no-spawn")
        self.kit("ready", "a")
        engine = common.engine()
        engine.start("reviewer", "a", "go", "k", "m", None)
        with self.session("builder", "b"):
            self.assertIn("is the coordinator's", self.kit("tell", "--all", "x")[1])
        self.assertEqual(self.kit("tell", "--all", " ")[0], 2)
        code, text = self.kit("tell", "--all", "Use the new tool.")
        self.assertEqual((code, text), (1, "TOLD 1: reviewer a\nNOT TOLD, no open session: builder b"))
        engine.start("builder", "b", "go", "k", "m", None)
        self.assertEqual(self.kit("tell", "--all", "Use the new tool."), (0, "TOLD 2: reviewer a, builder b"))
        self.assertEqual([sum("new tool" in m["text"] for m in engine.messages(engine.session_id(*x))) for x in (("reviewer", "a"), ("builder", "b"))], [1, 1])

    def test_a_place_on_another_machine(self):
        code, text = self.kit("start", "a", "--title", "t", "--brief", str(self.work / "brief.md"), "--touch", "a/", "--on", "second")
        self.assertEqual((code, "no part for builders on other machines yet, so a starts here" in text, "STARTED a " in text), (0, True, True), text)


if __name__ == "__main__":
    unittest.main()
