"""`kit ready`, `kit review`: what stands in the way of a commit, and the records when nothing does."""
import hashlib
import json
import unittest
from unittest import mock

import common
from branch import ready, shared
from scratch import DAY, REPORT, Working


class Ready(Working):
    def test_ready_once(self):
        head = self.built()
        base = common.git("rev-parse", "main")
        line = f"READY FOR REVIEW a base={base[:12]} head={head[:12]}"
        for _ in range(2):  # the second time it starts nothing
            self.assertEqual(self.kit("ready", "a"), (0, line))
        self.until(lambda: (self.record("a/gate.json") or {}).get("exit") == 0)
        self.assertEqual(len(self.calls("gate run")), 1)
        rec = self.record("a/ready.json")
        self.assertEqual((rec["base"], rec["head"], rec["round"], rec["needs_yes"]), (base, head, 1, []))
        self.assertEqual(self.state(), "checking")
        self.put("a/x.md", "good")
        self.assertEqual(self.kit("review", "a", "--head", head[:12], "--verdict", "ready", "--file",
                                  str(self.work / "a/x.md")), (0, f"REVIEWED a 1 ready head={head[:12]}"))
        self.assertEqual(self.state(), "mergeable")

    def test_refusals_write_no_ready_record(self):
        self.built()
        lane = self.wt / "a"
        self.commit("neighbour", {"web/page.txt": "theirs\n"}, cwd=self.main)
        good = common.git("rev-parse", "HEAD", cwd=lane)

        def text(name, what):
            (lane / name).parent.mkdir(parents=True, exist_ok=True)
            (lane / name).write_text(what, encoding="utf-8")

        def report(what):
            self.put("a/report.md", what)

        def hook(body):
            common.write(self.main / ".kit/profile.py", f"def before_ready(batch):\n    {body}\n")
        gone = {"gone": ["test_one", "test_two"]}
        for name, change, word in [
                ("a changed file", lambda: text("a/x.txt", "more"), "not committed: a/x.txt"),
                ("an untracked file with a space and a dash", lambda: text("a/new — one.txt", "x"),
                 "not committed: a/new — one.txt;"),
                ("a staged rename is one file", lambda: common.git("mv", "a/x.txt", "a/y.txt", cwd=lane),
                 "not committed: a/y.txt;"),
                ("another branch", lambda: common.git("switch", "-q", "-c", "side", cwd=lane), "on side, not on a"),
                ("no commit", lambda: common.git("reset", "-q", "--hard", "main~1", cwd=lane), "no commit of its own"),
                ("a conflict with main", lambda: self.commit("c", {"web/page.txt": "mine\n"}, cwd=lane),
                 "a conflicts with main in web/page.txt; fix: in its lane, git merge main, then kit ready a"),
                ("no report", lambda: self.put("a/report.md", None), "lacks ## What changed, ## Try, ## Removed tests"),
                ("half a report", lambda: report("## What changed\n## Trying\n## Removed tests\n"), "lacks ## Try;"),
                ("a test gone, not named", lambda: (self.put("stub.json", gone), report(
                    REPORT + "- test_one -> test_other\n")), "not named: test_two"),
                ("gone without a why", lambda: (self.put("stub.json", gone), report(
                    REPORT + "- test_one -> none\n- test_two -> none:\n")), "not named: test_one, test_two"),
                ("named under another heading", lambda: (self.put("stub.json", gone), report(
                    REPORT + "## More\n- test_one -> none: x\n- test_two -> none: x\n")), "not named: test_one, test_two"),
                ("a level of another commit", lambda: self.put("stub.json", {"head": "0" * 40}), f"no review level for {good[:12]}"),
                ("the project says no", lambda: hook("return [batch['id'] + ' has no row']"), "the project says: a has no row"),
                ("a kit file changed by hand", lambda: self.commit("k", {
                    "tools/kit/kit.py": "mine\n", "tools/kit/manifest.json": json.dumps(
                        {"files": {"kit.py": hashlib.sha256(b"kit\n").hexdigest()}})}, cwd=lane), "changed here: kit.py"),
                ("a kit file of no deploy", lambda: self.commit("k", {
                    "tools/kit/new.py": "x\n", "tools/kit/manifest.json": '{"files": {}}'}, cwd=lane), "changed here: new.py"),
                ("an old git", lambda: None, "cannot compose a merge; fix: install git 2.38")]:
            with self.subTest(name):
                change()
                old = mock.patch.object(shared, "GIT", (99, 0)) if name == "an old git" else mock.patch.object(shared, "SHOWN", 5)
                with old:
                    code, said = self.kit("ready", "a")
                self.assertEqual(code, 1, said)
                self.assertIn(word, said)
                self.assertFalse((self.work / "a/ready.json").exists() or (self.main / ".kit/__pycache__").exists())
            common.git("switch", "-q", "-f", "a", cwd=lane)
            common.git("reset", "-q", "--hard", good, cwd=lane)
            common.git("clean", "-q", "-fd", cwd=lane)
            report(REPORT)
            self.put("stub.json", None)
            (self.main / ".kit/profile.py").unlink(missing_ok=True)
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_the_head_that_was_checked_is_the_one_marked(self):
        """A commit made while the project's own check runs is not ready; the base is where the lane left `main`."""
        base, head = common.git("rev-parse", "main"), self.built()
        self.commit("neighbour", {"b.txt": "x"}, cwd=self.main)
        common.write(self.main / ".kit/profile.py", "import subprocess\n\ndef before_ready(batch):\n    subprocess.run("
                     "['git', 'commit', '-q', '--allow-empty', '-m', 'late'], cwd=batch['tree'], check=True)\n")
        self.assertIn(f"base={base[:12]} head={head[:12]}", self.kit("ready", "a")[1])
        rec = self.record("a/ready.json")
        self.assertEqual((rec["base"], rec["head"], self.state()), (base, head, "building"))
        self.assertNotEqual(shared.sha("refs/heads/a"), head)

    def test_a_corrected_report_at_the_same_head(self):
        head = self.built()
        self.put("stub.json", {"level": "quick", "gone": ["test_one"]})
        at = None
        for line, needs, state in (("other", [], "mergeable"), ("none: really gone", ["test_one"], "asking"),
                                   ("other", [], "mergeable")):
            self.put("a/report.md", f"{REPORT}- test_one -> {line}\n")
            self.assertEqual(self.kit("ready", "a")[0], 0)
            rec = self.record("a/ready.json")
            if not at:
                at = f"{DAY}20:00:00"
                self.put("a/ready.json", {**rec, "at": at})
                self.until(lambda: self.record("a/gate.json")["exit"] == 0 and not common.locked(f"check-a-{head[:8]}"))
                rec = self.record("a/ready.json")
            self.assertEqual((rec["needs_yes"], rec["round"], rec["at"], self.state()), (needs, 1, at, state))
        self.assertEqual(len(self.calls("gate run")), 1)

    def test_from_when_a_yes_counts(self):
        """`asked_at` moves when a name comes that the last record did not ask for, and only then."""
        self.built()
        old, new = f"{DAY}20:00:00", object()
        for name, gone, commit, want in [
                ("nothing to ask", [], False, None),
                ("the first name", ["one"], False, new),
                ("the same name", ["one"], False, old),
                ("the same name at another commit", ["one"], True, old),
                ("a name more at the same commit", ["one", "two"], False, new),
                ("a name more at another commit", ["one", "two", "three"], True, new),
                ("a name less", ["three"], False, old),
                ("one goes, another comes", ["two"], False, new),
                ("none is left", [], True, None),
                ("a name that was asked for once", ["two"], True, new),
                ("a record from before the key", ["two"], False, new)]:
            with self.subTest(name):
                if rec := self.record("a/ready.json"):
                    rec = {**rec, "at": old, "asked_at": rec["asked_at"] and old}
                    if name == "a record from before the key":
                        del rec["asked_at"]
                    self.put("a/ready.json", rec)
                if commit:
                    self.commit(name, cwd=self.wt / "a")
                self.put("stub.json", {"gone": gone})
                self.put("a/report.md", REPORT + "".join(f"- {x} -> none: gone\n" for x in gone))
                before = shared.now()
                self.assertEqual(self.kit("ready", "a")[0], 0)
                now = self.record("a/ready.json")
                self.assertEqual(now["needs_yes"], gone)
                if want is new:
                    self.assertGreaterEqual(now["asked_at"], before)
                else:
                    self.assertEqual(now["asked_at"], want)
                if rec and not commit:
                    self.assertEqual(now["at"], old)

    def test_a_deploy_may_change_the_kits_files(self):
        self.built(files={"tools/kit/kit.py": "kit\r\n", "tools/kit/manifest.json": json.dumps(
            {"files": {"kit.py": hashlib.sha256(b"kit\n").hexdigest()}})})
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_the_next_round_and_a_main_taken_in(self):
        """The base is worked out anew, so what `main` changed meanwhile is not the lane's; a merge of it is no round."""
        first = self.built()
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.put("a/x.md", "fix it")
        self.kit("review", "a", "--head", first, "--verdict", "changes", "--file", str(self.work / "a/x.md"))
        self.assertEqual(self.state(), "changes")
        old = self.record("a/ready.json")
        self.assertEqual(self.kit("ready", "a")[0], 0)  # the same commit: no new round
        self.assertEqual((self.record("a/ready.json"), self.state()), (old, "changes"))
        theirs = self.commit("theirs", {"tests/old.txt": None}, cwd=self.main)
        common.git("merge", "-q", "--no-edit", "main", cwd=self.wt / "a")
        self.put("stub.json", {"gone": ["test_one"]})
        self.put("a/report.md", REPORT + "- `test_one` -> none: its code went\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)
        rec = self.record("a/ready.json")
        self.assertEqual((rec["base"], rec["round"], rec["needs_yes"]), (theirs, 2, ["test_one"]))

    def test_the_lines_of_removed_tests(self):
        text = REPORT + "none\n- a::b c -> d\n* `e` -> `f`\n- g -> none: x -> y\n- h -> none\n- i -> none:\n- j -> nonexistent\n"
        self.assertEqual(ready.removed(text), {"a::b c": "d", "e": "f", "g": "none", "j": "nonexistent"})


class Review(Working):
    def test_each_verdict_is_a_record(self):
        head = self.built()
        file = self.work / "a" / "review-1.md"

        def say(verdict="ready", at=None, path=None):
            return self.kit("review", "a", "--head", at or head, "--verdict", verdict, "--file", str(path or file))
        self.assertIn("no text", say()[1])
        common.write(file, " \n")
        self.assertIn("no text", say()[1])
        common.write(file, "one")
        self.assertIn("not at 000000000000", say(at="0" * 40)[1])
        self.assertEqual(say(at=head[:6])[0], 1)  # too short to mean one commit
        for _ in range(2):  # run twice, one review
            self.assertEqual(say("changes")[1], f"REVIEWED a 1 changes head={head[:12]}")
        self.assertEqual(say()[1], f"REVIEWED a 2 ready head={head[:12]}")
        common.write(self.work / "a" / "review-3.md", "someone's draft")
        other = self.work / "out.md"
        common.write(other, "three")
        self.assertIn("REVIEWED a 4", say(path=other)[1])
        self.assertEqual([common.read(self.work / f"a/review-{n}.md") for n in (1, 3, 4)], ["one", "someone's draft", "three"])
        self.commit("more", cwd=self.wt / "a")
        self.assertIn("review the new head and carry the open findings over", say()[1])
        self.assertEqual(self.kit("review", "a", "--head", head, "--verdict", "fine", "--file", "x")[0], 2)


if __name__ == "__main__":
    unittest.main()
