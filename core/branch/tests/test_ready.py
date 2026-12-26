"""`kit ready`, `kit review`: what stands in the way of a commit, and the records when nothing does."""
import hashlib
import json
import os
import re
import time
import unittest
from datetime import datetime, timedelta
from unittest import mock

import common
from engine import fake
from branch import ready, records, review, shared, state, to_try
from scratch import DAY, REPORT, Working

SEEN = "\nLooked at: all\nNot looked at: nothing"
ASKED = "# x\n\n## 1. 2026-01-02 10:00, replaced by 2\n\n> Red.\n\n## 2. 2026-01-02 11:00, replaces 1\n\n> Blue.\n\n## 3. 2026-01-02 12:00\n\n> And round.\n"


class Ready(Working):
    @unittest.skipUnless(hasattr(time, "tzset"), "Windows keeps one zone for each process")
    def test_the_computer_moves_to_another_zone(self):
        """An owner's wish of 10:30 in New York was "before" the job, which had begun at 14:00 in London: it was dropped, and nobody heard of it."""
        def zone(name):
            os.environ["TZ"] = name
            time.tzset()
        self.addCleanup(time.tzset)
        with mock.patch.dict(os.environ):
            zone("Europe/London")
            self.built()
            zone("America/New_York")
            self.typed("Paint it green")
            code, said = self.kit("ready", "a")
            self.assertEqual((code, "Paint it green" in said), (1, True), said)
            old = self.record("a/batch.json")
            self.assertLess(records.here(old), old["at"])
            self.assertEqual(records.here({"at": old["at"]}), old["at"], "a record of an older version is read as before")
            zone("Asia/Tokyo")  # and what they wrote before it does not count as later
            self.assertGreater(records.here(old), old["at"])

    def test_a_folder_that_is_no_lane_any_more(self):
        """As a drop leaves it that was stopped half way. git in it speaks for the project around it, whose branch is `main`."""
        head, lane = self.built(), self.wt / "a"
        self.put("a/ready.json", {"id": "a", "base": self.shas[4], "head": head, "round": 1, "at": f"{DAY}20:30:00"})
        os.rename(lane, self.wt / "aside")
        lane.mkdir()
        for command in "ready", "check":
            with self.subTest(command), mock.patch.object(common, "detach") as begun:
                code, said = self.kit(command, "a")
                self.assertEqual((code, begun.called), (1, False), said)
                self.assertIn('is no lane any more, git\'s own file is not in it; fix: kit drop a --keep-branch "<why>"', said)
                self.assertNotIn("branch -D", said)
        self.assertEqual(self.kit("drop", "a", "--keep-branch", "x"), (0, "DROPPED a"))

    def test_two_bases(self):
        """Cut from `z`, it took `main` in, and a server merged `z` with its history: git names two bases, and a look from one is blind to the other."""
        self.built("z"), self.built()
        lane = self.wt / "a"
        common.git("merge", "-q", "--no-edit", self.at("z"), cwd=lane)
        self.commit("meanwhile", {"m.txt": "m\n"}, cwd=self.main)
        common.git("merge", "-q", "--no-edit", "main", cwd=lane)
        common.git("merge", "-q", "--no-ff", "-m", "z", self.at("z"), cwd=self.main)
        code, said = self.kit("ready", "a")
        self.assertEqual((code, self.record("a/ready.json")), (1, None), said)
        self.assertRegex(said, "its base moved.*git merge main, then kit ready a")
        common.git("merge", "-q", "--no-edit", "main", cwd=lane)
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_ready_once(self):
        head = self.built()
        base = common.git("rev-parse", "main")
        line = f"READY FOR REVIEW a base={base[:12]} head={head[:12]}"
        for _ in range(2):  # the second time it starts nothing
            self.assertEqual(self.kit("ready", "a"), (0, line))
        self.until(lambda: (self.record("a/gate.json") or {}).get("exit") == 0)
        self.assertEqual(len(self.calls("gate run")), 1)
        rec = self.record("a/ready.json")
        self.assertEqual((rec["base"], rec["head"], rec["round"]), (base, head, 1))
        self.assertEqual(self.state(), "checking")
        self.put("a/x.md", "good" + SEEN)
        self.assertEqual(self.kit("review", "a", "--head", head[:12], "--verdict", "ready", "--file",
                                  str(self.work / "a/x.md")), (0, f"REVIEWED a 1 ready head={head[:12]}"))
        self.assertEqual(self.record("a/review-1.json")["base"], base)
        self.assertEqual(self.state(), "mergeable")
        lines = [json.loads(x) for x in common.read(self.work / "kit/events.jsonl").splitlines()]
        self.assertEqual([[x[k] for k in ("from", "to")] for x in lines if x["kind"] == "state"],  # each by the command itself, no page was made
                         [[None, "building"], ["building", "checking"], ["checking", "mergeable"]])
        self.put("a/asks.md", ASKED)  # the owner wants one thing more
        self.assertEqual(self.state(), "building")
        code, why = self.kit("merge", "a", "--head", head)
        self.assertEqual((code != 0, common.git("rev-parse", "main")), (True, base), why)
        self.assertIn("2, 2026-01-02 11:00: Blue.", why)
        self.put("a/asks.md", ASKED.replace("12:00\n", "12:00, replaced by 2\n").replace("11:00, replaces 1", "11:00, replaced by 1"))
        self.assertEqual(self.state(), "mergeable", "none of them holds")

    def typed(self, text):
        """The owner types it into the builder's own chat."""
        world, sid, now = fake._load(), fake.session_id("builder", "a"), shared.now()
        if not fake._find(world, sid):
            world["sessions"].append({"id": sid, "role": "builder", "agent": "builder", "batch": "a", "title": "a", "parent": None, "ours": True,
                                      "busy": False, "closed": False, "idle_since": now, "last": now, "updated": now})
        world["messages"].setdefault(sid, []).append(
            {"id": "m", "at": now, "who": "owner", "text": text, "tools": [], "aborted": False, "failed": None})
        self.put("kit/fake.json", world)

    def passed(self):
        """A batch that may be merged: its head."""
        head = self.built()
        self.kit("ready", "a")
        self.until(lambda: (self.record("a/gate.json") or {}).get("exit") == 0)
        self.put("a/x.md", "good" + SEEN)
        self.kit("review", "a", "--head", head, "--verdict", "ready", "--file", str(self.work / "a/x.md"))
        self.assertEqual(self.state(), "mergeable")
        return head

    def test_what_is_typed_into_the_builders_chat_wants_a_line_and_one_line_may_close_several(self):
        self.built()
        for text in ("Please give it a second handle", "go on", "yes, go on"):
            self.typed(text)
        code, said = self.kit("ready", "a")
        self.assertEqual(code, 1, said)
        for some in ("1, 2", "Please give it a second handle", 'exactly "- 1, 2, 3: went on"'):
            self.assertIn(some, said)
        for typed in (None, "Paint the whole thing green"):  # nobody has 4 yet, and then it is born in the very look that would close it
            if typed:
                self.typed(typed)
            self.put("a/report.md", REPORT + "\n## Asked\n- 1, 4: done, a/x.txt\n- 2, 3: went on\n")
            with self.subTest(typed=typed):
                self.assertIn("a line for 4, and no wish had that number yet", self.kit("ready", "a")[1])
        self.put("a/report.md", REPORT + "\n## Asked\n- 1: done, a/x.txt\n- 2, 3: went on\n")
        self.assertIn("Paint the whole thing green", self.kit("ready", "a")[1])
        self.put("a/report.md", REPORT + "\n## Asked\n- 1, 4: done, a/x.txt\n- 2, 3: went on\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_what_is_typed_after_ready_is_not_merged_away(self):
        head = self.passed()
        self.typed("go on")
        self.assertEqual(self.state(), "building")
        code, said = self.kit("merge", "a", "--head", head)
        self.assertEqual(code, 1, said)
        self.assertIn('exactly "- 1: went on"', said)
        for report, state_ in ((REPORT + "\n## Asked\n- 1: done, a/x.txt\n", "building"),  # a new word: it is handed in and reviewed
                               (REPORT + "\n## Asked\n- 1: went on\n", "mergeable")):  # none: the review holds
            with self.subTest(state_):
                self.put("a/report.md", report)
                self.assertEqual(self.state(), state_)
        self.put("a/unread.json", {"id": "a", "head": head, "at": shared.now(), "error": "x", "words": "from a try before"})
        self.assertEqual(self.kit("merge", "a", "--head", head)[0], 0)
        self.assertIsNone(self.record("a/unread.json"))

    def test_a_chat_that_cannot_be_read_stops_the_merge_until_somebody_answers_for_it(self):
        head = self.passed()
        at = self.record("a/ready.json")["at"]

        def moved(*_, live=None, **__):
            raise OSError("the data moved" if live == at else f"no time to hold it against: {live}")
        with mock.patch.object(fake, "owner_texts", side_effect=moved):
            code, said = self.kit("ready", "a")
            self.assertEqual((code, "cannot be read (the data moved)" in said), (0, True), said)
            self.put("a/asks.md", ASKED)
            for name, more, says in (("nobody answers for it", [], "cannot be read: the data moved"), ("with no word", ["--unread", " "], "--unread \"<who"),
                                     ("what is known holds all the same", ["--unread", "x"], "was asked for more"),
                                     ("somebody does", ["--unread", "the owner: nothing more"], "MERGED a")):
                with self.subTest(name):
                    if says == "MERGED a":
                        self.put("a/asks.md", None)
                    code, said = self.kit("merge", "a", "--head", head, *more)
                    self.assertEqual(code, int(says != "MERGED a"), said)
                    self.assertIn(says, said)
        kept = self.record("a/unread.json")
        self.assertEqual((kept["head"], kept["error"], kept["words"]), (head, "the data moved", "the owner: nothing more"))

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
            common.write(self.top / ".kit/profile.py", f"def before_ready(batch):\n    {body}\n")
        gone = {"gone": ["test_one", "test_two"]}
        for name, change, word in [
                ("a changed file", lambda: text("a/x.txt", "more"), "not committed: a/x.txt"),
                ("an untracked file with a space and a dash", lambda: text("a/new — one.txt", "x"),
                 "not committed: a/new — one.txt;"),
                ("a staged rename is one file", lambda: common.git("mv", "a/x.txt", "a/y.txt", cwd=lane),
                 "not committed: a/y.txt;"),
                ("another branch", lambda: common.git("switch", "-q", "-c", "side", cwd=lane), "the lane is on the branch side, and a job has none"),
                ("no commit", lambda: common.git("reset", "-q", "--hard", "main~1", cwd=lane), "no commit of its own"),
                ("a conflict with main", lambda: self.commit("c", {"web/page.txt": "mine\n"}, cwd=lane),
                 "a conflicts with main in web/page.txt; fix: in its lane, git merge main, then kit ready a"),
                ("no report", lambda: self.put("a/report.md", None), "lacks ## What changed, ## Try, ## Removed tests, ## Left out"),
                ("a report in the lane", lambda: (self.put("a/report.md", None), common.write(lane / ".work/a/report.md", REPORT)),
                 f"not committed: .work/; fix: only {self.work / 'a' / 'report.md'} is read: move {lane / '.work/a/report.md'} there"),
                ("half a report", lambda: report("## What changed\n## Trying\n## Left out\n## Removed tests\n"), "lacks ## Try;"),
                ("a try in the lane", lambda: report(REPORT.replace("## Try\nit", f"## Try\n1. `cd {lane}`")),
                 f'names the lane, "{lane.parent.name}{os.sep}a", which is gone after the merge; fix: '),
                ("a test gone, not named", lambda: (self.put("stub.json", gone), report(
                    REPORT + "- test_one -> test_other\n")), "not named: test_two"),
                ("gone without a why", lambda: (self.put("stub.json", gone), report(
                    REPORT + "- test_one -> none\n- test_two -> none:\n")), "not named: test_one, test_two"),
                ("the same in capital letters", lambda: (self.put("stub.json", gone), report(
                    REPORT + "- test_one -> None\n- test_two -> NONE:\n")), "not named: test_one, test_two"),
                ("named under another heading", lambda: (self.put("stub.json", gone), report(
                    REPORT + "## More\n- test_one -> none: x\n- test_two -> none: x\n")), "not named: test_one, test_two"),
                ("a level of another commit", lambda: self.put("stub.json", {"head": "0" * 40}), f"no review level for {good[:12]}"),
                ("the project says no", lambda: hook("return [batch['id'] + ' has no row']"), "the project says: a has no row"),
                ("a later wish with no word on it", lambda: (self.put("a/asks.md", ASKED), report(REPORT + "## Asked\n- 2: done, a/x.txt\n")),
                 "the report says nothing of it: 3, 2026-01-02 12:00: And round. (the coordinator's words); fix: under \"## Asked\""),
                ("no reason, and under another heading", lambda: (self.put("a/asks.md", ASKED), report(REPORT + "- 2: done, x\n## Asked\n- 3: not done\n")),
                 "2, 2026-01-02 11:00: Blue. (the coordinator's words); 3, "),
                ("done, and no word on what", lambda: (self.put("a/asks.md", ASKED), report(REPORT + "## Asked\n- 2: done\n- 3: done? no\n")),
                 "Blue. (the coordinator's words); 3, "),
                ("an old git", lambda: None, "cannot compose a merge; fix: install git 2.38")]:
            with self.subTest(name):
                change()
                old = mock.patch.object(shared, "GIT", (99, 0)) if name == "an old git" else mock.patch.object(shared, "SHOWN", 5)
                with old:
                    code, said = self.kit("ready", "a")
                self.assertEqual(code, 1, said)
                self.assertIn(word, said)
                self.assertFalse((self.work / "a/ready.json").exists() or (self.top / ".kit/__pycache__").exists())
            common.git("switch", "-q", "-f", "--detach", good, cwd=lane)
            common.git("reset", "-q", "--hard", good, cwd=lane)
            common.git("clean", "-q", "-fd", cwd=lane)
            report(REPORT)
            self.put("stub.json", None)
            (self.top / ".kit/profile.py").unlink(missing_ok=True)
            self.put("a/asks.md", None)
        self.put("a/asks.md", ASKED)
        report(REPORT + "## Asked\n- **2:** done, a/x.txt\n* 3. not done because it stays square\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_a_command_to_try_says_in_which_folder_it_runs(self):
        """The owner pasted one with a relative path into a terminal that stood in their home folder: "can't open file"."""
        told = "names no folder in full"
        for text, wrong in (("Run `python tools/agent/server.py`", True), ("Run `python tools\\agent\\server.py --port 8000`, then open http://localhost:8000/", True), ("```sh\nnode scripts/show.mjs\n```\nIt prints a table", True),
                            ("Run `python3 ./a.py`. It stands in C:/work/shop", True), ("Run `pwsh -File scripts/a.ps1`", True), ("In the project's folder: `python tools/a.py`", True), ("`docker compose -f deploy/dev.yml up`", True),
                            ("Run `cd C:/work/shop; python tools/a.py`", False), ("```sh\ncd /Users/ann/shop\npython3 tools/a.py\n```", False), ('Run `cd "C:\\my work\\shop"`, then `python tools\\a.py`', False), ("1. Open a terminal in `C:/work/shop`\n2. Run `python tools/a.py`", False),
                            ("Run `python tools/a.py` from ~/shop: a table", False), ("Run `python C:/work/shop/tools/a.py`", False), ("Run `python3 /srv/shop/tools/a.py`", False), ("Run `python $HOME/shop/a.py`", False), ('`cd "/private/tmp/shop"`, then `python3 tools/a.py`', False), ("In /shop/cart run `python tools/a.py`", True), ("Run `npm run dev` and open http://localhost:5173/a/b", False),
                            ("Run `npx --no @scope/pkg show`", False), ("Run `docker run --rm org/image`", False), ("Run `node -e 1 https://example.com/a/b`", False), ("Open `docs/look.html`", False), ("Open [the page](docs/look.html): it is green", False), ("Open the page Settings/Members", False)):
            with self.subTest(text):
                why = to_try.fault(f"## Try\n{text}\n", self.wt / "a")
                self.assertEqual(bool(why) and told in why[0], wrong, why)
        self.assertRegex(to_try.fault("## Try\nRun `python tools/a.py`\n", self.wt / "a")[1], "`cd <the project's own folder, written out in full>`")

    def test_a_test_that_checks_less_is_named_like_one_that_is_gone(self):
        rows = 'import unittest\n\nCASES = [\n    ("one", 1),\n    ("two", 2),\n    ("three", 3),\n]\n\n\nclass T(unittest.TestCase):\n    def test_rows(self):\n' \
               '        for name, want in CASES:\n            with self.subTest(name):\n                self.assertEqual(len(name), want)\n'
        line = "import pytest\n\n\n@pytest.mark.parametrize('a', [1, 2, 3])\ndef test_line(a):\n    assert a\n"
        script = 'it.each([[1, 2], [3, 4], [5, 6]])("adds %i", (a, b) => { expect(a).toBe(b) })\n'
        two = "def test_two():\n    assert 1 + 1 == 2\n    assert 2 + 2 == 4\n\n\ndef test_old():\n    assert str(1) == '1'\n"
        self.commit("tests", {"tests/test_rows.py": rows, "tests/test_line.py": line, "web/sum.test.js": script, "tests/test_two.py": two}, cwd=self.main)
        self.built()
        lane, good = self.wt / "a", self.at()
        third = '    ("three", 3),\n'
        for name, files, wants, says in (
                ("a case out of a table on several lines", {"tests/test_rows.py": rows.replace(third, "")}, "tests/test_rows.py (3 cases before, 2 now)", "tests/test_rows.py"),
                ("on one line", {"tests/test_line.py": line.replace("2, 3]", "2]")}, "tests/test_line.py (3 cases before, 2 now)", "test_line.py"),
                ("in JavaScript", {"web/sum.test.js": script.replace(", [5, 6]", "")}, "web/sum.test.js (3 cases before, 2 now)", "`web/sum.test.js`"),
                ("an assert out of a test that keeps its name", {"tests/test_two.py": two.replace("    assert 2 + 2 == 4\n", "")}, "tests/test_two.py::test_two", "test_two"),
                ("a file renamed, and a case out", {"tests/test_rows.py": None, "tests/test_names.py": rows.replace(third, "")}, "tests/test_rows.py (3 cases before, none now)", "test_rows.py"),
                ("a file renamed", {"tests/test_rows.py": None, "tests/test_names.py": rows}, None, None),
                ("a case that moved to another file", {"tests/test_rows.py": rows.replace(third, ""), "tests/test_more.py": rows.replace('    ("one", 1),\n    ("two", 2),\n', "").replace("test_rows", "test_more")}, None, None),
                ("a table that grew", {"tests/test_rows.py": rows.replace(third, third + '    ("fours", 5),\n')}, None, None),
                ("a test renamed", {"tests/test_two.py": two.replace("test_old", "test_new")}, None, None)):
            with self.subTest(name):
                self.put("a/report.md", REPORT + "none\n")
                self.commit(name, files, cwd=lane)
                code, said = self.kit("ready", "a")
                self.assertEqual(code, 1 if wants else 0, said)
                if wants:
                    self.assertIn(f"checks less than before and not named: {wants}; fix: ", said)
                    self.assertIn("- <that test or file> -> less: <why>", said)
                    for bare in (f"- {says} -> less\n", f"- {says} -> less:\n", f"## More\n- {says} -> less: it is twice there\n"):
                        self.put("a/report.md", REPORT + bare)
                        self.assertEqual(self.kit("ready", "a")[0], 1, bare)
                    self.put("a/report.md", REPORT + f"- {says} -> less: it is twice there\n")
                    self.assertEqual(self.kit("ready", "a")[0], 0)
                    self.assertEqual(ready.allowed({"head": self.at()}, common.read(self.work / "a/report.md"))["skipped"], [f"{says.strip('`')} checks less: it is twice there"])
            common.git("reset", "-q", "--hard", good, cwd=lane)

    def test_the_lane_in_what_to_try(self):
        up, far = self.wt.name, self.wt.parent / "far-wt/a"
        for text, tree, found in [
                *[(f"1. see it\n2. `cd {x}`", self.wt / "a", x.removeprefix(".vibecode/")) for x in (f"{up}/a", f"{up}\\a", f"{up.upper()}/A", f".vibecode/{up}/a")],
                (f"`cd ~/{up}/a/web`", self.wt / "a", f"{up}/a"), ("`cd ../far-wt/a`", far, "far-wt/a"),
                *[(x, self.wt / "a", None) for x in (f"../{up}/a-2", f"{up}/a.b", f"{up}/main/a.html", "../a-2", "`python a.py`",
                                                     f"it\n\n## What a reviewer must know\n`{up}/a`")],
                ("`cd ../a`", self.wt / "a", None)]:
            with self.subTest(text):
                self.assertEqual(to_try.lane_in(f"## What changed\n`{tree.as_posix()}`\n\n## Try\n{text}\n", tree), found)

    def test_what_shows_the_owner_nothing(self):
        for text, word in [
                ("", "is empty"), ("1. `python app.py`: two lines.\n2. `python -m unittest -v` for the tests.", 'holds "unittest"'),
                ("```\nnpm run test:unit\n```", 'holds "npm run test"'), ("Open it. `python tests/test_a.py` too", 'holds "test_a.py"'),
                ("See `.work/a/report.md`", 'holds ".work/"'), ("Nothing to see in the strip. To see the card:\n1. `npm run dev`", "goes on"),
                ("nothing to see: " + "x" * 125, "has 141 characters, at most 100"), ("1. a\n2. b\n3. c\n4. d\n5. e", "5 steps and 14 characters"),
                ("a" * 321, "1 step and 322 characters"), ("Paste\n```js\nlet a;\nshow(a)\n```", "no shell command"),
                *[(x, None) for x in ("nothing to see: the commands act as before", "Open the Tests page: the test you ran last is on top",
                                      "Run\n```sh\n# first\npython app.py add 1\npython app.py list\n```\nThe list has one line.")]]:
            with self.subTest(text):
                why = to_try.fault(f"## What changed\n`pytest` is green\n\n## Try\n{text}\n\n## Removed tests\nnone\n", self.wt / "a")
                self.assertTrue(word in why[0] if word else why is None, why)

    def test_every_fault_is_named_at_once(self):
        tries = f"Nothing new.\n\nSee {self.wt.name}/a, then `pytest` and `npm test`, in `report.md`. {'a' * 300}\n\nc\n\nd\n\ne"
        why = to_try.fault(f"## Try\n{tries}\n", self.wt / "a")[0]
        for says in (f'"{self.wt.name}/a"', "goes on", '"pytest", "npm test", "report.md"', "5 steps and"):
            self.assertIn(says, why)

    def test_the_builder_reads_the_limits_before_it_writes(self):
        brief = (common.HERE / "roles/briefs/builder.md").read_text(encoding="utf-8")
        for limit in (f"{to_try.STEPS} steps", f"{to_try.LONG} characters", f"{to_try.SHORT} characters"):
            self.assertIn(limit, " ".join(brief.split()))

    def test_the_reviewer_asks_for_no_line_that_the_builder_does_not_know_of(self):
        builder, reviewer = (" ".join((common.HERE / f"roles/briefs/{x}.md").read_text(encoding="utf-8").split()) for x in ("builder", "reviewer"))
        for line in ("`Planted:", "`Looked at:"):
            with self.subTest(line):
                self.assertIn(line, reviewer)
                if line != "`Looked at:":  # its own
                    self.assertIn(line, builder)

    def test_the_builder_hears_which_choice_the_page_shows(self):
        self.built()
        common.write(self.work / "kit/asks.json", [{"n": n, "batch": "a", "by": by, "ask": f"Which {n}?", "pick": "red", "done": done}
                                                   for n, by, done in ((1, "me", False), (2, "me", True), (3, "you", False))])
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "me"}):
            said = self.kit("ready", "a")[1]
        self.assertEqual(re.findall(r"Which \d", said), ["Which 1"])
        self.assertRegex(said, r'kit ask a "<the same question>"( --choice ".+? = .+?"){2} --holds ".+"')  # the old form is refused

    def test_who_hands_in_waits_for_no_answer_any_more(self):
        """Else nobody would see it stand still until the time is up. Its question stays open."""
        late, soon = ((datetime.now() + timedelta(minutes=m)).isoformat(timespec="seconds") for m in (900, -5))
        head = self.built()
        self.put("a/x.md", "good" + SEEN)

        def ask():
            common.write(self.work / "kit/asks.json", [{"n": n, "batch": "a", "by": by, "ask": f"Which {n}?", "pick": "red", "done": done, "until": until}
                                                       for n, by, done, until in ((1, "me", False, late), (2, "you", False, late), (3, "me", True, late), (4, "me", False, soon))])
        for argv in (["ready", "a"], ["ready", "a"], ["review", "a", "--head", head, "--verdict", "changes", "--file", str(self.work / "a/x.md")]):     # the second changes no record
            with self.subTest(argv[0]), mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "me"}):
                ask()
                self.assertEqual(self.kit(*argv)[0], 0)
                self.assertEqual([(a["n"], a["done"]) for a in self.record("kit/asks.json") if "taken_at" in a], [(1, False)])

    def test_the_head_that_was_checked_is_the_one_marked(self):
        """A commit made while the project's own check runs is not ready; the base is where the lane left `main`."""
        base, head = common.git("rev-parse", "main"), self.built()
        self.commit("neighbour", {"b.txt": "x"}, cwd=self.main)
        common.write(self.top / ".kit/profile.py", "import subprocess\n\ndef before_ready(batch):\n    subprocess.run("
                     "['git', 'commit', '-q', '--allow-empty', '-m', 'late'], cwd=batch['tree'], check=True)\n")
        self.assertIn(f"base={base[:12]} head={head[:12]}", self.kit("ready", "a")[1])
        rec = self.record("a/ready.json")
        self.assertEqual((rec["base"], rec["head"], self.state()), (base, head, "building"))
        self.assertNotEqual(self.at(), head)

    def test_a_corrected_report_at_the_same_head(self):
        head = self.built()
        self.put("stub.json", {"level": "quick", "gone": ["test_one"]})
        at = None
        for line, gone in ("other", {}), ("none: really gone", {"test_one": "really gone"}), ("other", {}), \
                ("None: really gone", {"test_one": "really gone"}):
            self.put("a/report.md", f"{REPORT}- test_one -> {line}\n")
            self.assertEqual(self.kit("ready", "a")[0], 0)
            rec = self.record("a/ready.json")
            if not at:
                at = f"{DAY}20:00:00"
                self.put("a/ready.json", {**rec, "at": at, "needs_yes": ["test_one"], "asked_at": at})  # as an older kit had it
                self.until(lambda: self.record("a/gate.json")["exit"] == 0 and not common.locked(f"check-a-{head[:8]}"))
                continue
            self.assertEqual((rec, self.state()), ({**rec, "round": 1, "at": at}, "mergeable"))
            self.assertEqual((set(rec), ready.untested("a", head)), ({"id", "base", "head", "round", "at", "zone", "report"}, gone))
            self.assertEqual(ready.untested("a", "0" * 40), {})
        self.assertEqual(len(self.calls("gate run")), 1)

    def test_a_deploy_may_change_the_kits_files(self):
        self.built(files={"tools/kit/kit.py": "kit\r\n", "tools/kit/manifest.json": json.dumps(
            {"files": {"kit.py": hashlib.sha256(b"kit\n").hexdigest()}})})
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_the_next_round_and_a_main_taken_in(self):
        """The base is worked out anew, so what `main` changed meanwhile is not the lane's; a merge of it is no round."""
        first = self.built()
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.put("a/x.md", "fix it" + SEEN)
        self.kit("review", "a", "--head", first, "--verdict", "changes", "--file", str(self.work / "a/x.md"))
        self.assertEqual(self.state(), "changes")
        old = self.record("a/ready.json")
        self.assertEqual(self.kit("ready", "a")[0], 1)  # the same commit: no new round
        self.assertEqual((self.record("a/ready.json"), self.state()), (old, "changes"))
        theirs = self.commit("theirs", {"tests/old.txt": None}, cwd=self.main)
        common.git("merge", "-q", "--no-edit", "main", cwd=self.wt / "a")
        self.put("stub.json", {"gone": ["test_one"]})
        self.put("a/report.md", REPORT + "- `test_one` -> none: its code went\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)
        rec = self.record("a/ready.json")
        self.assertEqual((rec["base"], rec["round"]), (theirs, 2))
        self.assertEqual(ready.untested("a", rec["head"]), {"test_one": "its code went"})

    def test_the_same_commit_again(self):
        """Never READY while nobody will look at it. A report that answers the review is a round of its own, with no gate."""
        head = self.built()
        self.put("stub.json", {"gate": [{"kind": "red"}]})
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.until(lambda: self.state() == "red" and not common.locked(f"check-a-{head[:8]}"))
        code, said = self.kit("ready", "a")
        self.assertEqual((code, self.state()), (1, "red"))
        self.assertIn("its gate is red at this very commit; fix: commit what makes it green, then kit ready a", said)
        self.put("stub.json", None)
        self.assertEqual(self.kit("check", "a")[0], 0)
        self.until(lambda: self.state() == "checking" and not common.locked(f"check-a-{head[:8]}"))
        gates = len(self.calls("gate run"))
        self.put("a/x.md", "a finding" + SEEN)
        for n in (1, 2):
            self.kit("review", "a", "--head", head, "--verdict", "changes", "--file", str(self.work / "a/x.md"))
            code, said = self.kit("ready", "a")
            self.assertEqual((code, self.state()), (1, "changes"))
            self.assertIn(f"review {n} asks for changes, and neither the commit nor the report is new", said)
            self.put("a/report.md", f"{REPORT}finding {n} is the owner's choice, my pick: red\n")
            self.put("a/x.md", f"still, {n}" + SEEN)
            for _ in range(2):  # the second time it starts nothing
                self.assertIn("READY FOR REVIEW a", self.kit("ready", "a")[1])
                rec = self.record("a/ready.json")
                self.assertEqual((rec["answers"], rec["round"], self.state()), (n, n + 1, "checking"))
        # A line changed after the reviewer said yes, as a removed test that has no new one after all: it sees that too.
        self.kit("review", "a", "--head", head, "--verdict", "ready", "--file", str(self.work / "a/x.md"))
        self.assertEqual((self.kit("ready", "a")[0], self.state()), (0, "mergeable"))
        self.put("a/report.md", f"{REPORT}- old -> none: it held nothing\n")
        self.assertEqual((self.state(), state.of("a")["owes"]), ("building", ("builder", "kit ready a")))
        self.assertIn("nobody judged it since; fix: kit ready a", self.kit("merge", "a")[1])
        self.assertEqual((self.kit("ready", "a")[0], self.state(), self.record("a/ready.json")["answers"]), (0, "checking", 3))
        for _ in range(2):  # the same words as before: a new verdict, and once
            self.kit("review", "a", "--head", head, "--verdict", "ready", "--file", str(self.work / "a/x.md"))
            self.assertEqual((self.state(), len(list((self.work / "a").glob("review-*.json")))), ("mergeable", 4))
        self.assertEqual(len(self.calls("gate run")), gates)

    def test_a_conflict_that_is_gone(self):
        """`main` took back what clashed: the same commit goes on."""
        head = self.built()
        self.assertEqual(self.kit("ready", "a")[0], 0)
        self.put("a/conflict.json", {"id": "a", "head": head, "main": "x", "files": ["a/x.txt"], "at": shared.now()})
        self.assertEqual(self.state(), "conflict")
        self.assertEqual((self.kit("ready", "a")[0], self.state()), (0, "checking"))

    def test_the_lines_of_removed_tests(self):
        text = REPORT + "none\n- a::b c -> d\n* `e` -> `f`\n- g -> none: x -> y\n- h -> none\n- i -> none:\n- j -> nonexistent\n"
        text += "- k -> none: a why\n  of three\nlines\n\nAnd a word.\n### More\n- l -> none: b\n- m -> None\n- n -> None: c\n"
        self.assertEqual(ready.removed(text), {"a::b c": "d", "e": "f", "g": "none: x -> y", "j": "nonexistent",
                                               "k": "none: a why of three lines", "l": "none: b", "n": "None: c"})


class Review(Working):
    def test_each_verdict_is_a_record(self):
        head = self.built()
        file = self.work / "a" / "review-1.md"

        def say(verdict="ready", at=None, path=None):
            return self.kit("review", "a", "--head", at or head, "--verdict", verdict, "--file", str(path or file))
        self.assertIn("no text", say()[1])
        common.write(file, " \n")
        self.assertIn("no text", say()[1])
        common.write(file, "one\nLooked at: all of it")
        self.assertIn('no line "Not looked at:"', say()[1])
        brief = (common.HERE / "roles/briefs/reviewer.md").read_text(encoding="utf-8")
        self.assertTrue("`Looked at:" in brief and "`Not looked at:" in brief)
        self.assertRegex(" ".join(brief.split()), r"`core/guard/`, or `wall\(\)` in the engine:\*\* [^|]*start `security` first [^|]*"
                                                  r"Its `stop`, or no report [^|.]*, is a must fix of yours\.")  # nothing else holds a hole that was found
        self.assertEqual(self.record("a/review-1.json"), None)
        one = "one\n- **Looked at:** `a/x.txt`; its\n  test\n- **Not looked at:** the page: no browser here; password: hunter2x9;gnu77\n- a finding"
        common.write(file, one)
        self.assertIn("not at 000000000000", say(at="0" * 40)[1])
        self.assertEqual(say(at=head[:6])[0], 1)  # too short to mean one commit
        with mock.patch.dict(os.environ, {"OPENCODE_SESSION_ID": "ses_r"}):
            for _ in range(2):  # run twice, one review
                self.assertEqual(say("changes")[1], f"REVIEWED a 1 changes head={head[:12]}")
        lines = [json.loads(x) for x in common.read(self.work / "kit/events.jsonl").splitlines()]
        looks = [x for x in lines if x["kind"] == "look"]
        self.assertEqual([[x[k] for k in ("about", "by", "to", "commit", "saw")] for x in looks],
                         [[["look:a#1", "job:a"], "chat:ses_r", "changes", head, ["a/x.txt", "its test"]]])
        self.assertEqual((looks[0]["unseen"][0], len(looks[0]["unseen"])), ("the page: no browser here", 2))
        self.assertNotIn("hunter2x9", str(looks))
        self.assertNotIn("gnu77", str(looks))  # the `;` stands in the password
        for said, want in (("a.py;b.md; c", ["a.py", "b.md", "c"]), ("a.py; password: ;gnu77x9; c", ["a.py", "password: ;gnu77x9", "c"])):
            self.assertEqual(review._said(f"Looked at: {said}", "Looked at", "x"), want)
        self.assertEqual(datetime.fromisoformat(looks[0]["time"]), datetime.fromisoformat(self.record("a/review-1.json")["at"]).astimezone())  # with its zone
        self.assertEqual(say()[1], f"REVIEWED a 2 ready head={head[:12]}")
        common.write(self.work / "a" / "review-3.md", "someone's draft")
        other = self.work / "out.md"
        common.write(other, "three" + SEEN)
        self.assertIn("REVIEWED a 4", say(path=other)[1])
        self.assertEqual([common.read(self.work / f"a/review-{n}.md") for n in (1, 3, 4)], [one, "someone's draft", "three" + SEEN])
        self.commit("more", cwd=self.wt / "a")
        self.assertIn("review the new head and carry the open findings over", say()[1])
        self.assertEqual(self.kit("review", "a", "--head", head, "--verdict", "fine", "--file", "x")[0], 2)


if __name__ == "__main__":
    unittest.main()
