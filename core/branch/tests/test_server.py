"""A server that alone changes `main` (`ship` is `request`): `kit pull` takes in what it merged, squashed or rebased and keeps
what was merged here meanwhile; with the rule `merge` off `kit merge` records what the server took and commits nothing.
The server is a repository beside the project, so each merge there is git's own."""
import contextlib
import os
import shutil
import signal
import subprocess
import sys
import unittest
from unittest import mock

import common
import selftest
from branch import server, shared, state
from test_merge import Merging
from tick.rules import close
from view import now

LINES = "".join(f"{n}\n" for n in range(1, 30))
WAYS = "merge", "squash", "rebase"
KILLS = [  # where a `kit pull` dies: with a merge of ours beside the server's, the state of a change of refs, that ref; None: it writes files
    (False, "prepared", server.ORIGIN), (False, None, None), (False, "prepared", "ORIG_HEAD"), (False, "prepared", "refs/heads/main"),
    (False, "committed", "refs/heads/main"), (True, "prepared", server.JOIN), (True, None, None), (True, "committed", "refs/heads/main")]


def git(*args, cwd=None):
    return common.git(*args, cwd=cwd)


class Served(Merging):
    """A project with a server beside it."""

    def setUp(self):
        super().setUp()
        self.commit("lines", {"web/page.txt": LINES}, cwd=self.main)
        self.there = self.tree.parent / "server"
        git("clone", "-q", "-b", "main", self.tree, self.there)
        git("remote", "add", "origin", self.there)
        git("fetch", "-q", "origin")
        self.ship("request")
        self.mode("live")

    def ship(self, value):
        self.put("kit/owner.json", {"set": {"ship": {"value": value}}})

    def mode(self, merge):
        self.put("kit/state.json", {"acts": {}, "stopped": {}, "mode": {"all": "live", "merge": merge}})

    def page(self, old, new, tree) -> dict:
        text = (tree / "web/page.txt").read_text("utf-8")
        self.assertIn(f"\n{old}\n", text)
        return {"web/page.txt": text.replace(f"\n{old}\n", f"\n{new}\n")}

    def job(self, name, old, new, **more) -> str:
        return self.judged(name, {**self.page(old, new, self.main), f"{name}/x.txt": "x\n"}, **more)

    def colleague(self, old, new) -> str:
        return self.commit("a colleague's", self.page(old, new, self.there), cwd=self.there)

    def takes(self, name, how) -> str:
        """The server merges the pushed branch: its new `main`."""
        if how == "merge":
            git("merge", "-q", "--no-ff", "-m", f"Merge branch {name}", name, cwd=self.there)
        elif how == "squash":
            git("merge", "-q", "--squash", name, cwd=self.there)
            git("commit", "-q", "-m", f"{name}, squashed", cwd=self.there)
        else:
            git("switch", "-q", "-c", f"{name}-new", name, cwd=self.there)
            git("rebase", "-q", "main", cwd=self.there)
            git("switch", "-q", "main", cwd=self.there)
            git("merge", "-q", "--ff-only", f"{name}-new", cwd=self.there)
        return git("rev-parse", "HEAD", cwd=self.there)

    def line(self, n) -> str:
        return (self.main / "web/page.txt").read_text("utf-8").splitlines()[n - 1]

    def open_jobs(self) -> set:
        """The merges here that the server has not taken, as the page counts them."""
        some = set(git("rev-list", f"{state.main()['shipped']}..main").split())
        return {x["id"] for x in state.batches() if x["merged"] and x["merged"]["merge"] in some}

    def two(self, how="squash") -> None:
        """`a` was sent; before the server takes it, `b` goes into `main` here, on the very line that `a` changed."""
        self.job("a", "2", "two")
        self.merged("a")
        git("push", "-q", "origin", "main:ship-a")
        self.job("b", "two", "two and b")
        self.merged("b")
        self.colleague("20", "their 20")
        self.takes("ship-a", how)


