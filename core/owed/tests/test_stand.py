"""Where a box stands by what has it, and the refusal of a hand-in that leaves one behind."""
from unittest import mock

import common
from branch import core_change
from made import CHIEF, NEW, OLD, Owed
from owed import book, stand
from scratch import REPORT

HOOK = "def before_ready(batch):\n    from owed import stand\n    return stand.left(batch)\n"
DONE = "- box {}: done, the first page says it"


class HandIn(Owed):
    """Through the real `kit ready`, by the hook of a project."""

    def setUp(self):
        super().setUp()
        self.commit("the rules", self.rules(192, 0), cwd=self.main)
        common.write(self.top / ".kit/profile.py", HOOK)

    def ready(self, name="a"):
        return self.kit("ready", name)

    def test_134_of_192_old_lines_are_left_behind(self):
        self.built(files=self.rules(192, 58))
        n = self.add(self.lines(192), says="192 unclear lines get the wording they approved", on="a")
        code, text = self.ready()
        self.assertEqual(code, 1, text)
        for word in (f"box {n}, \"192 unclear lines", "134 of 192 old lines are still there: rules.md: \"the old wording of rule 058\""):
            self.assertIn(word, text)
        self.assertFalse((self.work / "a/ready.json").exists(), "nothing was handed in")
        self.commit("the rest", self.rules(192, 192), cwd=self.wt / "a")
        code, text = self.ready()
        self.assertEqual(code, 0, text)

    def test_new_wordings_that_are_missing_refuse_it_too(self):
        self.built(files={"rules.md": self.rules(192, 192)["rules.md"].replace("a new wording for rule 007\n", "something else\n")})
        self.add(self.lines(192), on="a")
        self.assertIn("1 of 192 new lines are not there word for word", self.ready()[1])

    def test_a_box_with_no_lines_wants_a_line_in_the_report(self):
        self.built()
        n = self.add("job", says="a page for the shop", on="a")
        code, text = self.ready()
        self.assertEqual(code, 1)
        self.assertIn(f"`- box {n}: done, <where one sees it>. It asks: a page for the shop", text)
        for report, ok in ((f"- box {n}: done, <where one sees it>", False), (f"> {DONE.format(n)}", False), (DONE.format(n + 1), False), (DONE.format(n), True)):
            with self.subTest(report):
                self.put("a/report.md", REPORT.replace("\nit\n", f"\nit\n{report}\n", 1))
                self.assertEqual(self.ready()[0] == 0, ok)

    def test_another_one_that_is_open_has_it(self):
        self.built()
        self.start("b")
        n = self.add("job", on="a")
        self.good("to", n, "b")
        self.assertEqual(self.ready()[0], 0)

    def test_a_row_that_the_report_covers_counts(self):
        common.write(self.top / "docs/BACKLOG.md", "| # | Batch | Status |\n|---|---|---|\n| 1 | `row-one` A page | ready |\n")
        self.built()
        n = self.add("job", on="row-one")
        self.assertEqual(self.group(n), stand.PLAN)
        self.put("a/report.md", REPORT + "\nCovers: row-one\n")
        with mock.patch.object(stand.shared, "of", lambda: []):
            self.assertIn(f"box {n}, ", self.ready()[1])

    def test_a_list_that_cannot_be_read_refuses_and_names_the_way_out(self):
        self.built()
        self.add("job", on="a")
        book.path().write_text("{", "utf-8")
        code, text = self.ready()
        self.assertEqual(code, 1)
        self.assertIn("owe restore", text)

    def test_no_list_refuses_nothing(self):
        self.built()
        self.assertEqual(self.ready()[0], 0)


