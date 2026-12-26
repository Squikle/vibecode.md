"""What a merge leaves behind it: the docs, the order of the jobs that wait, and who hears of it."""
import contextlib
import json
import os
import subprocess
import unittest
from unittest import mock

import common
from branch import books, land, merge, shared, state, union
from deploy import changed
from plan import passes, rows
from scratch import REPORT
from test_merge import Killed, Merging

HEAD = "| # | Batch | Status | Waits on | Spec |\n|---|---|---|---|---|\n"
DOCS = {"docs/BACKLOG.md": f"# Backlog\n\nBy hand.\n\n{HEAD}| 1 | `a` A | ready | nothing | `docs/specs/a.md` |\n| 2 | `b` B | ready | nothing | none |\n",
        "docs/specs/a.md": "# A\n",
        "docs/DECISIONS.md": "# Decisions\n\nBy hand.\n\n| # | Decision |\n|---|---|\n| 7 | **Old.** |\n",
        "docs/MERGES.md": "# Merges\n\nBy hand.\n\n<!-- newest first -->\n\n### 2026-12-20 10:00 · old · 1234abcd\n- **What:** old\n",
        "docs/ROADMAP.md": "# Roadmap\n\n- `a` comes first\n- a plain word\n- then `b`\n"}
BRIEF = 'Build it.\n\nFrom: The owner 2026-12-23 00:39: "fix\nall of it"\n\nMore.\n'