class Server(Served):
    def test_two_jobs_open_when_the_server_takes_the_first(self):
        for how in WAYS:
            with self.subTest(how):
                self.setUp()
                self.two(how)
                self.colleague("28", "their 28")
                code, said = self.kit("pull")
                self.assertEqual((code, said.split()[0]), (0, "PULLED"), said)
                self.assertEqual([self.line(n) for n in (2, 20, 28)], ["two and b", "their 20", "their 28"])
                self.assertTrue(shared.in_main(git("rev-parse", "HEAD", cwd=self.there)))
                self.assertEqual((self.open_jobs(), state.main()["behind"]), ({"b"}, False))
                self.clean()
                tip = self.tip()
                self.assertEqual((self.kit("pull")[0], self.tip()), (0, tip))
                git("push", "-q", "origin", "main:ship-b")
                self.job("c", "two and b", "three")
                self.merged("c")
                self.takes("ship-b", how)
                code, said = self.kit("pull")
                self.assertEqual((code, self.line(2), self.open_jobs()), (0, "three", {"c"}), said)
                self.clean()

    def test_what_the_server_did_after_it_took_a_job_holds(self):
        """It took the job back, or a colleague went on in the same line."""
        for name, do, want in (("a revert", lambda: git("revert", "--no-edit", "HEAD", cwd=self.there), ("2", True)),
                               ("the same line", lambda: self.colleague("two", "two, better"), ("two, better", True))):
            for how in ("merge", "squash"):
                with self.subTest(name, how=how):
                    self.setUp()
                    self.job("a", "2", "two")
                    self.merged("a")
                    git("push", "-q", "origin", "main:ship-a")
                    self.job("b", "10", "ten")
                    self.merged("b")
                    if how == "merge" and name == "a revert":
                        self.takes("ship-a", how)
                        git("revert", "--no-edit", "-m", "1", "HEAD", cwd=self.there)
                    else:
                        self.takes("ship-a", how), do()
                    code, said = self.kit("pull")
                    self.assertEqual((code, (self.line(2), (self.main / "b/x.txt").exists()), self.line(10)), (0, want, "ten"), said)
                    self.assertEqual(self.open_jobs(), {"b"})

    def test_a_clash_with_the_server_is_a_batch_and_no_command_of_the_owners(self):
        self.two()
        self.colleague("two", "theirs")
        tip = self.tip()
        for _ in range(2):
            code, said = self.kit("pull")
            self.assertEqual((code, self.tip()), (1, tip), said)
            self.assertTrue("web/page.txt" in said and f"git merge {server.JOIN}" in said, said)
            self.assertTrue(state.main()["behind"])
            self.clean()
        git("worktree", "add", "-q", "-b", "join", self.wt / "join", "main")
        self.batch("join")
        done = common.run(["git", "merge", "-q", server.JOIN], 60, cwd=self.wt / "join")
        self.assertEqual(done.returncode, 1)
        head = self.commit("joined", {"web/page.txt": LINES.replace("\n2\n", "\ntheirs and b\n")}, cwd=self.wt / "join")
        self.put("join/report.md", "x"), self.put("join/ready.json", {"id": "join", "base": tip, "head": head, "round": 1, "needs_yes": [],
                                                                       "at": shared.now()})
        self.level("join"), self.gate(head), self.review("join", 1, "ready")
        was = shared.sha(server.JOIN)
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2030-01-01T00:00:00"}):  # the tick pulls once more: another commit there
            self.assertEqual(self.kit("pull")[0], 1)
        self.assertNotEqual(shared.sha(server.JOIN), was)
        self.merged("join")
        self.assertFalse(state.main()["behind"])
        self.assertEqual((self.kit("pull")[0], self.line(2), state.main()["behind"]), (0, "theirs and b", False))

    def test_nothing_comes_into_the_kits_own_folder(self):
        """Neither by a pull nor by a merge: git writes over ignored files and asks nobody."""
        for name, there in ((".vibecode/tools/kit/guard/a.js", True), (".VibeCode/new.js", True), (".vibecode", False), (".vibecode2/x.js", None)):
            with self.subTest(name):
                self.setUp()
                own = self.tree / ".vibecode/tools/kit/guard/a.js"
                if there:
                    common.write(own, "ours")
                before = self.tip()
                hides = self.tree / ".git/info/exclude"
                kept = hides.read_text("utf-8")
                common.write(hides, "")  # their git does not hide it
                ours = self.judged("a", {name: "theirs"})
                common.write(hides, kept)
                if there is None:
                    self.merged("a")
                    continue
                at = self.commit("a colleague's", {name: "theirs"}, cwd=self.there)
                for argv, by in (("pull",), at), (("merge", "a"), ours):
                    code, said = self.kit(*argv)
                    self.assertEqual((code, f"git holds {name}, which commit {by[:7]}" in said, self.tip()), (1, True, before), said)
                self.assertEqual(there and own.read_text("utf-8"), there and "ours")

    def test_pull_moves_main_or_says_why_not(self):
        def edit():
            (self.main / "web/page.txt").write_text("mine\n", "utf-8")

        def away():
            shutil.move(self.there, self.there.with_name("away"))
        for name, do, code, word in (("nothing merged here", lambda: 0, 0, "PULLED"), ("an open edit", edit, 3, "open edits"),
                                     ("offline, and nothing new is known", away, 3, "no answer"),
                                     ("offline, but fetched before", lambda: (git("fetch", "-q", "origin"), away()), 0, "PULLED"),
                                     ("not for this project", lambda: self.ship("hand"), 2, "not request"),
                                     ("no remote", lambda: git("remote", "remove", "origin"), 1, "not known")):
            with self.subTest(name):
                self.setUp()
                before, there = self.tip(), self.colleague("20", "their 20")
                do()
                got, said = self.kit("pull")
                self.assertEqual((got, word in said, self.tip()), (code, True, there if code == 0 else before), said)
                if name != "an open edit":
                    self.clean()

    def killed(self, state_, ref) -> list:
        """A real `kit pull`, dead with its git at that place: the locks it leaves."""
        self.put("slow", "")
        wait = f": > '{self.work.as_posix()}/landing'; {selftest.waits(self.work.as_posix() + '/slow')}"
        if ref:
            hook = self.tree / ".git/hooks/reference-transaction"
            common.write(hook, f"#!/bin/sh\nif [ \"$1\" = {state_} ] && grep -q ' {ref}$'; then\n{wait}\nfi\n")
            hook.chmod(0o755)
        else:
            common.write(self.tree / ".git/info/attributes", "web/* filter=slow\n")
            lock = (self.tree / ".git/worktrees/main/index.lock").as_posix()  # composing a merge runs the filter too
            git("config", "filter.slow.smudge", f"if [ -f '{lock}' ]; then {wait}; fi; cat")
        pull = f"import sys; sys.path.insert(0, {str(common.HERE)!r}); from branch import cli; cli.main(['pull'])"
        one = subprocess.Popen([sys.executable, "-I", "-X", "utf8", "-c", pull], cwd=self.tree, env={**os.environ, "KIT_TICK": "1"},
                               stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.until((self.work / "landing").exists)
        if common.WIN:
            common._kill_tree(one)
        else:  # each git has a group of its own
            rows, pids = [x.split() for x in common.run(["ps", "-axo", "pid=,ppid="], 10).stdout.splitlines()], [one.pid]
            for pid in pids:
                pids += [int(child) for child, parent in rows if int(parent) == pid]
            for pid in pids:
                with contextlib.suppress(ProcessLookupError):
                    os.kill(pid, signal.SIGKILL)
        one.wait(60)
        self.put("slow", None)
        return self.locks()

    def goes(self, *argv) -> tuple:
        """As the tick does it: asked again while another git of this machine may be the one that holds the lock."""
        for _ in range(12):
            code, said = self.kit(*argv)
            if code != 3 or "that may hold them still runs" not in said:
                break
        self.assertEqual(code, 0, said)
        return code, said

    def waits(self, *argv) -> str:
        code, said = self.kit(*argv)
        self.assertEqual(code, 3, said)
        return said

    def locks(self) -> list:
        return sorted(x.name for x in (self.tree / ".git").rglob("*.lock"))

    def test_a_pull_killed_at_any_place_stops_no_merge(self):
        """The next merge gets past it by itself, and so does the next pull. The server's newest commit speaks of a batch of the
        same name, as a colleague's kit writes it: that is no record of ours."""
        for beside, state_, ref in KILLS:
            with self.subTest(beside=beside, at=ref or "files", state=state_):
                self.doCleanups()
                self.setUp()
                if beside:
                    self.job("a", "2", "two")
                    self.merged("a")
                head = self.job("b", "10", "ten")
                self.commit("a new file", {"their/new.txt": "new\n"}, cwd=self.there)
                self.commit("Merge b: theirs\n\nKit-Batch: b", self.page("20", "their 20", self.there), cwd=self.there)
                git("branch", "new", cwd=self.there), git("tag", "v9", cwd=self.there)
                self.assertEqual(bool(self.killed(state_, ref)), state_ != "committed")
                self.goes("merge", "b")
                rec = self.record("b/merged.json")
                self.assertEqual((rec["head"], shared.in_main(rec["merge"])), (head, True))
                if ref == server.ORIGIN:  # any `git fetch` may hold that one: only its age tells
                    self.assertIn(self.UNLOCK + "refs/remotes/origin/main.lock", self.waits("pull"))
                    self.aged(600)
                code, said = self.goes("pull")
                self.assertEqual((code, self.line(10), self.line(20), (self.main / "their/new.txt").is_file(), self.locks(), state.main()["behind"]),
                                 (0, "ten", "their 20", True, [], False), said)
                self.clean()

    def test_a_lock_at_the_servers_main(self):
        """It may be of a `git fetch` that nobody sees: it stays for 10 minutes, or until the command that the pull prints."""
        self.job("b", "10", "ten")
        self.colleague("20", "their 20")
        lock = self.tree / ".git/refs/remotes/origin/main.lock"
        for by_hand in False, True:
            with self.subTest(by_hand=by_hand):
                common.write(lock, "")
                said = self.waits("pull").split("; fix: ")[0]
                self.mode("off")  # `kit merge` fetches then, and prints the reason alone
                off = self.waits("merge", "b")
                self.assertIn(self.UNLOCK + "refs/remotes/origin/main.lock", off)
                self.assertNotIn("manually", said + off)
                self.mode("live")
                self.aged(240)  # and one look: 9 minutes
                self.waits("pull")
                self.assertEqual((lock.exists(), self.line(20)), (True, "20" if not by_hand else "their 20"))
                if by_hand:
                    self.unlock(said)
                else:
                    self.aged(600)
                self.goes("pull")
                self.assertEqual((self.locks(), self.line(20)), ([], "their 20"))
                self.colleague("25", "their 25") if not by_hand else None

    def test_whose_whole_index_lock_it_is_after_a_cut_off_pull(self):
        """A pull brings many commits at once. The lock is its own when it holds the old index with all their files and nothing else;
        one of a commit whose message is open stays, also where the pull changes no file."""
        for name, more, empty in ("its own", False, False), ("of a commit", True, False), ("of a commit, no file", False, True):
            with self.subTest(name):
                self.doCleanups()
                self.setUp()
                self.job("b", "10", "ten")
                if empty:
                    git("commit", "-q", "--allow-empty", "-m", "nothing", cwd=self.there)
                else:
                    self.commit("a new file", {"their/new.txt": "new\n"}, cwd=self.there)
                    self.colleague("20", "their 20")
                new, lock = git("rev-parse", "main", cwd=self.there).strip(), self.tree / ".git/worktrees/main/index.lock"
                git("fetch", "-q", "origin")
                git("update-ref", "refs/kit/merging", new)
                env = {**os.environ, "GIT_INDEX_FILE": str(lock.with_name("made"))}
                subprocess.run(["git", "read-tree", new], cwd=self.main, env=env, check=True)
                if more:
                    subprocess.run(["git", "update-index", "--force-remove", "web/page.txt"], cwd=self.main, env=env, check=True)
                if not empty:
                    common.write(self.main / "their/new.txt", "new\n")
                lock.with_name("made").rename(lock)
                if name == "its own":
                    self.goes("merge", "b")
                    self.goes("pull")
                    self.assertEqual((self.locks(), self.line(10), self.line(20)), ([], "ten", "their 20"))
                else:
                    self.assertIn(self.UNLOCK, self.waits("merge", "b"))
                    self.assertTrue(lock.exists())

    def test_a_pull_fetches_main_alone(self):
        """So a kill can leave no other lock, and those that another git left at other refs of the server stop none."""
        def refs():
            return set(git("for-each-ref", "--format=%(refname)", "refs/remotes", "refs/tags").split())
        git("config", "fetch.prune", "true"), git("update-ref", "refs/remotes/origin/gone", "main")
        self.colleague("20", "their 20")
        git("branch", "new", cwd=self.there), git("tag", "v9", cwd=self.there)
        had, left = refs(), [self.tree / ".git/refs" / x for x in ("remotes/origin/new.lock", "tags/v9.lock")]
        for x in left:
            common.write(x, "")
        code, said = self.kit("pull")
        self.assertEqual((code, self.line(20), refs(), self.locks()), (0, "their 20", had, ["new.lock", "v9.lock"]), said)

    # --- the rule `merge` off: one request for each job

    def sent(self, how="squash", files=None, rules=None, push=True) -> str:
        """A judged job of two commits, taken by the server between two commits of a colleague: its head."""
        self.mode("off")
        if rules:
            self.commit("rules", {".gitattributes": rules}, cwd=self.main)
            git("push", "-q", "origin", "main:rules"), git("merge", "-q", "--ff-only", "rules", cwd=self.there), git("fetch", "-q", "origin")
        self.job("a", "2", "two", review=None)
        head = self.commit("two", files or {"tests/old.txt": None}, cwd=self.wt / "a")
        self.put("a/ready.json", {**self.record("a/ready.json"), "head": head})
        self.level(), self.gate(head), self.review("a", 1, "ready")
        if push:
            git("push", "-q", "origin", f"{self.at()}:refs/heads/a")
        self.colleague("20", "their 20")
        if how == "half":
            git("cherry-pick", "a~1", cwd=self.there)
        elif how:
            self.takes("a", how)
        self.colleague("28", "their 28")
        return head

    def test_a_request_that_is_in_is_closed_by_one_command(self):
        def tidied():
            git("worktree", "remove", self.wt / "a")
        for name, how, more, do in (*((how, how, {}, lambda: 0) for how in WAYS), ("its folder tidied up", "squash", {}, tidied),
                                    ("a union rule for a file nobody else changed", "squash", {"rules": "tests/* merge=union\n"}, lambda: 0)):
            with self.subTest(name):
                self.setUp()
                head = self.sent(how, **more)
                do()
                code, said = self.kit("merge", "a")
                there = git("rev-parse", "HEAD", cwd=self.there)
                self.assertEqual((code, "MERGED a" in said, self.tip()), (0, True, there), said)
                rec = self.record("a/merged.json")
                self.assertEqual((rec["by"], rec["head"], self.state()), ("hand", head, "merged"))
                self.assertEqual(self.kit("merge", "a")[0], 0)
                code, said = self.kit("drop", "a")
                self.assertEqual((code, self.state(), shared.sha("refs/heads/a"), self.tip()), (0, "closed", None, there), said)
                self.assertFalse(state.unmerged())
                self.clean()

    def test_what_the_server_lacks_is_named_and_never_committed_here(self):
        back = lambda: git("revert", "--no-edit", "HEAD~1", cwd=self.there)

        def more():
            head = self.commit("three", {"a/z.txt": "z"}, cwd=self.wt / "a")
            self.put("a/ready.json", {**self.record("a/ready.json"), "head": head})
            self.level(), self.gate(head), self.review("a", 2, "ready")
        ours = {"rules": "web/page.txt merge=ours\n", "files": {"a/x.txt": None}}
        for name, how, args, do, words in (
                ("not sent yet", "", {"push": False}, lambda: 0, ("a/x.txt", "git push origin HEAD:refs/heads/a")),
                ("sent, not merged", "", {}, lambda: 0, ("a/x.txt", "the owner merges its request")),
                ("a file left out", "half", {}, lambda: 0, ("lacks tests/old.txt of", "the owner merges its request")),
                ("taken back there", "squash", {}, back, ("a/x.txt", "a new one if that is closed")),
                ("one more commit since", "squash", {}, more, ("lacks a/z.txt of", "git push origin HEAD:refs/heads/a")),
                ("one more, after a merge commit", "merge", {}, more, ("lacks a/z.txt of", "git push origin HEAD:refs/heads/a")),
                ("a rule that keeps main's side", "", ours, lambda: git("config", "merge.ours.driver", "true"), ("nothing of a", "--keep-branch")),
                ("two commits that change nothing together", "", {"files": {"a/x.txt": None, "web/page.txt": LINES}}, lambda: 0, ("nothing of a", "--keep-branch")),
                ("a colleague on the same line", "", {}, lambda: self.colleague("2", "mine"), ("same lines in web/page.txt", "git merge main"))):
            with self.subTest(name):
                self.setUp()
                self.sent(how, **args)
                do()
                code, said = self.kit("merge", "a")
                self.assertEqual((code, [x for x in words if x.replace("HEAD", self.at()[:12]) not in said]), (1, []), said)
                self.assertEqual((self.tip(), self.state() != "merged"), (git("rev-parse", "HEAD", cwd=self.there), True))
                self.assertFalse((self.work / "a/merged.json").exists())
                self.assertTrue((self.wt / "a/.git").is_file())
        with self.assertRaises(common.Refused):  # a git that cannot look is no "the server has all of it"
            server.has_all("0" * 40)

    def test_what_was_taken_out_stays_out_where_the_kit_did_not_merge(self):
        """The record of such a merge names a commit that holds more than the job: a colleague's, or what went in beside it by hand."""
        def out(cwd):
            self.commit("the harm goes out", {"pay.py": "right\n"}, cwd=cwd)
        for name in "a squash on the server, then a colleague's commit", "a merge by hand with more in it":
            with self.subTest(name):
                self.setUp()
                for text in "right\n", "wrong\n":
                    self.commit(text, {"pay.py": text}, cwd=self.main)
                git("push", "-q", "origin", "main:up"), git("merge", "-q", "--ff-only", "up", cwd=self.there), git("fetch", "-q", "origin")
                if "server" in name:
                    self.mode("off")
                    self.job("a", "2", "two")
                    git("push", "-q", "origin", f"{self.at()}:refs/heads/a")
                    self.takes("a", "squash"), out(self.there)
                else:
                    self.ship("hand")
                    self.job("a", "2", "two")
                    git("merge", "-q", "--no-ff", "--no-commit", self.at(), cwd=self.main), out(self.main)
                code, said = self.kit("merge", "a")
                self.assertEqual(code, 0, said)
                rec = self.record("a/merged.json")
                self.mode("live")
                files = git("diff", "--name-only", "--no-renames", f"{rec['merge']}^1", rec["merge"]).split()
                self.assertEqual((rec["by"], "pay.py" in files), ("hand", True))
                old = lambda x: shared.git("show", f"{rec['merge']}^1:{x}")
                self.judged("back", {x: None if old(x).returncode else old(x).stdout for x in files}, review=None)
                code, said = self.kit("merge", "back", "--unreviewed", "it does harm")
                self.assertEqual((code, "only the owner lets it in" in said, git("show", "main:pay.py")), (1, True, "right"), said)

    def test_a_line_to_push_by_hand_says_first_where_a_secret_may_stand(self):
        """`kit send` looks for one by itself. Where the owner pushes, they got the line and no word of it."""
        def lines(head):
            job = {"id": "a", "title": "a", "mark": "1", "state": "mergeable", "branch": "a", "ready": {"head": head}}
            jobs = type("Jobs", (list,), {"main": {"shipped": "x", "red": None}})([job])
            return {"the page": now.send_it(job), "the tick": close._ready(jobs)[0]["what"]}
        key = "gh" + "p_" + "b2" * 36
        for name, files, says in (("a key in a line", {"a/new.js": f"let a = '{key}'\n"}, "may stand in a/new.js ("), ("a file with such a name", {"prod.env": "X=1\n"}, "may stand in prod.env ("),
                                  ("a clean job", {"a/z.txt": "z\n"}, None)):
            self.setUp()
            head = self.sent("", files=files, push=False)
            for where, text in {"the refusal": self.kit("merge", "a")[1], **lines(head)}.items():
                with self.subTest(name, where=where):
                    before, line, _ = text.partition(f"git push origin {head[:12]}:refs/heads/a")
                    self.assertTrue(line, text)
                    self.assertEqual(("LOOK FIRST" in before, (says or "") in before, key in text), (bool(says), True, False), text)
        here = self.tree.parent / "new project"  # its first commit, where a setting keeps that one out of git's log
        common.run(["git", "init", "-q", "-b", "main", here], 60)
        git("config", "log.showRoot", "false", cwd=here)
        first = self.commit("first", {"prod.env": "X=1\n", "a.js": f"let a = '{key}'\n"}, cwd=here)
        with self.subTest("the first commit"), mock.patch.object(common, "main_checkout", return_value=here):
            said = server.look_first(first)
            self.assertEqual(("prod.env (" in said, "a.js (" in said, key in said), (True, True, False), said)
        for where, text in lines("0" * 40).items():
            with self.subTest("git gives no answer", where=where):
                self.assertIn("could not be read here", text.partition("git push origin ")[0])

    def test_a_branch_goes_only_while_main_holds_what_was_taken(self):
        def put_back():
            git("update-ref", "refs/heads/main", "main~3")
            git("reset", "-q", "--hard", cwd=self.main)
        for name, by, do, code in (("one more commit since", "hand", lambda: self.commit("three", {"a/z.txt": "z"}, cwd=self.wt / "a"), 1),
                                   ("the kit's own merge, thrown away since", "kit", put_back, 1), ("main put back since", "hand", put_back, 1),
                                   ("none of these", "hand", lambda: 0, 0)):
            with self.subTest(name):
                self.setUp()
                self.sent()
                self.assertEqual(self.kit("merge", "a")[0], 0)
                self.put("a/merged.json", {**self.record("a/merged.json"), "by": by})
                do()
                got, said = self.kit("drop", "a")
                self.assertEqual((got, "has commits that main does not" in said, (self.wt / "a").exists()), (code, bool(code), bool(code)), said)

    # --- without `request` nothing of this happens

    def test_without_request_the_kit_merges_by_itself_as_ever(self):
        for ship, merge, how in (("hand", "off", "squash"), ("hand", "live", "merge"), ("auto", "off", "merge"), ("auto", "live", "squash")):
            with self.subTest(ship=ship, merge=merge, how=how):
                self.setUp()
                self.sent(how)
                self.ship(ship), self.mode(merge)
                git("fetch", "-q", "origin"), git("merge", "-q", "--ff-only", "origin/main", cwd=self.main)
                head = self.commit("three", {"a/z.txt": "z"}, cwd=self.wt / "a")
                self.put("a/ready.json", {**self.record("a/ready.json"), "head": head, "base": git("merge-base", "main", head)})
                self.level(), self.gate(head), self.review("a", 2, "ready")
                self.colleague("5", "five")
                there, main = shared.sha(server.ORIGIN), self.tip()
                self.assertEqual(self.merged("a")["by"], "kit")
                self.assertEqual((git("rev-parse", "main~1"), shared.sha(server.ORIGIN), state.main()["behind"]), (main, there, False))
                self.assertFalse(shared.sha(server.JOIN))


if __name__ == "__main__":
    unittest.main()
