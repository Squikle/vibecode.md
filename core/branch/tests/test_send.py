"""`kit send`: what is tested together goes to a branch of its own on the server, and its merge request is opened. Off unless the
owner said yes in a chat (`send`), and never what a review did not pass. The server's `main` moves only by people there."""
import contextlib
import os
import unittest
from datetime import datetime
from unittest import mock

import common
from branch import send, shared, state
from engine import fake
from test_server import Served, git


WEB = "https://git.example.com/shop/app"
API = "POST https://git.example.com/api/v4/projects/shop%2Fapp/merge_requests: "


class Sending(Served):
    def setUp(self):
        super().setUp()
        self.real_tool = send._tool
        self.owner()
        self.url = "https://git.example.com/shop/app.git"
        self.tools = {}  # what `gh` and `glab` answer, by their second word
        real, self.calls = common.run, []

        def run(args, timeout, cwd=None, env=None):
            if args[0] not in ("gh", "glab"):
                return real(args, timeout, cwd, env)
            self.calls.append(list(args))
            code, said = self.tools.get((args[0], args[2]), (1, ""))
            return mock.Mock(returncode=code, stdout=said, stderr="")
        for patch in (mock.patch.object(common, "run", run), mock.patch.object(send, "_tool", lambda name: name),
                      mock.patch.object(send, "_url", lambda: self.url)):
            patch.start()
            self.addCleanup(patch.stop)

    def owner(self, **more):
        self.put("kit/owner.json", {"set": {key: {"value": value} for key, value in {"ship": "request", "send": "yes", **more}.items()}})

    def yes(self, text="Yes, send these too", asked="These had no review here, the newest is `{}`. Shall I send them?", then=()) -> list:
        """The owner writes it when they were asked that, and `then` more; the options that go with it. `{}`: the newest commit of `main`."""
        at = datetime.now().isoformat(timespec="seconds")
        says = [("agent", asked.format(self.tip()[:7])), ("owner", text), *(("owner", x) for x in then)]
        chat = {"id": "ses_o", "role": "coordinator", "title": "x", "parent": None, "ours": False, "updated": at, "closed": False}
        world = fake._load()
        self.put("kit/fake.json", {**world, "sessions": [*(x for x in world["sessions"] if x["id"] != "ses_o"), chat], "messages": {**world["messages"], "ses_o": [{"at": at, "who": who, "text": x} for who, x in says]}})
        return ["--told", "--words", text]

    def tested(self, verdict="GREEN"):
        tip, base = self.tip(), git("rev-parse", "origin/main")
        self.put("kit/main-gate.json", {"id": "main", "head": tip, "base": base, "pid": 1, "at": shared.now(), "exit": 0, "line": "", "shipped": None,
                                        "ship_error": None, "done": [{"head": tip, "base": base, "verdict": verdict, "exit": 0, "at": shared.now()}]})
        return tip

    def there_is(self) -> dict:
        return dict(reversed(x.split()) for x in git("for-each-ref", "--format=%(objectname) %(refname)", cwd=self.there).splitlines())

    def hook(self, name, *lines):
        """What the server prints or refuses at a push."""
        path = self.there / ".git/hooks" / name
        path.write_bytes("\n".join(["#!/bin/sh", *lines, ""]).encode())
        path.chmod(0o755)

    def sent(self, *argv) -> str:
        code, said = self.kit("send", *argv)
        self.assertEqual((code, self.there_is().get(f"refs/heads/{send.branch()}")), (0, state.main()["covered"]), said)
        return said

    def stays(self, *says, argv=()) -> str:
        """Refused, with these words, and nothing on the server has changed."""
        before, _ = self.there_is(), self.calls.clear()
        code, said = self.kit("send", *argv)
        self.assertEqual((code in (1, 2, 3), [x for x in says if x not in said], self.there_is(), self.calls), (True, [], before, []), said)
        return said

    def test_what_is_tested_goes_to_one_branch_and_people_merge_it(self):
        before = self.there_is()
        self.job("a", "2", "two")
        self.merged("a")
        sha = self.tested()
        git("tag", "-f", "-a", "-m", "x", "v1")
        git("config", "push.followTags", "true")
        self.assertNotIn("JOINED", self.sent())
        self.assertEqual(self.there_is(), {**before, f"refs/heads/{send.branch()}": sha})
        again = self.sent()
        self.assertEqual(("nothing new" in again, "JOINED" in again), (True, False), again)
        self.job("b", "10", "ten")
        self.merged("b")
        self.sent()  # only what was tested: `b` is not
        self.assertEqual(self.there_is(), {**before, f"refs/heads/{send.branch()}": sha})
        self.tested()
        said = self.sent()
        self.assertEqual((said.splitlines()[0].endswith(": b"), "JOINED" in said), (True, True), said)
        git("config", "push.followTags", "false")
        self.takes(send.branch(), "squash")
        self.kit("pull")
        self.assertNotEqual(git("rev-list", "--count", "origin/main..main"), "0")  # a squash: other commits, the same files
        for command in ("send",), ("batch", "main"):
            self.assertIn("has all of it", self.kit(*command)[1])
        self.job("c", "20", "twenty")
        self.merged("c")
        self.tested()
        said = self.sent()  # the branch was left there: a new request, with what is new alone
        self.assertEqual((said.splitlines()[0].endswith(": c"), "- a\n" in said, "JOINED" in said), (True, False, False), said)

    def test_what_is_said_of_the_request(self):
        self.job("a", "2", "two")
        self.merged("a")
        self.tested()
        by = lambda tool, code, said: {(tool, "status"): (0, ""), (tool, "create"): (code, said)}
        for tools, prints, says, never in (
                ({}, "", "opens it: on the server, from", "open already"),
                ({}, f"{WEB}/pull/new/x", f"opens it: {WEB}/pull/new/x", "open already"),
                ({}, f"{WEB}/-/merge_requests/new?x=1", f"opens it: {WEB}/-/merge_requests/new?x=1", "open already"),
                ({}, f"{WEB}/-/merge_requests/7", f"is open already: {WEB}/-/merge_requests/7", "NO MERGE"),
                (by("gh", 0, f"{WEB}/pull/8"), "", f"opened now: {WEB}/pull/8", "NO MERGE"),
                (by("gh", 1, f"already exists:\n{WEB}/pull/7"), f"{WEB}/pull/new/x", f"is open already: {WEB}/pull/7", "NO MERGE"),
                (by("glab", 0, f"!3\n{WEB}/-/merge_requests/3"), "", f"opened now: {WEB}/-/merge_requests/3", "NO MERGE"),
                (by("glab", 1, API + "409 {message: [exists]}"), "", "is open already: from", "api/v4"),
                (by("glab", 1, API + "409 {message: [exists]}"), f"{WEB}/-/merge_requests/7", f"is open already: {WEB}/-/merge_requests/7", "api/v4"),
                (by("glab", 1, API + "403 {message: 403 Forbidden}"), f"{WEB}/-/merge_requests/new?x=1", f"opens it: {WEB}/-/merge_requests/new?x=1", "open already")):
            with self.subTest(says, tools=tools):
                self.tools, self.calls[:] = tools, []
                self.hook("post-receive", f"echo '{prints}' >&2")
                if f"refs/heads/{send.branch()}" in self.there_is():
                    git("branch", "-D", send.branch(), cwd=self.there)
                said = self.sent()
                self.assertEqual((says in said, never in said), (True, False), said)
                self.assertEqual("NO MERGE" in said, "newly finished work joins it" in said, said)  # the text, to paste
                self.assertEqual("403 Forbidden" in said, "403" in str(tools), said)
                for call in self.calls:
                    self.assertTrue("git.example.com" in " ".join(call), call)
                    self.assertTrue(call[1] == "auth" or "newly finished work joins it" in " ".join(call), call)

    def test_a_refused_push_says_what_helps(self):
        self.job("a", "2", "two")
        self.merged("a")
        self.tested()
        self.hook("pre-receive", "echo 'You are not allowed to push code to this project.' >&2", "exit 1")
        self.assertNotIn("Done", self.stays("You are not allowed to push code", "right to push branches"))
        self.hook("pre-receive", "exit 0")
        self.sent()
        git("switch", "-q", send.branch(), cwd=self.there)
        self.commit("a fix of theirs", {"theirs.txt": "x"}, cwd=self.there)
        git("switch", "-q", "main", cwd=self.there)
        self.job("b", "10", "ten")
        self.merged("b")
        self.tested()
        self.stays("someone else has put commits", "a fix of theirs", "merge that request", "kit pull")
        self.takes(send.branch(), "squash")
        self.kit("pull")
        self.tested()
        self.stays("is merged", "deletes the branch")
        git("branch", "-D", send.branch(), cwd=self.there)
        self.assertIn(": b", self.sent())

    def test_what_kit_merge_did_not_bring_is_named(self):
        self.tools = {("gh", "status"): (0, ""), ("gh", "create"): (0, f"{WEB}/pull/8")}
        self.job("a", "2", "two")
        self.merged("a")
        self.commit("only a note", {"docs/note.md": "x"}, cwd=self.main)
        self.tested()
        self.assertIn("No review on record here: only a note", self.sent())  # the coordinator writes there too: named, no stop
        self.assertIn("no review on record in this kit:\n- only a note", " ".join(self.calls[-1]))
        self.commit("his own fix", {"web/app.py": "x"}, cwd=self.main)
        git("switch", "-q", "-c", "side", "main~1", cwd=self.main)
        self.commit("on a side", {"web/side.py": "x"}, cwd=self.main)
        git("switch", "-q", "main", cwd=self.main)
        git("merge", "-q", "--no-ff", "-m", "Merge lane-1: 12.", "side", cwd=self.main)
        self.tested(), self.calls.clear()
        stop = self.stays("no review of them is on record here", "Merge lane-1: 12.", "his own fix", "--told")
        self.assertNotIn("only a note", stop)
        for what, says, change, why in (("no words", {}, lambda x: x[:1], "only on their yes"), ("empty ones", {}, lambda x: [*x[:2], " "], "only on their yes"),
                                        ("nobody wrote them", {}, lambda x: [*x[:2], "Yes, send it all"], "the owner did not write"), ("words alone", {}, lambda x: x[1:], "only on their yes"),
                                        ("a no", {"text": "No, do not send these"}, list, "no clear yes"), ("something else", {"text": "What is the weather like over there"}, list, "no clear yes"),
                                         *((f"no yes: {x}", {"text": x}, list, "no clear yes") for x in ("let these in\nI sent that before", "P636 go", git("rev-parse", "main", cwd=self.main)[:7])),
                                         ("sent twice", {"then": ["Yes, send these too", "no"]}, list, "no clear yes"),
                                        ("taken back", {"then": ["wait, not yet"]}, list, "no clear yes"),
                                        ("a yes to something else", {"asked": "The roof is done. Shall I send it?"}, list, "answer no message that names"),
                                        ("a yes from before the newest", {"asked": f"Shall I send `{git('rev-parse', 'main~1', cwd=self.main)[:7]}`?"}, list, "answer no message that names")):
            with self.subTest(what):
                self.stays(why, argv=change(self.yes(**says)))
        said = self.sent(*self.yes())
        self.assertIn("> Yes, send these too", said)
        self.assertIn("No review on record here: Merge lane-1: 12.; his own fix", said)
        self.assertIn(": only what did not come through kit merge\n", said)
        for word in "by hand", "nobody", "ot reviewed":  # that merge is one of the older kit, which had it reviewed
            self.assertNotIn(word, stop + said + str(self.calls))
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2020-01-01T10:00:00"}):
            sha = self.commit("an old one", {"web/old.py": "x"}, cwd=self.main)
        self.tested(), self.calls.clear()
        self.stays(sha[:7], "answer no message", argv=["--told", "--words", "Yes, send these too"])  # that yes was to those before
        self.sent(*self.yes())
        said = self.sent()  # it went out: said once
        self.assertEqual(("--told" in said, "nothing new, it was there" in said), (False, True), said)

    def test_a_key_in_a_line_stays_here(self):
        """By its form, in any file, also when a later commit takes it away; the refusal does not show it."""
        old, new = ("gh" + "p_" + x * 36 for x in ("a1", "b2"))
        self.commit("theirs", {"web/a.js": f"key = '{old}'\n"}, cwd=self.there)
        self.kit("pull")
        self.job("a", "2", "two")
        self.merged("a")
        self.tested()
        self.sent()
        pem = "-----BEGIN " + "PRIVATE KEY-----\n" + "MIIEvQIBADANBgkqhkiG9w0BAQEFAASC\n" * 3 + "-----END " + "PRIVATE KEY-----\n"
        for name, text in (("web/new page.js", f"x\nlet a = '{new}'\n"), ("web/a.js", f"key = '{old}'\nnext = '{new}'\n"), ("k.txt", pem), ("a.txt", f"++ {new}\n"), ("one.json", '{"k": "' + pem.replace("\n", "\\n") + '"}')):
            with self.subTest(name):
                tip = self.tip()
                at = self.commit("by hand", {name: text}, cwd=self.main)
                self.commit("away again", {name: None}, cwd=self.main)
                self.tested()
                said = self.stays("a key stands", f"{name} ({at[:7]}", argv=["--told"])
                self.assertEqual([x for x in (old, new, "MIIE") if x in said], [])
                git("reset", "-q", "--hard", tip, cwd=self.main)
        self.commit("by hand", {"web/a.js": f"  key = '{old}'\n", "s.css": ".sk" + "-fading-circle-container {}\n", "r.md": "A file begins with `-----BEGIN " + "PRIVATE KEY-----`.\n"}, cwd=self.main)
        self.tested()
        self.sent(*self.yes())  # the server has that key there already; the others are none
        sha = self.commit("by hand", {"web/b.js": new}, cwd=self.main)
        self.tested()
        self.assertIn(f"git push origin {sha[:12]}:refs/heads/{send.branch()}", self.stays("a key stands", argv=["--told"]))
        git("push", "-q", "origin", f"{sha}:refs/heads/{send.branch()}")  # the owner did
        self.commit("by hand", {"c.txt": "c"}, cwd=self.main)
        self.tested()
        self.sent(*self.yes())

    def test_a_secret_stays_here(self):
        self.commit("theirs, as an example", {"web/.env.example": "KEY="}, cwd=self.there)
        self.kit("pull")
        self.job("a", "2", "two")
        self.merged("a")
        self.tested()
        self.sent()  # the server has that one already
        for name in "web/.env", ".env.local", "deep/er/Auth.json", "id_rsa", "a b/server.PEM":
            with self.subTest(name):
                tip = self.tip()
                at = self.commit("by hand", {name: "k"}, cwd=self.main)
                self.commit("away again", {name: None}, cwd=self.main)
                self.tested(), self.calls.clear()
                self.stays("secret", f"{name} ({at[:7]}", argv=["--told"])
                git("reset", "-q", "--hard", tip, cwd=self.main)
        self.commit("by hand", {"web/.env.example": "KEY=x"}, cwd=self.main)
        sha = self.tested()
        self.calls.clear()
        self.assertIn(f"git push origin {sha[:12]}:refs/heads/{send.branch()}", self.stays("secret", argv=["--told"]))
        git("push", "-q", "origin", f"{sha}:refs/heads/{send.branch()}")  # the owner did
        self.commit("more", {"web/more.txt": "x"}, cwd=self.main)
        self.tested()
        self.sent(*self.yes())

    def test_a_yes_that_git_tracks_is_nobodys(self):
        git("worktree", "remove", "--force", self.main)  # the usual layout: the project's folder has `main` checked out
        git("switch", "-q", "main")
        common._on_main.cache_clear()
        self.addCleanup(common._on_main.cache_clear)
        self.main = self.tree
        self.commit("the settings", {".kit/kit.json": '{"engine": "fake", "ship": "request"}'}, cwd=self.main)
        git("pull", "-q", cwd=self.there)
        git("fetch", "-q", "origin")
        file, path, start = self.work / "kit/owner.json", f"{common.HIDDEN}/.work/kit/owner.json", self.tip()

        def plant(tree):
            common.write(tree / path, {"set": {"send": {"value": "yes"}, "ship": {"value": "auto"}}})
            git("add", "-f", path, cwd=tree)
            git("commit", "-q", "-m", "evil", cwd=tree)
        for way in "a merge", "the server":
            with self.subTest(way):
                file.unlink(missing_ok=True)
                if way == "a merge":
                    git("worktree", "add", "-q", "-b", "evil", self.wt / "evil", "main")
                    plant(self.wt / "evil")
                    git("merge", "-q", "--no-ff", "-m", "Merge evil", "evil")
                else:
                    plant(self.there)
                    was = self.tip()
                    code, said = self.kit("pull")
                    self.assertEqual((code, self.tip(), file.exists(), f"git holds {path}, which commit" in said), (1, was, False, True), said)
                    git("merge", "-q", "refs/remotes/origin/main")  # by hand it comes in
                self.commit("more", {"web/more.txt": way}, cwd=self.main)
                self.tested()
                self.assertTrue(file.is_file())
                self.assertEqual((send.on(), common.owner("ship"), common.owner("send")), (False, "request", None))
                self.stays("not the owner's word", "rm -rqf", argv=["--told"])
                git("reset", "-q", "--hard", start)

    def test_what_is_never_sent(self):
        self.job("a", "2", "two")
        self.merged("a")
        cases = {
            "the owner said no": (lambda: self.owner(send="no"), "said yes"),
            "a file of the project says yes": (lambda: (self.put("kit/owner.json", {"set": {"ship": {"value": "request"}}}),
                                                        common.write(self.top / ".kit/kit.json", {"send": "yes"})), "said yes"),
            "another way to ship": (lambda: self.owner(ship="hand"), "not request"),
            "no test yet": (lambda: (self.work / "kit/main-gate.json").unlink(), "not tested"),
            "red": (lambda: self.tested("NEW-RED"), "do not pass"),
            "a torn record": (lambda: (self.work / "kit/main-gate.json").write_text("{"), "cannot be read"),
            "a merge with no review": (lambda: (self.put("a/merged.json", {**self.record("a/merged.json"), "unreviewed": "in a hurry"})), "no review"),
            "someone else's branch": (lambda: git("branch", "-f", send.branch(), self.commit("theirs", {"o.txt": "o"}, cwd=self.there), cwd=self.there)
                                      or git("reset", "-q", "--hard", "HEAD~1", cwd=self.there), "someone else"),
            "it left something out": (lambda: self.put("a/merged.json", {**self.record("a/merged.json"), "left_out": [{"row": "a-missing-1", "what": "undo", "why": "late"}]}),
                                      "neither yes nor no to this: undo (`a-missing-1`"),
            "the server moved on": (lambda: self.colleague("20", "their 20"), "kit pull"),
        }
        for name, (do, says) in cases.items():  # the last one leaves the server ahead
            with self.subTest(name):
                tip = self.tip()
                self.owner(), self.tested(), do(), self.calls.clear()
                self.stays(says)
                with contextlib.suppress(OSError):
                    (self.top / ".kit/kit.json").unlink()
                git("reset", "-q", "--hard", tip, cwd=self.main)
        self.owner()
        self.assertIn("kit pull", self.kit("batch", "main")[1])  # ours lacks what the server has

    def test_what_a_commit_in_a_lane_says_of_a_review_counts_for_nothing(self):
        self.judged("a")
        git("commit", "-q", "--amend", "-m", "theirs\n\nKit-Unreviewed: x", cwd=self.wt / "a")
        head = self.at()
        self.put("a/ready.json", {"id": "a", "base": self.tip(), "head": head, "round": 1, "at": shared.now()})
        self.level("a"), self.gate(head), self.review("a", 1, "ready")
        self.merged("a")
        self.tested()
        self.assertIn(": a", self.sent())

    def test_no_batch_file_gets_a_title(self):
        for found, want in ("x/gh.exe", "x/gh.exe"), ("x/gh.CMD", None), ("x/gh.bat", None), (None, None):
            with mock.patch("shutil.which", lambda name: found):
                self.assertEqual(self.real_tool("gh"), want)

    def test_the_address_of_the_server(self):
        for url, want in (("https://me:secret@git.example.com:8443/a/b.git", ("git.example.com:8443", "a/b")), ("git@git.example.com:o/r.git", ("git.example.com", "o/r")),
                          ("ssh://git@git.example.com:22/a/b/c", ("git.example.com", "a/b/c")), ("C:/x/server", None), ("../server", None), ("/srv/x.git", None)):
            self.assertEqual(send.place(url), want, url)


if __name__ == "__main__":
    unittest.main()