class Books(Merging):
    """Of jobs on vibecode itself: their repository holds the docs, so one commit has it all."""

    def setUp(self):
        super().setUp()
        self.main = self.top
        os.chdir(self.top)
        self.addCleanup(setattr, common, "OF", None)
        self.commit("the docs", DOCS, cwd=self.main)

    def batch(self, name, **more):
        super().batch(name, of="vibecode", base=self.tip(), **more)

    def job(self, name, **more):
        """One that adds a row and a decision at the end of each table, and cites its decision in code."""
        old = {x: (self.top / x).read_bytes().decode("utf-8") for x in ("docs/BACKLOG.md", "docs/DECISIONS.md")}
        head = self.judged(name, {
            "docs/BACKLOG.md": old["docs/BACKLOG.md"] + f"| 1{ord(name)} | `{name}-next` N | ready | nothing | none |\n",
            "docs/DECISIONS.md": old["docs/DECISIONS.md"] + f"| DNEW-{name} | {name} holds. |\n| DNEW-{name}-2 | {name}, more. |\n",
            f"{name}/x.txt": f"decision DNEW-{name}, DNEW-{name}-2 and DNEW-{name}-other.\r\n"}, **more)
        self.put(f"{name}/brief.md", BRIEF)
        return head

    def doc(self, name) -> str:
        return common.read(self.main / "docs" / name)

    def test_harm_by_a_job_with_a_spec_is_taken_back_at_once(self):
        """The merge moves the spec to `specs/done/` and keeps the row in the archive; what takes the merge back undoes that too."""
        archive = "docs/reports/archive/backlog-merged.md"
        hook = "def before_merge(batch, tree):\n    (tree / 'last.txt').write_text(batch['id'])\n    return ['last.txt']\n"
        for what, name, core, wrote, profile in (("its spec moved", "a", None, {"docs/specs/a.md", "docs/specs/done/a.md"}, ""),
                                                 ("it wrote its own spec, which main holds in specs/done/ alone", "e", None, {"docs/specs/done/e.md"}, ""),
                                                 ("its row was kept beside that of a change of the core", "b", "a", {archive}, ""),
                                                 ("the project's own hook writes at each merge", "d", "c", {"last.txt"}, hook)):
            with self.subTest(what):
                self.setUp()
                if profile:
                    self.profile(profile)
                self.commit("the code", {"pay.py": "right\n"}, cwd=self.main)
                if core:
                    with mock.patch.object(merge.core_change, "allowed", return_value=changed.record("asked -> not", "yes", core)):
                        self.judged(core), self.merged(core)
                self.judged(name, {"pay.py": "wrong\n", **({"docs/specs/e.md": "# E\n"} if name == "e" else {})})
                at = self.merged(name)["merge"]
                files = common.git("diff", "--name-only", "--no-renames", f"{at}^1", at).split()
                self.assertLessEqual({"pay.py", "docs/MERGES.md"} | wrote, set(files))
                old = lambda x: shared.git("show", f"{at}^1:{x}")
                self.judged("back", {x: None if old(x).returncode else old(x).stdout for x in files}, review=None)
                code, said = self.kit("merge", "back", "--unreviewed", "nobody can pay")
                self.assertEqual((code, "tell the owner now" in said), (0, True), said)
                self.assertEqual((self.main / "pay.py").read_text("utf-8"), "right\n")

    def test_two_jobs_with_a_row_and_a_decision_each(self):
        heads = {name: self.job(name) for name in "ab"}
        rec = self.merged("a")
        self.assertEqual(rec["notes"], ["docs/ROADMAP.md:3 speaks of it, is that still true: - `a` comes first"])
        self.assertEqual(self.merged("b")["notes"][0][:30], "docs/ROADMAP.md:5 speaks of it")
        self.assertEqual(self.doc("BACKLOG.md"), f"# Backlog\n\nBy hand.\n\n{HEAD}| 197 | `a-next` N | ready | nothing | none |\n| 198 | `b-next` N | ready | nothing | none |\n")
        self.assertEqual(self.doc("DECISIONS.md"), DOCS["docs/DECISIONS.md"] + "| 8 | a holds. |\n| 9 | a, more. |\n| 10 | b holds. |\n| 11 | b, more. |\n")
        self.assertEqual((self.main / "b/x.txt").read_bytes(), b"decision 10, 11 and DNEW-b-other.\r\n")
        self.assertEqual(((self.main / "docs/specs/a.md").exists(), self.doc("specs/done/a.md")), (False, "# A\n"))
        merges, said = self.doc("MERGES.md"), '- **From:** The owner 2026-12-23 00:39: "fix all of it"\n- **Try:** it.\n- **Up:** no, this project has no server\n'
        self.assertTrue(merges.startswith("# Merges\n\nBy hand.\n\n<!-- newest first -->\n\n### "), merges)
        self.assertEqual([x.split(" · ", 1)[1] for x in merges.splitlines() if x.startswith("### ")],
                         [f"b · {heads['b'][:8]}", f"a · {heads['a'][:8]}", "old · 1234abcd"])
        self.assertIn(f" · {heads['b'][:8]}\n- **What:** b\n{said}- **Decisions:** 10, 11\n\n### ", merges)
        self.assertEqual(self.record("b/merged.json")["head"], heads["b"])
        self.clean()
        self.merged("b")
        self.assertEqual(self.doc("MERGES.md"), merges)

    def test_a_job_that_finishes_more_rows(self):
        row = "| {} | `{}` N | {} | nothing | {} |\n"
        self.commit("more", {"docs/BACKLOG.md": DOCS["docs/BACKLOG.md"] + row.format(3, "c", "ready", "`docs/specs/c.md`") + row.format(4, "old", "ready", "none") + row.format(5, "said", "**merged** 12-20", "none")
                             + row.format(6, "again", "ready", "none") + row.format(7, "stays", "ready", "none"),
                             "docs/specs/c.md": "# C\n", "docs/specs/done/old.md": "# Old\n", "docs/specs/done/again.md": "# 1\n", "docs/specs/again.md": "# 2\n"}, cwd=self.main)
        self.judged("a")
        self.put("b/batch.json", {"id": "b", "title": "b", "branch": "b", "base": self.shas[0], "tree": str(self.wt / "b"), "touch": ["b/"], "at": "2026-12-21T20:00:00"})
        self.put("a/report.md", REPORT + "- test_x -> skipped: it is slow\n\n- **Covers:** `b`, c.\nNo test: a name alone\n")
        self.put("a/level.json", {**self.record("a/level.json"), "tests_skipped": ["test_x"], "no_test": ["x.py"]})
        rec = self.merged("a")
        notes, text = rec["notes"], common.git("log", "-1", "--format=%B", rec["merge"])
        self.assertEqual((text.splitlines()[-1], rec["untested"]), ("a", ["test_x: it is slow", "code changed with no test: a name alone"]))
        self.assertEqual(rows.order(self.main), ["b", "old", "again", "stays"])  # `b` is a job at work; where the spec of `old` lies closes nothing
        self.assertEqual((self.doc("specs/done/c.md"), (self.main / "docs/specs/c.md").exists()), ("# C\n", False))
        self.assertIn("- **What:** a\n- **Also done:** c, said\n", self.doc("MERGES.md"))
        self.assertEqual([x[:20] for x in notes], ["docs/ROADMAP.md:3 sp", "docs/ROADMAP.md:5 sp", "b is done with it, s", "old may start, and a"])
        self.assertEqual(common.git("rev-list", "--count", "--first-parent", "main", f"^{common.git('rev-parse', 'main^1')}"), "1")  # one commit has it all
        self.clean()

    def test_what_no_line_closes(self):
        """A row that the owner holds, also when a report covers it, and one whose status says more than merged."""
        said = {"held": "held: later", "half": "merged, the second half is open", "beside": "merged with `x`", "gone": "merged on 2026-12-20 (1234abcd)", "plain": "Merged",
                "part": "merged 1/2", "most": "merged 50%", "asked": "merged?"}
        self.commit("more", {"docs/BACKLOG.md": DOCS["docs/BACKLOG.md"] + "".join(f"| {n} | `{x}` N | {how} | nothing | none |\n" for n, (x, how) in enumerate(said.items(), 3))}, cwd=self.main)
        self.judged("a", files={"a/x.txt": "x\n"})
        self.put("a/report.md", REPORT + "\nCovers: held\n")
        self.assertIn("its report says that held is done too, and that row stays, for it is on hold: held: later. Only once that is settled: kit plan done held",
                      self.merged("a")["notes"])  # the bare command would take it away against the owner's word
        self.assertEqual(rows.order(self.main), ["b", "held", "half", "beside", "part", "most", "asked"])

    def test_a_row_whose_spec_lies_among_the_done_ones(self):
        """The merge of a first half moved it there itself: only the row's own status, or this job by its name, closes it."""
        said = {"half": "merged, the second half is open", "held": "held: phase 2 after the owner's yes", "stale": "ready", "gone": "merged", "named": "ready"}
        self.commit("more", {"docs/BACKLOG.md": DOCS["docs/BACKLOG.md"] + "".join(f"| {n} | `{x}` N | {how} | nothing | none |\n" for n, (x, how) in enumerate(said.items(), 3)),
                             **{f"docs/specs/done/{x}.md": "# phase 1\n" for x in said}}, cwd=self.main)
        self.judged("a", files={"a/x.txt": "x\n"})
        self.put("a/report.md", REPORT + "\nCovers: named\n")
        notes = self.merged("a")["notes"]
        self.assertEqual(rows.order(self.main), ["b", "half", "held", "stale"])
        self.assertIn("- **Also done:** named, gone\n", self.doc("MERGES.md"))
        self.assertEqual([x for x in notes if "specs/done/" in x], ["stale may start, and a spec of its name lies in specs/done/: is it built, then kit plan done stale"])

    def test_a_number_is_for_this_job_s_decisions(self):
        """One that a merge by hand left in `main` gets none, and the entry names none for it."""
        self.commit("by hand", {"docs/DECISIONS.md": DOCS["docs/DECISIONS.md"] + "| DNEW-z | z. |\n"}, cwd=self.main)
        self.judged("a", files={"a/x.txt": "x\n"})
        self.merged("a")
        self.assertNotIn("**Decisions:**", self.doc("MERGES.md").split("### ")[1])
        self.job("b")
        self.merged("b")
        self.assertEqual(self.doc("DECISIONS.md"), DOCS["docs/DECISIONS.md"] + "| DNEW-z | z. |\n| 8 | b holds. |\n| 9 | b, more. |\n")
        run = common.run
        with mock.patch.object(common, "run", lambda args, *more, **how: subprocess.CompletedProcess(args, 124, "", "too late") if "show" in args else run(args, *more, **how)), \
                self.assertRaisesRegex(common.Refused, "too late"):  # else that one gets a number after all
            books._numbers(self.main, common.git("rev-parse", "main^1"))

    def test_the_gate_lets_more_pass(self):
        self.commit("lists", {".kit/known-reds.json": "{}"}, cwd=self.main)
        self.judged("a", {".kit/known-reds.json": '{"reds": []}'})
        self.put("a/report.md", REPORT + "\nGate lists: one is healed\n")
        self.assertIn("the gate lets more pass since then: one is healed", self.merged("a")["notes"])

    def test_cut_off_and_run_again(self):
        """Before it landed, and after."""
        for name, at in ("a", "land"), ("b", "forget"):
            self.job(name)
            real = getattr(land, at)

            def cut(*args):
                raise Killed
            with self.subTest(at), mock.patch.object(land, at, cut), self.assertRaises(Killed):
                self.kit("merge", name)
            self.assertIs(getattr(land, at), real)
            self.merged(name)
            self.assertEqual(self.doc("MERGES.md").count(f" · {name} · "), 1)
            self.assertEqual(self.doc("DECISIONS.md").count(f"{name} holds"), 1)
        self.assertIn("| 10 | b holds", self.doc("DECISIONS.md"))
        self.clean()

    def test_a_merge_by_hand_and_a_number_nobody_gave(self):
        self.judged(files={"a/x.txt": "decision DNEW-a.\nDNEW-a-b\n"})
        common.git("merge", "-q", "--no-ff", "-m", "by hand", self.at(), cwd=self.main)
        self.assertEqual(self.merged()["notes"][1:], ["its row is still in the backlog: kit plan done a",
                                                      "no decision has the name DNEW-a: a/x.txt:1:decision DNEW-a."])

    def test_what_stays_a_conflict(self):
        """Each row: the doc before, `main`'s, the job's, what comes out of it. None: a person settles it."""
        table = "| # | D |\n|---|---|\n"
        for name, was, ours, theirs, want in [
                ("a row of each", "| 1 |\n", "| 1 |\n| 2 |\n", "| 1 |\n| x |\n", "| 1 |\n| 2 |\n| x |\n"),
                ("main took out the last one", "| 1 |\n| 2 |\n", "| 1 |\n", "| 1 |\n| 2 |\n| x |\n", "| 1 |\n| x |\n"),
                ("the job changed that one", "| 1 |\n| 2 |\n", "| 1 |\n", "| 1 |\n| 2 b |\n| x |\n", None),
                ("text", "a\n", "a\nb\n", "a\nc\n", None),
                ("text among rows", "| 1 |\n", "| 1 |\n| 2 |\n", "| 1 |\n\nMind this.\n", None),
                ("a list", "- a\n", "- a\n- b\n", "- a\n- c\n", "- a\n- b\n- c\n"),
                ("the same row", "| 1 |\n", "| 1 |\n| 2 |\n", "| 1 |\n| 2 |\n| x |\n", "| 1 |\n| 2 |\n| x |\n"),
                ("both made the file", None, table + "| 2 |\n", table + "| x |\n", table + "| 2 |\n| x |\n"),
                ("no end of line, another alphabet", "| ü |", "| ü |\n| 2 |", "| ü |\n| x |", "| ü |\n| 2 |\n| x |\n")]:
            for file in "docs/QUESTIONS.md", "docs/VISION.md":
                with self.subTest(name, file=file):
                    common.git("switch", "-q", "main", cwd=self.main)
                    if was is not None or (self.main / file).exists():
                        self.commit("was", {file: was}, cwd=self.main)
                    common.git("switch", "-q", "-C", "lane", cwd=self.main)
                    head = self.commit("theirs", {file: theirs}, cwd=self.main)
                    common.git("switch", "-q", "main", cwd=self.main)
                    tip = self.commit("ours", {file: ours}, cwd=self.main)
                    with mock.patch.object(common, "OF", "vibecode"):
                        tree, clash = merge.shared.compose(tip, head)
                    if want is None or "VISION" in file:
                        self.assertEqual(clash, [file])
                    else:
                        self.assertEqual((clash, common.run(["git", "show", f"{tree}:{file}"], 60).stdout), ([], want))
        self.assertEqual([x for x in union.GROWS if x.endswith(".py")], [])

    def test_why_it_was_built(self):
        for brief, want in [
                (BRIEF, 'The owner 2026-12-23 00:39: "fix all of it"'), ("- **From:** `docs/specs/a.md`\n- **Touch:** x\n", "`docs/specs/a.md`"),
                ("From: decision 12\nTouch: x\n", "decision 12"), ("Taken from: x\n", "no cause named"), ("From:\n\nx", "no cause named"), ("", "no cause named"),
                ("From: " + "word " * 200, "word " * 79 + "...")]:
            with self.subTest(brief[:20]):
                self.assertEqual(books.cause(brief), want.replace(" ...", "..."))