class Groups(Owed):
    def setUp(self):
        super().setUp()
        self.commit("the rules", self.rules(6, 0), cwd=self.main)

    def here(self, n):
        return stand.stand(self.world_(), self.box(n))

    def test_a_job_from_its_start_to_the_version_in_use(self):
        self.built(files=self.rules(6, 6))
        n, plain = self.add(self.lines(6), on="a"), self.add("job", on="a")
        self.assertEqual(self.group(n), stand.WORK)
        self.handed()
        self.assertEqual((self.group(n), self.group(plain)), (stand.WORK, stand.WORK))
        self.merge("a")
        self.assertIn("every new line", self.here(n).proved)
        here = self.here(plain)
        self.assertEqual((here.group, bool(here.proved)), (stand.SURE, False), "merged, and nobody saw it")
        self.assertIn(f"box {plain} done", here.why)

    def test_two_names_for_what_is_missing(self):
        """An old wording that stands: nobody has it. None left and a new one missing: not sure."""
        for name, text, want, word in (("a", self.rules(6, 4)["rules.md"], stand.NOBODY, "2 of 6 old lines"), ("b", self.rules(6, 6)["rules.md"].replace("rule 003", "x"), stand.SURE, "1 of 6 new lines")):
            with self.subTest(name):
                proof = self.lines(6, name)
                self.built(name, {"rules.md": text})
                n = self.add(proof, on=name)
                self.assertEqual(self.group(n), stand.WORK, "it is being built: nothing is lost yet")
                self.handed(name)
                here = self.here(n)
                self.assertEqual(here.group, want)
                self.assertIn(word, here.why)

    def test_what_ends_without_it(self):
        proof = self.lines(6)
        self.built("a", self.rules(6, 1))
        self.built("b")
        lines, dropped, bare = self.add(proof, on="a"), self.add("job", on="b"), self.add("word")
        self.handed()
        self.merge("a")
        self.drop("b")
        self.assertEqual([(self.here(n).group, self.here(n).how) for n in (lines, dropped, bare)], [(stand.NOBODY, "merged"), (stand.NOBODY, "dropped"), (stand.NOBODY, "never")])

    def test_a_row_of_the_plan(self):
        rows = "| # | Batch | Status |\n|---|---|---|\n| 1 | `row-one` A page | ready |\n"
        common.write(self.top / "docs/BACKLOG.md", rows)
        n = self.add("job", on="row-one")
        self.assertEqual(self.group(n), stand.PLAN)
        self.asked(4, batch="row-one")
        self.assertEqual(self.group(n), stand.YOU)
        self.put("kit/asks.json", [])
        common.write(self.top / "docs/BACKLOG.md", rows.replace("| 1 | `row-one` A page | ready |\n", "| 2 | `row-two` B page | ready |\n"))
        self.assertEqual((self.here(n).group, self.here(n).how), (stand.NOBODY, "gone"))

    def test_waiting_for_a_yes_never_hides_a_lost_wording(self):
        proof = self.lines(6)
        self.built("a", self.rules(6, 6))
        self.built("b", self.rules(6, 5))
        whole, lost = self.add(proof, on="a"), self.add(proof, on="b")
        self.handed("a"), self.handed("b")
        jobs = {b["id"]: {**b, "below": "mergeable"} for b in stand.state.batches()}
        with mock.patch.object(core_change, "says", lambda b: "it changes a rule"):
            w = stand.World(list(jobs.values()), self.zero)
            self.assertEqual([stand.stand(w, self.box(n)).group for n in (whole, lost)], [stand.YOU, stand.NOBODY])

    def test_what_a_mend_brings_back_is_found_before_the_merge(self):
        proof = self.lines(6)
        self.built("a", self.rules(6, 6))
        n = self.add(proof, on="a")
        self.handed()
        self.assertEqual(self.group(n), stand.WORK)
        self.commit("other work", {"extra.md": "x\n", "more/rules.md": "x"}, cwd=self.main)
        self.assertEqual(self.group(n), stand.WORK)
        head = self.commit("a mend that takes one back", self.rules(6, 5), cwd=self.wt / "a")
        self.put("a/ready.json", {**self.record("a/ready.json"), "head": head})
        self.assertEqual((self.here(n).group, self.here(n).how), (stand.NOBODY, "handed"))

    def test_what_other_work_brings_back_is_found_before_the_merge(self):
        """In no file of the job: only `main` and the job joined show it."""
        self.commit("pages", {"docs/one.md": OLD[0] + "\n"}, cwd=self.main)
        proof = self.lines(1, "pages", "docs/")
        self.built("a", {"docs/one.md": NEW[0] + "\n"})
        n = self.add(proof, on="a")
        self.handed()
        self.assertEqual(self.group(n), stand.WORK)
        self.commit("other work", {"docs/two.md": OLD[0] + "\n"}, cwd=self.main)
        self.assertEqual((self.here(n).group, self.here(n).how), (stand.NOBODY, "handed"))

    def test_the_reviewers_line_closes_and_nobody_elses(self):
        self.built()
        n = self.add("job", on="a")
        self.put("a/report.md", f"{REPORT}\n{DONE.format(n)}\n")
        self.handed()
        for name, by, text, closes in (("the builder's line alone", None, "Fine.", False), ("in a file of another chat", CHIEF, DONE.format(n), False), ("the form", None, f"- box {n}: done, <where", False),
                                       ("a quote", None, f"> {DONE.format(n)}", False), ("its reviewer", None, DONE.format(n), True)):
            with self.subTest(name):
                self.review(text=text, by=by)
                self.merge("a")
                self.assertEqual(bool(self.here(n).proved), closes)
        self.review(text=DONE.format(n), head="0" * 40)
        self.assertFalse(self.here(n).proved, "another commit than the one that went in")

    def test_a_job_on_the_hidden_folder(self):
        """Its commits lie in the hidden folder's own repository, and so does the version that they use."""
        head = self.commit("a page", {"docs/x.md": "the new words of this page\n"}, cwd=self.top)
        self.batch("own", of="vibecode", tree=None)
        n = self.add("job", "word", on=None)
        self.put("own/batch.json", {**self.record("own/batch.json"), "tree": str(self.top)})
        self.good("to", n, "own")
        self.put("own/ready.json", {"id": "own", "base": head, "head": head, "round": 1, "at": self.iso()})
        self.put("own/merged.json", {"id": "own", "head": head, "merge": head, "at": self.iso()})
        self.assertTrue(self.world_().reaches(stand.state.of("own")))
        self.assertEqual(self.group(n), stand.SURE)
        self.say(f"box {n} done")
        self.look()
        self.assertIn("proved", self.box(n))

    def test_the_version_in_use_is_older_than_main(self):
        """Where vibecode is built, they use the commit that their copy was made from."""
        use = self.commit("the kit itself", {"core/deploy/stub.js": "x\n", **self.rules(6, 0)}, cwd=self.main)
        common.write(self.top / "tools/kit/manifest.json", {"version": "1", "from": use, "files": {}})
        self.built(files=self.rules(6, 6))
        n = self.add(self.lines(6), on="a")
        self.handed()
        self.merge("a")
        here = self.here(n)
        self.assertEqual((here.group, here.proved), (stand.WORK, ""))
        self.assertIn("comes with the next version", here.why)
        common.write(self.top / "tools/kit/manifest.json", {"version": "2", "from": common.git("rev-parse", "main"), "files": {}})
        self.assertTrue(self.here(n).proved)

    def test_a_list_changed_after_the_box_was_made_proves_nothing(self):
        self.commit("all new", self.rules(6, 6), cwd=self.main)
        n = self.add(self.lines(6, start=self.shas_of_rules()))
        self.assertTrue(self.here(n).proved)
        self.lines(5, start=self.shas_of_rules())
        self.assertFalse(self.here(n).proved)

    def shas_of_rules(self):
        return common.git("log", "--format=%H", "--grep=the rules", "main")
