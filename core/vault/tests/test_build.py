"""`kit vault` on an invented project with its own git: the build, its record and history, the check before a merge."""
import contextlib
import errno
import io
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import common
from plan import rows
from preview import preview
from vault import app, build, cli, history, keep, source, views
from vault.tests.test_notes import FILES, front

OWNER = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
HANDOVER = "docs/HANDOVER.md"


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(temp.cleanup)
        self.addCleanup(os.chdir, os.getcwd())
        self.top = Path(temp.name).resolve() / "my project"
        self.vault = self.top / ".work/vault"
        self.top.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("The project", {**FILES, ".gitignore": ".work/\n", "src/a.py": "a = 1\n"})
        os.chdir(self.top)
        for patch in (mock.patch.object(keep, "QUIET_S", 0), mock.patch.object(app, "is_open", lambda vault: self.open)):
            patch.start()
            self.addCleanup(patch.stop)
        self.open = False

    def git(self, *args, at=None):
        return subprocess.run(["git", *args], cwd=at or self.top, check=True, capture_output=True, encoding="utf-8",
                              env={**os.environ, **OWNER}).stdout.strip()

    def commit(self, text, files):
        for rel, body in files.items():
            (self.top / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.top / rel).write_bytes(body.encode())
        self.git("add", "-A")
        self.git("commit", "-q", "-m", text)
        return self.git("rev-parse", "--short=8", "HEAD")

    def kit(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = cli.main(["vault", *args])
        return code, out.getvalue()

    def refused(self, *args):
        with self.assertRaises(common.Refused) as e, contextlib.redirect_stdout(io.StringIO()):
            cli.main(["vault", *args])
        return str(e.exception)

    def text(self, rel):
        return (self.vault / rel).read_bytes().decode()

    def edit(self, rel, old, new):
        text = self.text(rel)
        self.assertIn(old, text)
        (self.vault / rel).write_bytes(text.replace(old, new).encode())


class Build(Project):
    def test_a_line_of_yours_lives_through_builds_and_the_page_is_not_touched(self):
        page = self.vault / "live/Now.md"
        page.parent.mkdir(parents=True)
        page.write_bytes(b"now\n")
        code, said = self.kit("build")
        self.assertEqual((code, " 0 written" in said), (0, False), said)
        self.edit(HANDOVER, "See ", "My own words.\n\nSee ")
        for n in (1, 2):
            self.commit("More", {HANDOVER: FILES[HANDOVER] + f"\nMore {n}.\n"})
            self.assertEqual(self.kit("build")[0], 0)
            self.assertEqual((self.text(HANDOVER).count("My own words."), f"More {n}." in self.text(HANDOVER)), (1, True))
        self.assertEqual(page.read_bytes(), b"now\n")
        self.assertIn("as `main` is", self.kit("status")[1])

    def preview(self, state="on"):
        """The record of a preview with the job `rain` in it, as the preview itself makes it. Gives the job's commit."""
        main = self.git("rev-parse", "main")
        self.git("switch", "-q", "-C", "rain", main)
        self.commit("Rain", {"src/rain.py": "wet = 1\n"})
        job = self.git("rev-parse", "HEAD")
        self.git("switch", "-q", "main")
        made = preview.compose(self.top, main, [{"id": "rain", "commit": job}])
        common.write(self.top / ".work/preview/state.json", {"state": state, **made})
        return job

    def test_a_job_that_a_preview_runs_has_a_note_that_says_so(self):
        self.kit("build")
        for state in ("on", "starting", "failed", "ending"):
            with self.subTest(state):
                job = self.preview(state)
                self.assertEqual(self.kit("build")[0], 0)
                self.assertEqual((self.vault / "preview/rain.md").is_file(), state == "on")
                if state == "on":
                    said = front((self.vault / "preview/rain.md").read_bytes())[0]
                    self.assertEqual((said["batch"], said["where"], said["preview"], said["sha"]), ("rain", "preview", True, job[:8]))

    def test_if_changed_looks_at_all_that_a_note_is_made_of(self):
        self.kit("build")
        self.assertIn("nothing new", self.kit("build", "--if-changed")[1])
        self.assertIn(" 0 written", self.kit("build")[1])
        for name, change in (("a commit", lambda: self.commit("More", {HANDOVER: "# New\n"})),
                             ("a log", lambda: common.write(self.top / ".work/log/a.md", "- 2026-01-02 GATE x\n")),
                             ("a preview", self.preview),
                             ("another folder", lambda: common.write(self.top / ".work/kit/owner.json", {"set": {"vault": {"value": ".work/notes"}}}))):
            with self.subTest(name):
                change()
                self.assertNotIn("nothing new", self.kit("build", "--if-changed")[1])
                self.assertIn("nothing new", self.kit("build", "--if-changed")[1])
        self.assertTrue((self.top / ".work/notes/AGENTS.md").is_file())

    def test_the_same_line_on_both_sides_is_said_everywhere_until_resolved(self):
        self.kit("build")
        self.edit(HANDOVER, "never", "always")
        self.commit("More", {HANDOVER: FILES[HANDOVER].replace("never", "at times")})
        code, said = self.kit("build")
        self.assertEqual((code, HANDOVER in said, "kit vault resolve" in said), (1, True, True))
        self.assertIn("[!warning] 1 note with", self.text("my project.md"))
        self.assertEqual(self.kit("status")[0], 1)
        for bad in ("docs/NOPE.md", "../src/a.py", str(self.top / "AGENTS.md"), ".vaultify/manifest.json"):
            self.assertIn("no note that waits", self.refused("resolve", bad))
        self.edit(HANDOVER, "always", "always or at times")
        self.assertEqual(self.kit("resolve", str(self.vault / HANDOVER))[0], 0)
        self.assertEqual(self.kit("build", "--if-changed")[0], 0)
        self.assertNotIn("[!warning]", self.text("my project.md"))
        self.assertIn("always or at times", self.text(HANDOVER))

    def test_a_note_whose_doc_is_gone_is_the_owners_once_they_say_so(self):
        self.kit("build")
        self.edit(HANDOVER, "See ", "My own words.\n\nSee ")
        self.git("rm", "-q", HANDOVER)
        self.commit("Gone", {})
        self.assertIn(f"makes it theirs:\n    {HANDOVER}", self.kit("build")[1])
        self.kit("resolve", HANDOVER)
        self.assertNotIn("makes it theirs", self.kit("status")[1])

    def test_a_project_named_like_the_file_of_rules_has_both_notes(self):
        for name in ("agents", "AGENTS"):
            with self.subTest(name):
                self.commit("Name", {".kit/kit.json": json.dumps({"name": name})})
                self.assertEqual(self.kit("build")[0], 0)
                self.assertIn("![[Now]]", self.text(build.record()["hub"]))
                self.assertIn("# Agents", self.text("AGENTS.md"))

    def test_a_hub_of_before_gives_its_name_to_the_file_of_rules(self):
        """A vault of the kit before, in a project named `agents` that got its `AGENTS.md` only later."""
        rules = self.top / "AGENTS.md"
        text = rules.read_text(encoding="utf-8")
        rules.unlink()
        self.commit("No rules", {".kit/kit.json": json.dumps({"name": "agents"})})
        with mock.patch.object(views, "style", lambda *_: {"tag": "older", "views": "views/", "hub": "agents.md"}):
            self.assertEqual(self.kit("build")[0], 0)
        self.assertIn("older/hub", self.text("agents.md"))
        self.commit("Rules", {"AGENTS.md": text})
        self.assertEqual(self.kit("build")[0], 0)
        self.assertIn("older/hub", self.text("agents hub.md")), self.assertIn("# Agents", self.text("AGENTS.md"))

    def test_what_a_job_left_out_waits_for_the_owners_word(self):
        """Its row is the merge's own, and no build may ask somebody to mend it."""
        rows.missing(self.top, "alpha", [{"row": "alpha-missing-1", "what": "a blue one", "why": "no paint"}])
        self.commit("Its rows", {})
        self.assertEqual(self.kit("build")[0], 0)
        p, _ = front((self.vault / "batches/alpha-missing-1.md").read_bytes())
        self.assertEqual((p["status"], p["waits_on"]), ("2 Planned, waits", "the owner's word"))

    def test_a_row_that_cannot_be_read_is_named_and_the_rest_is_built(self):
        self.commit("Bad", {"docs/DECISIONS.md": FILES["docs/DECISIONS.md"].replace("| 2 |", "| two |")})
        code, said = self.kit("build")
        self.assertEqual((code, "DECISIONS row: | two |" in said), (1, True), said)
        self.assertIn("[!warning] 1 row of the docs", self.text("my project.md"))
        self.assertTrue((self.vault / "decisions/D001.md").is_file())

    def test_one_run_at_a_time(self):
        with common.lock("vault"):
            with self.assertRaises(common.Refused):
                self.kit("build")
            with common.lock("vault-next"), self.assertRaisesRegex(common.Refused, "vault-next"):     # one waits already, it builds for this one too
                build.build(True, 60)
        self.assertFalse(self.vault.exists())

    def test_a_build_that_nobody_sees_leaves_its_error_whatever_it_was(self):
        for error in (subprocess.TimeoutExpired("git", 120), KeyError("x"), OSError("no space")):
            with self.subTest(error), mock.patch.object(source, "history", side_effect=error), self.assertRaises(type(error)):
                self.kit("build")
            self.assertIn(type(error).__name__, build.record()["error"])
            self.assertIn("broke off", self.kit("status")[1])

    def test_no_docs_never_clear_the_vault(self):
        self.kit("build")
        self.git("rm", "-r", "-q", "docs")
        self.git("commit", "-q", "-m", "Gone")
        self.assertIn("no docs", self.refused("build"))
        self.assertTrue((self.vault / HANDOVER).is_file())
        code, said = self.kit("status")
        self.assertEqual((code, "broke off" in said), (1, True))

    def test_docs_that_git_never_sees(self):
        common.write(self.top / ".kit/kit.json", {"docs_folder": ".work/docs/"})
        for rel, text in FILES.items():
            common.write(self.top / ".work" / rel, text)
        self.assertEqual(self.kit("build")[0], 0)
        p, _ = front((self.vault / "batches/alpha.md").read_bytes())
        self.assertEqual(p["source"], ".work/docs/specs/alpha.md")
        common.write(self.top / ".work" / HANDOVER, "# New\n")
        self.assertIn(" 1 written", self.kit("build", "--if-changed")[1])
        self.assertEqual(build.check("main"), ([], []))

    def test_a_folder_that_git_would_store_is_refused(self):
        common.write(self.top / ".work/kit/owner.json", {"set": {"vault": {"value": "notes"}}})
        self.assertIn("git would store", self.refused("build"))
        self.assertFalse((self.top / "notes").exists())


class Merged(Project):
    def test_a_batch_carries_what_its_merge_touched_also_with_its_rows_in_a_commit_of_their_own(self):
        base = self.git("rev-parse", "--short=8", "HEAD")
        self.git("checkout", "-q", "-b", "beta")
        self.commit("beta: the fix\n\nIt also needs `alpha` and `nobody`.", {"src/a.py": "a = 2\n", "tools/x - y.py": "x\n"})
        self.git("checkout", "-q", "main")
        self.git("merge", "-q", "--no-ff", "-m", "Merge branch 'beta'", "beta")
        self.commit("Merge beta: its rows", {HANDOVER: FILES[HANDOVER] + "\nbeta is built.\n"})
        self.kit("build")
        p, _ = front((self.vault / "batches/beta.md").read_bytes())
        self.assertEqual((p["files"], p["base"], p["related"]), ([HANDOVER, "src/a.py", "tools/x - y.py"], base, ["[[batches/alpha]]"]))

    def test_paths_with_spaces_and_dashes_are_one_path(self):
        names = ["docs/specs/done/How it works.md", "docs/specs/done/a – b.md"]
        self.commit("Merge specs: done", {n: "# A spec\n" for n in names})
        got = source.history(self.top, "main")
        files = [f for land in got["merge"].values() for f in land["files"]]
        for name in names:
            self.assertEqual((name in files, Path(name).stem in got["done"]), (True, True), name)


class History(Project):
    def log(self):
        return [x.split(" ")[0] for x in self.git("log", "--format=%s", at=self.vault).splitlines()]

    def test_your_edits_first_then_the_build(self):
        self.kit("build")
        self.assertEqual(self.log(), ["build", "edits"])             # what stood there before the first one is kept too
        self.kit("build")                                            # nothing new, no commit
        (self.vault / "mine.md").write_text("mine\n", encoding="utf-8")
        self.commit("More", {HANDOVER: "# New\n"})
        self.kit("build")
        self.assertEqual(self.log(), ["build", "edits", "build", "edits"])
        self.assertEqual(self.git("show", "--name-only", "--format=", "HEAD~1", at=self.vault), "mine.md")

    def test_an_older_tools_notes_are_taken_over_only_as_its_last_build_left_them(self):
        made = "> generated by it at `1234abcd`\n\n# a\n"
        for name, text in (("same.md", made), ("edited.md", made), ("mine.md", "my words\n")):
            common.write(self.vault / "mesh" / name, text)
        self.assertEqual(history.untouched(self.vault), {})          # no history, so nobody knows
        history.keep(self.vault, "build 1234abcd")
        self.edit("mesh/edited.md", "# a", "# a, my words")
        history.keep(self.vault, "edits 2026-01-02 10:00")
        common.write(self.vault / "mesh/copy.md", made)
        self.assertEqual(history.untouched(self.vault), {"mesh/same.md": keep.h12(made.encode())})
        (self.vault / ".vaultify").mkdir()
        relate = mock.patch.object(build, "_map", lambda b: b.put("mesh/edited.md", b"# a, new\n") or b.put("mesh/new.md", b"# n\n") or True)
        with relate:
            code, said = self.kit("build")
        self.assertEqual((code, build.record()["conflicts"]), (1, ["mesh/edited.md"]), said)
        self.assertEqual({p.name: p.read_text(encoding="utf-8").splitlines()[-1] for p in (self.vault / "mesh").iterdir()},
                         {"edited.md": "# a, my words", "mine.md": "my words", "copy.md": "# a", "new.md": "# n"})

    def test_a_save_that_became_a_note_is_named_until_it_is_gone(self):
        self.kit("build")
        at = self.vault / "saved/HANDOVER abcdef.md"
        common.write(at, "my words\n")
        self.assertNotIn("nothing new", self.kit("build", "--if-changed")[1])
        self.assertIn("nothing new", self.kit("build", "--if-changed")[1])
        self.assertIn("[[saved/HANDOVER abcdef]]", self.text("my project.md"))
        self.assertIn("saved/HANDOVER abcdef.md", self.kit("status")[1])
        at.rename(at.with_name("Mine.md"))
        self.assertNotIn("saved/", self.kit("status")[1])
        self.kit("build", "--if-changed")
        self.assertNotIn("[!warning]", self.text("my project.md"))

    def test_a_path_that_is_too_long_makes_no_build_a_full_one(self):
        def put(k, rel, data):
            return k._not_now(rel, OSError(errno.ENAMETOOLONG, "too long")) if rel == HANDOVER else real(k, rel, data)
        real = keep.Keep.put
        with mock.patch.object(keep.Keep, "put", put):
            code, said = self.kit("build")
        self.assertEqual((code, "too long" in said, "held" in said), (0, True, False), said)
        self.assertIn("nothing new", self.kit("build", "--if-changed")[1])

    def test_a_build_that_was_cut_off_is_named_so(self):
        self.kit("build")
        self.commit("More", {HANDOVER: "# New\n"})
        with mock.patch.object(keep.Keep, "sweep", side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.kit("build")
        self.commit("More", {HANDOVER: "# Newer\n"})
        self.kit("build")
        self.assertEqual(self.log(), ["build", "build-partial", "build", "edits"])

    def test_a_folder_with_a_history_of_its_own_gets_no_commit(self):
        for name, inside in (("the folder", self.vault), ("one above it", self.top.parent)):
            with self.subTest(name):
                at = self.top.parent / "elsewhere"
                vault = at / "vault" if inside != self.vault else self.vault
                own = at if inside != self.vault else self.vault
                own.mkdir(parents=True, exist_ok=True)
                self.git("init", "-q", at=own)
                self.git("commit", "-q", "--allow-empty", "-m", "mine", at=own)
                vault.mkdir(exist_ok=True)
                (vault / "note.md").write_text("x\n", encoding="utf-8")
                self.assertTrue(history.keep(vault, "build x").startswith("none"))
                self.assertEqual(self.git("log", "--format=%s", at=own), "mine")

    def test_a_damaged_history_is_said_and_the_project_around_it_gets_no_commit(self):
        self.kit("build")
        (self.vault / ".git/HEAD").unlink()
        head = self.commit("More", {HANDOVER: "# New\n"})
        code, said = self.kit("build")
        self.assertEqual((code, "own history failed" in said, self.text(HANDOVER).endswith("# New\n")), (0, True, True), said)
        self.assertEqual((self.git("rev-parse", "--short=8", "HEAD"), self.git("status", "--porcelain")), (head, ""))

    def test_a_callers_git_variables_reach_no_other_repository(self):
        self.kit("build")
        before = self.git("for-each-ref"), (self.top / ".git/index").read_bytes(), (self.top / ".git/config").read_bytes()
        (self.vault / "mine.md").write_text("mine\n", encoding="utf-8")
        with mock.patch.dict(os.environ, {"GIT_DIR": str(self.top / ".git"), "GIT_INDEX_FILE": str(self.top / ".git/index")}):
            said = history.edits(self.vault)
        self.assertRegex(said, r"^[0-9a-f]{7,}$")
        self.assertEqual((self.git("for-each-ref"), (self.top / ".git/index").read_bytes(), (self.top / ".git/config").read_bytes()), before)
        self.assertEqual(self.log()[0], "edits")


class Check(Project):
    def branch(self, files, name="lane"):
        self.git("checkout", "-q", "-b", name)
        self.commit("The lane", files)
        self.git("checkout", "-q", "main")

    def test_what_a_batch_would_break(self):
        bad = FILES["docs/DECISIONS.md"].replace("| 2 |", "| two |")
        twice = "# R\n\n## One\n\nx\n\n## One\n\n" + "a long line of a report\n" * 2800
        for name, lane, main, code, want in (
                ("a row that no longer reads", {"docs/DECISIONS.md": bad}, {}, 1, "vault: DECISIONS row: | two |"),
                ("two parts of one name", {"docs/BIG.md": twice}, {}, 1, "vault: docs/BIG.md: the heading `## One` stands there twice"),
                ("only code", {"src/a.py": "a = 3\n"}, {}, 0, "vault: the docs of lane read well"),
                ("docs that read", {HANDOVER: "# New\n"}, {}, 0, "vault: the docs of lane read well"),
                ("a conflict, judged as `main` has it", {"docs/DECISIONS.md": bad}, {"docs/DECISIONS.md": FILES["docs/DECISIONS.md"].replace("| 2 |", "| 3 |")},
                 0, "not judged, it conflicts with `main`: docs/DECISIONS.md"),
                ("`main` has the fault already", {HANDOVER: "# New\n"}, {"docs/DECISIONS.md": bad}, 0, "vault: the docs of lane read well")):
            with self.subTest(name):
                first = self.git("rev-parse", "HEAD")
                self.branch(lane)
                if main:
                    self.commit("Main", main)
                got, said = self.kit("check", "lane")
                self.assertEqual((got, said[:len(want)]), (code, want), said)
                self.git("reset", "-q", "--hard", first)
                self.git("branch", "-q", "-D", "lane")

    def test_a_conflict_in_a_folder_of_another_language(self):
        self.git("config", "core.quotepath", "on")                   # git's own default, whatever this computer has
        path, row = "Заметки/BACKLOG.md", "| 9 | `{}` A row | it | ready | - | - | - |\n"
        old = FILES["docs/BACKLOG.md"].replace("docs/", "Заметки/")
        self.commit("Docs", {".kit/kit.json": '{"docs_folder": "Заметки/"}', path: old})
        self.branch({path: old + row.format("x")})
        self.commit("Main", {path: old + row.format("y")})
        self.assertEqual(self.kit("check", "lane"), (0, f"not judged, it conflicts with `main`: {path}\nvault: the docs of lane read well\n"))

    def test_a_batch_by_its_branch_and_a_name_that_is_none(self):
        self.branch({"docs/DECISIONS.md": FILES["docs/DECISIONS.md"].replace("| 2 |", "| two |")}, "work/lane")
        lane = self.top / ".work/b1/tree"
        self.git("worktree", "add", "-q", "--detach", lane, "work/lane")
        common.write(self.top / ".work/b1/batch.json", {"tree": str(lane)})
        self.assertEqual([self.kit("check", x)[0] for x in ("b1", "work/lane")], [1, 1])
        self.assertIn("no job and no branch nope", self.refused("check", "nope"))
        self.git("worktree", "remove", "--force", lane)
        self.assertIn("no folder of the job b1", self.refused("check", "b1"))
        self.assertFalse(self.vault.exists())                        # it only looks


class Hidden(Project):
    def test_the_docs_lie_beside_the_project(self):
        """In a repository of their own. What a job changed stands in the project's, whose commit names no job."""
        base, project = self.git("rev-parse", "--short=8", "HEAD"), self.top
        (project / ".git/info/exclude").write_text(f"/{common.HIDDEN}/\n", encoding="utf-8")
        sha = self.commit("A plain commit", {"src/a.py": "a = 3\n", "AGENTS.md": "# Ours, not that of the hidden folder\n", HANDOVER: "# Ours too\n"})
        self.top = project / common.HIDDEN
        self.top.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("The docs", {**FILES, ".gitignore": ".work/\n"})
        self.vault = self.top / ".work/vault"
        common.write(self.top / ".work/alpha/batch.json", {"tree": str(project)})
        common.write(self.top / ".work/alpha/merged.json", {"merge": self.git("rev-parse", "main", at=project), "at": "2026-12-20T10:00:00"})
        for here in project, self.top:
            os.chdir(here)
            self.assertEqual(self.kit("check", "alpha"), (0, "vault: the docs of alpha read well\n"))
        self.kit("build")
        p, _ = front((self.vault / "batches/alpha.md").read_bytes())
        self.assertEqual((p["files"], p["base"], p.get("docs")), (["AGENTS.md", HANDOVER, "src/a.py"], base, None), sha)
        self.assertEqual((self.git("status", "--porcelain", at=project), (project / ".work").exists()), ("", False))
        self.assertIsNone(build.build(if_changed=True))
        self.top = project
        self.commit("Another", {"src/b.py": "b = 1\n"})
        self.assertIsNotNone(build.build(if_changed=True))


class Map(Project):
    """`mesh/` comes from `kit relate export`, once that part is there."""

    def run_as(self, code, notes):
        def run(args, *_, **__):
            self.assertEqual(args[-3:-1], ["relate", "export"])
            for rel, text in notes.items():
                common.write(Path(args[-1]) / rel, text)
            return subprocess.CompletedProcess(args, code, "", "")
        return mock.patch.object(build.common, "run", run)

    def test_its_notes_come_an_edit_in_one_stays_and_a_failure_clears_nothing(self):
        real, there = common.run, Path.is_file
        with mock.patch.object(Path, "is_file", lambda p: p.as_posix().endswith("relate/cli.py") or there(p)):
            def built(code, notes):
                with self.run_as(code, notes) as fake:
                    build.common.run = lambda args, *a, **k: fake(args, *a, **k) if "relate" in args else real(args, *a, **k)
                    self.kit("build")
            built(0, {"mesh/a.md": "# a\n\none\n\ntwo\n\nthree\n", "mesh/b.md": "# b\n", "other.md": "no\n"})
            self.assertFalse((self.vault / "other.md").exists())
            self.edit("mesh/a.md", "one", "one, mine")
            built(1, {})
            self.assertTrue((self.vault / "mesh/b.md").is_file())
            built(0, {"mesh/a.md": "# a\n\none\n\ntwo\n\nthree, new\n"})
            self.assertEqual(self.text("mesh/a.md"), "# a\n\none, mine\n\ntwo\n\nthree, new\n")
            self.assertFalse((self.vault / "mesh/b.md").exists())


class Obsidian(Project):
    def settings(self, name):
        at = self.vault / ".obsidian" / name
        return json.loads(at.read_text(encoding="utf-8")) if at.is_file() else None

    def test_its_settings_come_once_and_only_while_the_vault_is_closed(self):
        self.vault.mkdir(parents=True)
        common.write(self.vault / ".obsidian/types.json", {"types": {"date": "date", "merged": "text"}})
        self.open = True
        self.assertIn("after it was closed", self.kit("build")[1])
        self.assertEqual((self.settings("types.json")["types"]["date"], self.settings("appearance.json")), ("date", None))
        self.open = False
        self.assertIn("nothing new", self.kit("build", "--if-changed")[1])       # no build for them alone
        self.assertNotIn("after it was closed", self.kit("status")[1])
        self.assertEqual(self.settings("types.json")["types"], {"date": "datetime", "merged": "text", "created": "datetime", "updated": "datetime"})
        self.assertEqual(self.settings("appearance.json"), {"enabledCssSnippets": ["wide-notes"]})
        common.write(self.vault / ".obsidian/appearance.json", {"enabledCssSnippets": []})     # turned off by the owner
        self.assertFalse(views.settings(self.vault))
        self.assertEqual(self.settings("appearance.json"), {"enabledCssSnippets": []})

    def test_a_settings_file_it_cannot_read_stays_as_it_is(self):
        for name in ("types.json", "appearance.json"):
            common.write(self.vault / ".obsidian" / name, "{ half")
        self.assertEqual(self.kit("build")[0], 0)
        self.assertEqual([self.text(f".obsidian/{n}") for n in ("types.json", "appearance.json")], ["{ half"] * 2)

    def test_open_names_the_way_when_obsidian_does_not_know_the_folder(self):
        self.assertIn("kit vault build", self.refused("open"))
        self.kit("build")
        with mock.patch.object(app, "vaults", lambda: {}):
            code, said = self.kit("open")
        self.assertEqual((code, "Open folder as vault" in said), (1, True))


class Lists(unittest.TestCase):
    def test_a_vault_is_open_by_obsidians_own_list_and_its_process(self):
        with tempfile.TemporaryDirectory() as folder:
            at, vault = Path(folder) / "obsidian.json", Path(folder) / "v"
            for text, runs, want in ((None, True, False), ({"vaults": {"a": {"path": str(vault), "open": True}}}, True, True),
                                     ({"vaults": {"a": {"path": str(vault), "open": True}}}, False, False),
                                     ({"vaults": {"a": {"path": str(vault)}}}, True, False), ("{ half", True, True)):
                with self.subTest(text=text, runs=runs), mock.patch.object(app, "config", lambda: at), mock.patch.object(app, "running", lambda: runs):
                    if text is not None:
                        common.write(at, text)
                    self.assertEqual(app.is_open(vault), want)


class Words(Project):
    def test_a_wrong_word_is_refused_with_the_right_ones(self):
        for args in (("built",), ("check",), ("status", "x"), ("open", "--later"), ("build", "--force")):
            with self.subTest(args):
                self.assertIn("kit vault build [--if-changed", self.refused(*args))
        self.assertEqual(self.kit("--help")[0], 0)
        self.assertEqual(self.kit("status"), (1, "vault: not built yet; kit vault build\n"))

    def test_later_comes_back_at_once(self):
        with mock.patch.object(common, "detach", return_value=1) as away:
            self.assertEqual(self.kit("build", "--later")[0], 0)
        self.assertEqual(away.call_args[0][0][-4:], ["vault", "build", "--if-changed", "--wait"])