class Beside(Merging):
    def test_the_docs_lie_beside_the_project(self):
        """Its commit holds none of them. They get their books once it has landed: in a commit of their own, or where git never looks."""
        for folder in "docs/", ".work/docs/":
            with self.subTest(folder):
                self.setUp()
                self.commit("where", {".kit/kit.json": json.dumps({"engine": "fake", "docs_folder": folder})}, cwd=self.top)
                for name, text in DOCS.items():
                    common.write(self.top / folder / name.removeprefix("docs/"), text)
                common.write(self.top / ".kit/profile.py", f"def after_merge(b):\n    with open({str(self.work / 'ran')!r}, 'a') as f:\n        f.write('ran ')\n")
                common.git("add", "-A", cwd=self.top), common.git("commit", "-q", "--allow-empty", "-m", "the docs", cwd=self.top)
                self.judged(files={"a/x.txt": "x\n"})
                with mock.patch.object(books, "keep", side_effect=common.Refused("held", "later")):
                    rec = self.merged()
                self.assertIn("its docs: Refused: gate: held", rec["after_error"])
                self.assertEqual(rec["notes"], [rec["after_error"]])
                self.assertIsNone(self.merged()["after_error"])  # the next run does what is left
                self.merged()
                merges, rows_ = (common.read(self.top / folder / x) for x in ("MERGES.md", "BACKLOG.md"))
                self.assertEqual((merges.count("· a ·"), "`a`" in rows_), (1, False))
                self.assertEqual(common.read(self.work / "ran"), "ran ")  # the project's own hook had ended well the first time
                self.assertEqual(common.git("diff", "--name-only", "main~1", "main"), "a/x.txt")
                self.judged("b")
                with mock.patch.object(books, "after", side_effect=Killed), self.assertRaises(Killed):
                    self.kit("merge", "b")
                self.assertIsNone(self.merged("b")["after_error"])
                self.assertEqual(common.read(self.work / "ran"), "ran ran ")  # once for each job, also when killed between the hook and the docs
                self.assertEqual(common.git("status", "--porcelain", cwd=self.top), "")


