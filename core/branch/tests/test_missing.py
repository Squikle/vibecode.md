"""What a job leaves out is said and becomes a row. What it takes away holds what is published next until the owner has said yes or no to it."""
import contextlib
import io
import sys
import unittest
from types import SimpleNamespace
from unittest import mock

import common
from branch import books, merge, missing, shared, state, why
from plan import log, rows
from scratch import REPORT, Working
from test_books import BRIEF, DOCS, HEAD, Books
from test_merge import Killed, Merging
from tick.rules import ship

LEFT = REPORT.replace("nothing", "- takes away the export as a table: it needs\n  a new package\n* undo: nobody asked")
KIT = common.HERE.relative_to(common.root(common.HERE)).as_posix()
SERVER = "refs/remotes/origin/main"


class HandIn(Working):
    def refused(self, want):
        code, said = self.kit("ready", "a")
        self.assertEqual((code, (self.work / "a/ready.json").exists()), (1, False), said)
        for word in want:
            self.assertIn(word, said)

    def test_what_a_report_must_say(self):
        """Each is refused by `kit ready`, with what mends it, and nothing is on record then."""
        self.built()
        point = "- <what they do not get, in the owner's words>: <why>"
        for name, text, stub, want in [
                ("no heading", REPORT.replace("## Left out\nnothing\n\n", ""), {}, ["lacks ## Left out"]),
                ("an empty one", REPORT.replace("nothing", ""), {}, ['"## Left out" is empty', point]),
                ("no why", REPORT.replace("nothing", "- the export"), {}, ["no point with its why: - the export", point]),
                ("prose", REPORT.replace("nothing", "Nearly nothing, but the export."), {}, ["no point with its why"]),
                ("a point, and prose", LEFT.replace("asked", "asked\n\nAnd more."), {}, ["no point with its why: And more."]),
                ("code and no test", REPORT, {"no_test": ["a/x.py"]}, ["code changed and no test did: a/x.py", "No test: <why>"]),
                ("no reason for it", REPORT + "\nNo test: none\nNo test: <why>\n", {"no_test": ["a/x.py"]}, ["no test did"])]:
            with self.subTest(name):
                self.put("a/report.md", text), self.put("stub.json", stub)
                self.refused(want)
        self.put("a/report.md", LEFT + "\nNo test: a name alone\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_the_forms_of_nothing_and_of_a_point(self):
        for text, fault, points in [("nothing", False, []), ("- Nothing.", False, []), ("**None** left out", False, []), ("nothing\nmore", True, []),
                                    ("- a: b", False, [("a", "b")]), ("- a: b: c\n\n- `d`: e", False, [("a", "b: c"), ("`d`", "e")]), ("- a:b", True, []), ("a: b", True, []),
                                    ("- **a:** b, see: c", False, [("a", "b, see: c")]), ("- **a**: b", False, [("**a**", "b")]), ("- nothing: all is there", True, []), ("- <what>: <why>", True, []), ("- `<video>`: b", False, [("`<video>`", "b")]),
                                    ("nothing\n\n# Round 2\n\n## Left out\nnothing", False, []), ("nothing\n\n# Round 2\n\n## Left out\n- a: b", True, [("a", "b")]),
                                    ("- a: b\n\n# Round 2\n\n## Left out\n- c: d", False, [("a", "b"), ("c", "d")])]:
            with self.subTest(text):
                report = f"## Left out\n{text}\n\n## More\n- x: y\n"
                self.assertEqual((bool(missing.fault(report)), missing.points(report)), (fault, points))

    def test_why_it_was_built_and_a_decision_nobody_wrote_down(self):
        self.built(files={"a/x.txt": "by DNEW-a, DNEW-a-2 and DNEW-example\n", "docs/x.md": "as DNEW-b says\n"})
        self.put("a/brief.md", "Do it.")
        self.refused(["nothing says why it was built; no decision has the name DNEW-a (a/x.txt), DNEW-a-2 (a/x.txt), DNEW-b (docs/x.md)",
                      "a line of the report: From: <", 'run kit decide "<what holds from now on>" --why "<why>": it gives a number; write that in place of DNEW-a'])
        table = "# D\n\n| # | Decision |\n|---|---|\n" + "".join(f"| {x} | It holds. |\n" for x in ("DNEW-a", "DNEW-a-2", "DNEW-b"))
        self.commit("rows", {"docs/DECISIONS.md": table}, cwd=self.top)
        self.put("a/report.md", REPORT + "\nFrom: a good idea\n")
        self.refused(['its `From:` names nothing that one can look up: "a good idea"', "in backticks, as `herb-page`"])  # "the job herb-page" lost three tries (smoke 2026-12-24)
        self.put("a/report.md", REPORT + "\nas DNEW-a-3 says\nFrom: `docs/specs/a.md`\n")
        self.refused(["no decision has the name DNEW-a-3 (report.md)"])
        self.put("a/report.md", REPORT + "\nFrom: `docs/specs/a.md`\n")
        self.assertEqual(self.kit("ready", "a")[0], 0)

    def test_where_the_reason_stands(self):
        spec = {"docs/specs/a.md": "# A\n"}
        for name, brief, report, files, want in [
                ("the brief", BRIEF, "From: `x`\n", spec, 'The owner 2026-12-23 00:39: "fix all of it"'), ("the report", "Do it.", "From: `x`\n", spec, "`x`"),
                ("one that says nothing", "From: me\n", "", spec, "`docs/specs/a.md`"), ("it alone", "From: me\n", "", {}, "me"), ("none", "Do it.", "", {}, why.NONE)]:
            with self.subTest(name):
                self.commit(name, {"docs/specs/a.md": None} if not files and (self.top / "docs/specs/a.md").exists() else files, cwd=self.top)
                self.put("a/brief.md", brief), self.put("a/report.md", report)
                self.assertEqual(why.reason("a", self.top), want)

    def test_the_lessons_of_merges_before(self):
        """None is told at the hand-in. It keeps the name it had in v3.0.0: that version's `kit deploy` brings this one in, and stops at a name that is gone."""
        self.built()
        stub = (self.top / KIT / "kit.py").read_text("utf-8") + "if argv[0] == 'lesson':\n    print('L7. keep both sides')\n"
        self.commit("the part", {f"{KIT}/lesson/cli.py": "", f"{KIT}/kit.py": stub}, cwd=self.top)
        code, said = self.kit("ready", "a")
        self.assertEqual((code, "L7" in said), (0, False), said)  # a lesson is no rule: who wants one looks it up
        self.assertEqual(self.calls("lesson"), [])


class Left(Books):
    def says(self, *names, move="status"):
        """The owner's word on these rows, as `kit plan word` keeps it."""
        path, (_, text) = log.entry(names, move, found={"text": "yes", "at": "2026-12-23T10:00:00", "sid": "s"}, top=self.main)
        self.commit("their word", {path.relative_to(self.main).as_posix(): text}, cwd=self.main)

    def held(self):
        return [x["row"] for x in missing.waiting()]

    def test_from_the_report_to_their_yes_or_no(self):
        head = self.job("a")
        with mock.patch.object(common, "OF", "vibecode"):  # as `kit ready a` sets it
            said = why.fault(state.of("a"), self.wt / "a", head, "From: `x`\nas DNEW-a-3 says")  # the job's own commit has the docs, and two of three rows
        self.assertIn("no decision has the name DNEW-a-3 (report.md)", said[0])
        self.assertIn("its row in docs/DECISIONS.md: | DNEW-a-3 |", said[1])
        self.put("a/report.md", LEFT + "\nas DNEW-a says\n```\n# no heading\n```\n")
        old = self.tip()
        rec = self.merged("a")
        self.assertEqual([(x["row"], x["what"], x["gone"]) for x in rec["left_out"]], [("a-missing-1", "the export as a table", True), ("a-missing-2", "undo", False)])
        self.assertIn("| `a-missing-1` missing: the export as a table | the owner says yes or no | nothing | none |\n", self.doc("BACKLOG.md"))
        self.assertEqual(rows.order(self.main), ["b", "a-next", "a-missing-1", "a-missing-2"])
        self.assertIn("its status: the owner says", rows.why_not("a-missing-1", self.main))  # nobody starts it before
        self.assertIn("- **Left out:** takes away the export as a table (`a-missing-1`): it needs a new package; undo (`a-missing-2`): nobody asked\n", self.doc("MERGES.md"))
        self.assertTrue(any(x.startswith("it left out: takes away the export as a table (`a-missing-1`") for x in rec["notes"]), rec["notes"])
        self.assertEqual(common.git("rev-list", "--count", "--first-parent", f"{old}..main"), "1")
        # its report and its row, kept word for word
        self.assertIn(f"## a · {head[:8]} · ", self.doc("reports/built.md"))
        self.assertIn("\n#### What changed\n", self.doc("reports/built.md"))
        self.assertIn("\nas 8 says\n```\n# no heading\n```\n", self.doc("reports/built.md"))
        self.assertIn(HEAD + "| 1 | `a` A | ready | nothing | `docs/specs/a.md` |\n", self.doc("reports/archive/backlog-merged.md"))
        self.merged("a")
        self.assertEqual(rows.order(self.main).count("a-missing-1"), 1)
        # what goes out waits for a word on each
        common.git("update-ref", SERVER, old, cwd=self.main)
        out = io.StringIO()
        from gate import cli
        with contextlib.redirect_stdout(out):
            self.assertEqual([cli.main(["gate", "ship", *more]) for more in ([self.tip()], ["--batch", "a", self.tip()], ["--what", "The tables", self.tip()])], [3, 3, 3])
            self.assertEqual([cli.main(["gate", *own, "ship", self.tip()]) for own in (["--config", "x.json"], ["--config=x.json"])], [3, 3])
        for word in ("NOT-NOW", "neither yes nor no", "takes away the export", "`a-missing-1`", "--status ready", "--drop"):
            self.assertIn(word, out.getvalue())
        self.assertNotIn("a-missing-2", out.getvalue())  # it was never there: a row and a line on the page, and nothing waits
        with self.assertRaisesRegex(common.Refused, "neither yes nor no.*Covers: a-missing-1"):  # not closed past them
            rows.done("a-missing-1", self.main)
        self.says("a-missing-1")
        self.assertEqual(self.held(), ["a-missing-2"])
        missing.hold(self.tip())
        rows.done("a-missing-1", self.main)
        self.says("a-missing-2", move="drop")
        self.assertEqual(self.held(), [])

    def test_what_is_taken_away_holds_however_it_is_written(self):
        for said, what, gone in (("takes away the export", "the export", True), ("**Takes away** the export", "the export", True), ("`takes away` the export", "the export", True),
                                 ("takes away", "takes away", True), ("it takes away the export", "it takes away the export", True), ("undo", "undo", False)):
            with self.subTest(said):
                self.put("a/report.md", REPORT.replace("nothing", f"- {said}: late"))
                self.assertEqual([(x["what"], x["gone"]) for x in missing.left("a")], [(what, gone)])

    def test_what_no_longer_waits(self):
        """Published already, not in what goes out, or built since: by a job of its own name, or by one whose report covers it."""
        self.judged("a", files={"a/x.txt": "x\n"})
        self.put("a/report.md", LEFT)
        old = self.tip()
        self.merged("a")
        self.assertEqual((missing.waiting(old), len(self.held())), ([], 2))
        common.git("update-ref", SERVER, "main", cwd=self.main)
        self.assertEqual((self.held(), [x["out"] for x in missing.waiting(None)]), ([], [True, True]))  # the page still asks
        common.git("update-ref", SERVER, old, cwd=self.main)
        self.judged("b", files={"b/x.txt": "x\n"})
        self.put("b/report.md", REPORT + "\nCovers: a-missing-1\n")
        self.merged("b")
        self.assertEqual(self.held(), ["a-missing-2"])
        self.judged("a-missing-2", files={"c.txt": "x\n"})
        self.merged("a-missing-2")
        self.assertEqual(self.held(), [])

    def test_a_merge_that_was_cut_off(self):
        """It is in `main`, and what it left out is in no record: nothing goes out until the next `kit merge` has written it."""
        self.judged("a", files={"a/x.txt": "x\n"})
        self.put("a/report.md", LEFT)
        with mock.patch.object(merge, "_record", side_effect=Killed), self.assertRaises(Killed):
            self.kit("merge", "a")
        with self.assertRaisesRegex(common.Refused, "the merge of a has no record yet.*kit merge a "):
            missing.hold(self.tip())
        missing.hold(self.tip() + "^")  # it is not in this one
        self.merged("a")
        with self.assertRaisesRegex(common.Refused, "neither yes nor no.*`a-missing-1`"):
            missing.hold(self.tip())

    def test_a_merge_by_hand_that_is_published(self):
        """No commit of the kit has its rows and nothing holds it back any more: the coordinator is told what to ask, and how to add them."""
        self.judged("a", files={"a/x.txt": "x\n"})
        self.put("a/report.md", LEFT)
        common.git("merge", "-q", "--no-ff", "-m", "by hand", self.at(), cwd=self.main)
        common.git("update-ref", SERVER, "main", cwd=self.main)
        notes = "\n".join(self.merged("a")["notes"])
        for word in ("it left out: takes away the export as a table (`a-missing-1`, left out of \"a\": it needs a new package)\nit left out: undo (`a-missing-2`", 'kit plan add a-missing-2 "missing: undo"'):
            self.assertIn(word, notes)

    def test_the_tick_asks_once_and_ships_after_it(self):
        class Every(list):
            main_head, main = self.shas[0], {"running": False, "behind": False, "head": self.shas[0], "covered": "x", "shipped": "y", "red": None}
        waits = [{"row": "a-missing-1", "what": "undo", "why": "late", "title": "A"}]
        for by_request in False, True:
            for found, stops in (waits, True), ([{**waits[0], "gone": True}], True), ([{**waits[0], "gone": False}], False), ([], False):  # the first: a record from before it was asked
                with mock.patch.object(ship.facts, "contains", lambda *_: False), mock.patch.object(ship.common, "owner", lambda key: "request" if by_request else "auto"), \
                        mock.patch.object(ship.server, "on", lambda: by_request), mock.patch.object(ship.send, "on", lambda: by_request), \
                        mock.patch.object(ship.server, "has_all", lambda *_: False), mock.patch.object(ship.missing, "waiting", lambda sha: found):
                    got, = ship.look(Every(), None, 0)
                self.assertEqual(("`a-missing-1`" in got["what"], got["key"].split(":")[-1]), (True, got["key"].split(":")[-1]) if stops else (False, "send" if by_request else "push"))

    def test_a_spec_that_a_wish_still_names(self):
        self.put("inbox/wish.md", "# Wishes\n- the rest of `docs/specs/a.md`\n")
        self.judged("a", files={"a/x.txt": "x\n"})
        notes = self.merged("a")["notes"]
        self.assertIn("its spec stays open, a wish still names it (.work/inbox/wish.md:2): once that is built too, kit plan done a", notes)
        self.assertEqual((self.doc("specs/a.md"), rows.order(self.main)), ("# A\n", ["b"]))

    def test_whether_it_went_out(self):
        """No job is on the server at its merge; the next merge says how it went."""
        up = lambda: [x[10:] for x in self.doc("MERGES.md").splitlines() if x.startswith("- **Up:**")]
        for n, (name, shipped, want) in enumerate([("a", None, ""), ("b", "deploy=yes", "yes, published and deployed"), ("c", "deploy=no", "yes, published")]):
            common.git("update-ref", SERVER, "main", cwd=self.main)
            if shipped:
                self.put(f"ci/{self.tip()[:8]}.json", {"sha": self.tip(), "shipped": {"line": shipped}})
            self.judged(name, files={f"{name}/x.txt": "x\n"})
            self.merged(name)
            self.assertEqual(up()[0], "not yet, it goes out on the owner's word")
            self.assertEqual(up()[1:2], [want] * bool(n))
        self.put("ci/ship-owed", f"deploy {common.git('rev-parse', 'main')}\n")
        common.git("update-ref", SERVER, "main", cwd=self.main)
        self.judged("d", files={"d/x.txt": "x\n"})
        self.merged("d")
        self.assertEqual(up()[1], "not yet, it is published and its deploy is still owed")

    def test_docs_that_do_not_read_well_together(self):
        """Two jobs, each well by itself: `main` moved on after `kit ready` asked, so the merge asks once more, and nothing lands."""
        stub = (self.top / KIT / "kit.py").read_text("utf-8") + "if argv[0] == 'vault' and argv[1] == 'check':\n    print('vault: x.md names nothing')\n    sys.exit(1)\n"
        self.commit("the part", {f"{KIT}/vault/cli.py": "", f"{KIT}/kit.py": stub}, cwd=self.top)
        self.judged("a", files={"a/x.txt": "x\n"})
        self.put("kit/vault.json", {})
        old = self.tip()
        code, said = self.kit("merge", "a")
        self.assertEqual((code, self.tip()), (1, old), said)
        self.assertIn("docs that no longer read well: x.md names nothing", said)


class NoDocs(Merging):
    def test_a_project_without_docs(self):
        """Its first backlog comes with the first thing left out."""
        self.judged("a")
        self.merged("a")
        self.assertFalse((self.main / "docs").exists())
        self.judged("b")
        self.put("b/report.md", LEFT)
        self.merged("b")
        self.assertEqual(rows.order(self.main), ["b-missing-1", "b-missing-2"])
        self.clean()


if __name__ == "__main__":
    unittest.main()