class Walks(Merging):
    def test_the_try_steps_may_hold_a_merge(self):
        ok, bad = {"step": "open it", "ok": True, "error": ""}, {"step": "click", "ok": False, "error": "no button"}
        head = self.judged()
        self.commit("rule", {".kit/app.json": '{"walk_holds": true}'}, cwd=self.main)
        self.put("app/here.json", {"walk": "npx playwright test {spec}"})
        kit = common.HERE.relative_to(common.root(common.HERE)).as_posix()
        self.commit("the part", {f"{kit}/walk/cli.py": ""}, cwd=self.top)
        for name, rec, code, said in [
                ("no walk", None, 1, f"the Try steps of a were not walked at {head[:12]}"),
                ("an older version's", {"head": self.shas[0], "steps": [ok]}, 1, f"only at {self.shas[0][:12]}"),
                ("a broken step", {"head": head, "steps": [ok, bad]}, 1, 'its Try step "click" fails: no button; fix: correct it'),
                ("one nobody came to", {"head": head, "steps": [{**ok, "ok": None, "error": "skipped"}]}, 1, "was not walked to its end: skipped"),
                ("a copy that stayed", {"head": head, "steps": [ok], "verdict": "FAIL", "why": "the copy did not go: x"}, 1, "is no pass: the copy did not go: x"),
                ("changes in no commit", {"head": head, "steps": [ok], "verdict": "UNJUDGED", "why": "it walked changes"}, 1, "is no pass: it walked changes"),
                ("no word", {"head": head, "steps": []}, 1, "says nothing of any step")]:
            with self.subTest(name):
                self.put("a/walk.json", rec)
                self.stays(code, said)
        self.put("app/here.json", None), self.put("a/walk.json", None)
        self.stays(1, "so nothing can walk them; fix: say there how to walk them")
        self.put("app/here.json", {"walk": "npx playwright test {spec}"})
        self.put("a/walk.json", {"head": head, "steps": []})
        with common.lock("beside-a"):  # `kit ready` started one, and it is not through
            self.stays(3, "says nothing of any step")
        for name, rec, report in ("a good one", {"head": head, "steps": [ok], "verdict": "PASS"}, REPORT), ("no file of steps", {"head": head, "steps": [], "verdict": "SKIP"}, REPORT), \
                ("nothing to see", None, REPORT.replace("## Try\nit", "## Try\nnothing to see: a guard")):
            with self.subTest(name):
                self.put("a/walk.json", rec), self.put("a/report.md", report)
                self.assertIsNone(merge._walked("a", head))
        self.put("a/report.md", REPORT), self.put("a/walk.json", None)
        self.commit("not here", {f"{kit}/walk/cli.py": None}, cwd=self.top)
        self.merged()

    def test_it_asks_for_a_walk_only_where_kit_walk_can(self):
        """Both read the same: `.kit/app.json` of the hidden folder, and this machine's word (here.json)."""
        self.judged()
        kit = common.HERE.relative_to(common.root(common.HERE)).as_posix()
        self.commit("the part", {f"{kit}/walk/cli.py": ""}, cwd=self.top)
        how, none, again, never = {"walk": "x {spec}"}, {}, "fix: kit walk a", "so nothing can walk them"
        for name, main, here, said in [
                ("on this machine alone", none, how, again), ("in the settings", how, none, again), ("nowhere", none, none, never),
                ("an empty one, which kit walk refuses", {"walk": ""}, none, again), ("not to be read", how, "{", "is not valid JSON")]:
            common.write(self.top / ".kit/app.json", {"walk_holds": True, **main}), self.put("app/here.json", here)
            for held, code in (contextlib.nullcontext(), 1), (common.lock("beside-a"), 3 if said is again else 1):  # `kit ready` started one that still runs
                with self.subTest(name, code=code), held:
                    with self.assertRaises(common.Refused) as no:
                        merge._walked("a", "f" * 40)
                    self.assertEqual((no.exception.code, said in str(no.exception)), (code, True), no.exception)


class Hear(Merging):
    def test_who_hears_of_a_merge(self):
        kit = common.HERE.relative_to(common.root(common.HERE)).as_posix()
        self.judged(), self.judged("b")
        self.merged()
        self.assertEqual([x for word in ("app", "follow", "vault", "relate") for x in self.calls(word)], [])
        stub = (self.top / kit / "kit.py").read_text("utf-8") + "if argv[0] == 'follow':\n    sys.exit('gate: no such place; fix: name one')\n" \
            + f"if argv[0] == 'relate':\n    import os, pathlib\n    pathlib.Path({str(self.work / 'where.txt')!r}).write_text(os.getcwd(), 'utf-8')\n"
        self.commit("parts", {f"{kit}/{x}/cli.py": "" for x in ("app", "follow", "vault", "relate")} | {f"{kit}/kit.py": stub}, cwd=self.top)
        rec = self.merged("b")
        self.assertEqual((rec["after_error"], rec["notes"]), (None, ["kit follow kick: gate: no such place; fix: name one"]))
        self.until(lambda: self.calls("vault") and self.calls("relate") and self.record("where.txt"))
        self.assertTrue(os.path.samefile(self.record("where.txt"), common.project()), "the commit is the project's: git beside the docs does not know it")
        self.assertEqual([self.calls(x) for x in ("app", "follow", "vault", "relate")],
                         [["app kick"], ["follow kick"], ["vault build --if-changed --wait"], [f"relate learn {rec['merge']}"]])
        self.judged("c")
        kit = shared.kit

        def broken(*words, **how):
            if words[1:] == ("kick",):
                raise OSError("no such program")
            return kit(*words, **how)
        with mock.patch.object(shared, "kit", broken):
            rec = self.merged("c")
        self.assertEqual((rec["after_error"], rec["notes"]), (None, ["kit app kick: no such program", "kit follow kick: no such program"]))


class Line(Merging):
    ROWS = f"# Backlog\n\n{HEAD}" + "".join(f"| {n} | `{x}` X | {how} | nothing | none |\n" for n, (x, how) in
                                           enumerate({"d": "ready", "c": "ready", "a": "ready", "h": "held: later"}.items()))

    def test_the_order_is_the_backlog_s(self):
        self.commit("the backlog", {"docs/BACKLOG.md": self.ROWS}, cwd=self.top)
        self.put("kit/owner.json", {"set": {"builders": {"value": 1}}})
        self.start("z")
        for n, name in enumerate(["a", "x", "c", "h", "d"]):  # `x` has no row
            self.batch(name, tree=None, at=f"2026-12-21T20:0{n}:00", **{"from": "main"})
        slot = "no free slot of 1"
        self.assertEqual(list(state.queue().items()), [("d", slot), ("x", slot), ("c", slot), ("a", slot), ("h", "it is on hold: held: later")])
        for name in "ax":
            code, said = self.kit("start", name, "--first")
            self.assertEqual((code, said), (0, f"QUEUED {name}: {slot}"))
        self.assertEqual("".join(state.queue()), "xadch")
        self.assertIn("z is building already, it waits in no line", self.kit("start", "z", "--first")[1])
        self.put("z/closed.json", {"id": "z", "as": "dropped", "at": "2026-12-21T21:00:00"})
        self.assertEqual([k for k, why in state.queue().items() if not why], ["x"])
        self.assertIn("STARTED x ", self.kit("start", "x")[1])
        (self.top / "docs/BACKLOG.md").write_bytes(b"\xff\xfe")  # nobody goes blind for it
        self.assertEqual("".join(state.queue()), "achd")

    def test_a_row_that_may_not_start(self):
        self.commit("the backlog", {"docs/BACKLOG.md": self.ROWS}, cwd=self.top)
        for name, held, why in ("h", {}, "it is on hold: held: later"), ("a", {"a": "the plan p is not checked yet"}, "the plan p is not checked yet"):
            with self.subTest(name), mock.patch.object(passes, "held", lambda held=held: held):
                code, said = self.kit("start", name, "--title", "t", "--brief", str(self.work / "brief.md"), "--touch", name)
                self.assertEqual((code, f"{name} may not start: {why}; fix: " in said, (self.work / name).exists()), (1, True, False), said)
        self.start("a")
        self.assertIn("app is no name", self.kit("start", "app", "--title", "t", "--brief", str(self.work / "brief.md"), "--touch", "b")[1])


if __name__ == "__main__":
    unittest.main()
