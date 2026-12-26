"""`branch/asked.py` behind the real guard: "push it" in the owner's own chat is enough for one plain push of what is tested and reviewed,
and for nothing else. The server is a repository beside the project; the command runs as the shell would get it."""
import json
import shutil
import subprocess
import time
import unittest
from pathlib import Path
from unittest import mock

import common
from branch import asked, shared
from engine import fake
from engine import said as quotes
from test_server import Served, git

GUARD = common.HERE / "guard"
NODE = shutil.which("node")
# a call of the shell tool, as OpenCode hands it to the plugin: what runs then, or why not
RUN = """const [at, root, roles, calls, hook] = process.argv.slice(2), said = [], hooks = []
const chats = { ses_owner: { id: "ses_owner" }, ses_other: { id: "ses_other" }, ses_child: { id: "ses_child", parentID: "ses_owner" } }
for (const [name, more] of [["outside", {}], ["git-guard", { begin: () => "" }], ["outside", {}]])  // whichever OpenCode asks first
  await (await import(`${at}/${name}.js`)).plugin({ root, roles, kit: "", ...more }).setup({ location: { directory: root },
    tool: { hook: (when, act) => { if (when === "execute.before") hooks.push(act) } }, session: { get: async ({ sessionID }) => ({ data: chats[sessionID] }) } })
if (hook) (await import(`${at}/main_hook.mjs`)).install(hook)
for (const [agent, sessionID, command, workdir] of JSON.parse(calls)) {
  const e = { tool: "shell", agent, sessionID, input: { command, ...(workdir ? { workdir } : {}) } }
  try { for (const act of hooks) await act(e); said.push({ runs: e.input.command }) } catch (x) { said.push({ why: x.message }) }
}
console.log(JSON.stringify(said))"""


@unittest.skipIf(NODE is None, "no node")
class Asked(Served):
    def setUp(self):
        super().setUp()
        self.ship("hand")
        git("config", "receive.denyCurrentBranch", "ignore", cwd=self.there)
        self.words = 0
        self.runner = self.work / "run.mjs"
        common.write(self.runner, RUN)

    def says(self, *texts, chat="ses_owner", question="", days=0, commands=None, later=None):
        """What the owner wrote in that chat, the newest last; a pair is what they picked, and the question. `later`: seconds from now, else so many that all is there already, and each time some more:
        the same word in the same second is one word."""
        if later is None:
            self.words += len(texts)
            later = 600 + self.words
        texts = [x if isinstance(x, tuple) else (x, question) for x in texts]
        common.write(self.work / "kit/fake.json", {**fake.EMPTY, "sessions": [{"id": chat, "ours": False, "parent": None}], "messages": {chat: [
            {"at": (fake.datetime.datetime.now() - fake.datetime.timedelta(days=days, seconds=len(texts) - n - later)).isoformat(timespec="seconds"),
             "who": "owner", "text": x, "question": q} for n, (x, q) in enumerate(texts)]}, "commands": commands or {}})

    def tested(self, sha=None, verdict="GREEN") -> str:
        tip, base = sha or self.tip(), git("rev-parse", "origin/main")
        self.put("kit/main-gate.json", {"id": "main", "head": tip, "base": base, "pid": 1, "at": shared.now(), "exit": 0, "line": "", "shipped": None,
                                        "ship_error": None, "done": [{"head": tip, "base": base, "verdict": verdict, "exit": 0, "at": shared.now()}]})
        return tip

    def there_is(self) -> dict:
        return dict(reversed(x.split()) for x in git("for-each-ref", "--format=%(objectname) %(refname)", cwd=self.there).splitlines())

    def call(self, command, agent="coordinator", chat="ses_owner", workdir=None, hook="") -> dict:
        done = subprocess.run([NODE, self.runner, GUARD.as_uri(), self.top, common.HERE / "roles/roles.json",
                               json.dumps([[agent, chat, command, str(workdir) if workdir else None]]), hook], capture_output=True, encoding="utf-8", timeout=300, cwd=self.top)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)[0]

    def goes(self, command, to, sha, **more) -> None:
        before, said = self.there_is(), self.call(command, **more)
        self.assertIn("runs", said, said)
        done = self.paste(said["runs"])
        self.assertEqual((done.returncode, self.there_is()), (0, {**before, f"refs/heads/{to}": sha}), done.stderr)

    def stays(self, command, *words, **more) -> None:
        before, said = self.there_is(), self.call(command, **more)
        self.assertIn("why", said, said)
        self.assertEqual(([x for x in words if x not in said["why"]], self.there_is()), ([], before), said)

    def ready(self) -> str:
        self.job("a", "2", "two")
        self.merged("a")
        return self.tested()

    def test_push_it_is_enough(self):
        sha = self.ready()
        git("tag", "-a", "-m", "x", "v1")
        git("config", "push.followTags", "true")
        self.says("push it")
        self.goes("git push origin main", "main", sha, workdir=self.main, hook=str(self.main))  # with the kit's hooks on it, as each project has
        self.assertTrue((self.tree / ".git/hooks/pre-push").is_file())
        self.says("push it")
        self.stays("git push origin main", "already", workdir=self.main)
        self.job("b", "10", "ten")
        self.merged("b")
        sha = self.tested()
        self.says("push it", "ok, push kit-b.")
        self.goes(f'git -C "{self.main.as_posix()}" push origin {sha[:12]}:refs/heads/kit-b', "kit-b", sha)
        self.goes(f'git -C "{self.main.as_posix()}" push origin {sha[:12]}:refs/heads/kit-b', "kit-b", sha)  # tried again
        self.says("no wait", ("push it", f"{sha[:7]} \u2192 kit-c?"))
        self.goes("git push origin main:kit-c", "kit-c", sha, workdir=self.main)

    def test_what_lands_after_the_look_does_not_go_along(self):
        sha = self.ready()
        self.says("push it")
        runs = self.call("git push origin main", workdir=self.main)["runs"]
        self.commit("later", {"late.txt": "x"}, cwd=self.main)
        self.stays(f"git push origin {sha}:main", "main has gone on", f"kit gate ship {sha[:12]}", workdir=self.main)
        self.assertEqual(self.paste(runs).returncode, 0)
        self.assertEqual(self.there_is()["refs/heads/main"], sha)

    def test_what_lands_after_their_word_is_not_meant(self):
        self.ready()
        time.sleep(2.1)  # a landing in the very second of the word counts as later
        self.says("push it", later=0)
        self.job("b", "10", "ten")
        self.merged("b")
        sha = self.tested()
        self.stays("git push origin main", "main has gone on since the owner said it", f"ask in your reply, with main and {sha[:7]} in one line, and end your turn", workdir=self.main)
        self.stays("git push origin main:kit-b", "no yes to a push", workdir=self.main)
        log = self.tree / ".git/logs/refs/heads/main"
        lines = log.read_text("utf-8").splitlines(True)
        for name, left in ("begins later", lines[-1:]), ("is gone", []):  # git itself names the oldest entry then, and no error
            with self.subTest(name):
                log.write_text("".join(left), "utf-8")
                self.says("push it", later=-60)
                self.stays("git push origin main", "git's log of main here does not reach back", workdir=self.main)
        self.says(("push it", f"Push {sha[:7]} to main?"), later=0)
        self.goes("git push origin main", "main", sha, workdir=self.main)

    def test_a_job_that_is_reviewed_goes_under_its_own_name(self):
        head = self.job("a", "2", "two")
        self.says("push it")
        at = f'git -C "{self.main.as_posix()}" push origin '
        self.stays(f"{at}{head}:main", "under its own name")
        self.says("push a", later=-60)
        self.stays(f"{at}{head}:refs/heads/a", "a was handed in after the owner said it", f"ask in your reply, with a and {head[:7]} in one line, and end your turn", workdir=self.main)
        self.says("push a")
        self.goes(f"{at}{head}:refs/heads/a", "a", head)
        head = self.job("b", "10", "ten", review=None)
        self.says("push b")
        self.stays(f"{at}{head}:refs/heads/b", "not tested and reviewed yet")
        lone = self.commit("nobody's", {"n.txt": "n"}, cwd=self.wt / "b")
        self.stays(f"{at}{lone}:refs/heads/b", "neither in main nor")

    def test_without_the_owners_word(self):
        sha = self.ready()
        for name, how in {
                "nothing said": {"texts": []}, "something else": {"texts": ["looks good"]}, "too long ago": {"texts": ["push it"], "days": 2}, "in another chat": {"texts": ["push it"], "chat": "ses_other"},
                "a sentence": {"texts": ["looks good, push it"]}, "taken back": {"texts": ["push it", "no wait"]}, "anything after it": {"texts": ["push it", "thanks"]}, "a pick after it": {"texts": ["push it", ("Blue", "Which colour?")]},
                "to another branch": {"texts": ["push kit-b"]}, "the alarm's line": {"texts": ["push it\n\nSTOPPED: x"]}, "the text of a command": {"texts": ["push it"], "commands": {"go": "push it"}},
                "a command after it": {"texts": ["push it", "Tidy up."], "commands": {"tidy": "Tidy up."}}, "typed behind a command": {"texts": ["Tidy up. push it"], "commands": {"tidy": "Tidy up."}},
                "another label": {"texts": [("yes", f"Push {sha[:7]} to main?")]}, "no commit in the question": {"texts": [("push it", "Push main?")]}, "another commit in it": {"texts": [("push it", "Push 0123456 to main?")]}}.items():
            with self.subTest(name):
                self.says(*how.pop("texts"), **how)
                self.stays("git push origin main", "git-guard: nothing went out", f"ask in your reply, with main and {sha[:7]} in one line, and end your turn: they send exactly `push it`", workdir=self.main)
        self.says("push it")
        self.stays("git push origin main", chat="ses_child", workdir=self.main)
        self.stays("git push origin main", agent="builder", workdir=self.main)
        self.stays("git push origin main", chat="ses_none", workdir=self.main)

    def test_what_they_sent_while_a_step_runs_ends_it(self):
        sha = self.ready()
        pick = ("push it", f"Push {sha[:7]} to main?")
        for said in "push it", pick:
            self.says(said)
            world = common.read(self.work / "kit/fake.json")
            common.write(self.work / "kit/fake.json", {**world, "waiting": ["ses_owner"]})
            self.stays("git push origin main", "something was sent into this chat that you were not given yet", "read it first", workdir=self.main)
        with mock.patch.object(fake, "waits", side_effect=[False, True]) as looks, self.assertRaisesRegex(common.Refused, "not given yet"):  # typed while the server was asked
            asked.may({"chat": "ses_owner", "dir": str(self.main), "from": "main", "to": "main"})
        self.assertEqual((looks.call_count, (self.work / "kit/pushed.json").exists()), (2, False))
        self.says("push it")
        world = common.read(self.work / "kit/fake.json")
        common.write(self.work / "kit/fake.json", {**world, "waiting": None})  # this OpenCode does not say: only a pick counts, else nothing could ever go out
        self.stays("git push origin main", "cannot be seen here whether the owner wrote something since", f"push origin {sha[:12]}:refs/heads/main", workdir=self.main)
        self.says(pick)
        world = common.read(self.work / "kit/fake.json")
        common.write(self.work / "kit/fake.json", {**world, "waiting": ["ses_other"]})
        self.goes("git push origin main", "main", sha, workdir=self.main)
        (self.work / "kit/pushed.json").unlink()
        common.write(self.work / "kit/fake.json", {**world, "waiting": None})
        self.assertIn("already", self.call("git push origin main", workdir=self.main)["why"])  # so far it came: the word counts

    def test_what_may_be_theirs_ends_it_too(self):
        """What the owner types in `opencode mini` looks like the post of a program, also once the chat was given it."""
        sha, who = self.ready(), "OpenCode does not say who sent it"
        for said in "push it", ("push it", f"Push {sha[:7]} to main?"):
            for sign, after, why in (({"unsure": True}, 5, who), ({"unsure": True}, 0, who), ({"who": "owner", "text": "Tidy up."}, 0, "sent a `/command`"), ({"unsure": True}, -5, ""),
                                     ({}, 5, ""), ({}, 0, "")):  # 0: given together with the word, after a step; without a sign: another agent's, by `kit say`
                with self.subTest(said=said, sign=sign, after=after):
                    self.says(said, commands={"tidy": "Tidy up."})
                    world = common.read(self.work / "kit/fake.json")
                    there = world["messages"]["ses_owner"]
                    at = fake.datetime.datetime.fromisoformat(there[0]["at"]) + fake.datetime.timedelta(seconds=after)
                    there.append({"at": at.isoformat(timespec="seconds"), "who": "code", "text": "no wait", **sign})
                    common.write(self.work / "kit/fake.json", world)
                    if not why:
                        self.assertEqual(asked.word("ses_owner", "main", sha)["text"], "push it")
                    else:
                        self.stays("git push origin main", why, f"ask in your reply, with main and {sha[:7]} in one line, and end your turn", workdir=self.main)

    def test_any_other_form_is_refused_with_it_too(self):
        sha = self.ready()
        far = self.tree.parent / "far"
        git("clone", "-q", "--bare", self.tree, far)
        git("remote", "add", "far", far)
        self.says("push it")
        was = git("for-each-ref", cwd=far)
        for form in ("git push -f origin main", "git push --force-with-lease origin main", "git push origin +main", f"git push origin +{sha}:refs/heads/main", "git push origin :main",
                     "git push origin --delete main", "git push -d origin main", "git push --mirror origin", "git push --all origin", "git push --tags origin main", "git push", "git push origin",
                     "git push far main", f"git push '{far.as_posix()}' main", f"git -c remote.origin.pushurl='{far.as_posix()}' push origin main", "git push --no-verify origin main",
                     "git push origin main; echo x", "git push origin main && git push far main", "git push origin main other", "git push origin $x", "cd ..; git push origin main",
                     "git push --receive-pack=x origin main", "git push origin refs/tags/v1", "git push origin HEAD:refs/tags/v1", "git push origin main > x", "git push origin main | cat"):
            with self.subTest(form):
                self.stays(form, workdir=self.main)
        git("config", "remote.origin.pushurl", far)
        self.stays("git push origin main", "another place", workdir=self.main)
        git("config", "--unset", "remote.origin.pushurl")
        git("config", f"url.{far.as_posix()}.pushInsteadOf", git("remote", "get-url", "origin"))  # as it stands there: on Windows with other slashes than `as_posix`
        self.stays("git push origin main", "another place", workdir=self.main)
        git("config", "--unset", f"url.{far.as_posix()}.pushInsteadOf")
        self.assertEqual(git("for-each-ref", cwd=far), was)
        self.stays("git push origin main", "another repository", workdir=self.there)
        self.stays("git push origin main:elsewhere", "is no yes to a push of", "and end your turn: they send exactly `push elsewhere`", workdir=self.main)
        self.goes("git push origin main", "main", sha, workdir=self.main)

    def test_what_is_not_tested_or_not_reviewed_stays(self):
        self.ready()
        rec = self.record("a/merged.json")
        cases = {
            "no test yet": (lambda: (self.work / "kit/main-gate.json").unlink(), "not tested"),
            "red": (lambda: self.tested(verdict="NEW-RED"), "do not pass"),
            "a torn record": (lambda: (self.work / "kit/main-gate.json").write_text("{"), "cannot be read"),
            "more since": (lambda: self.commit("a note", {"docs/n.md": "x"}, cwd=self.main), "the newest that is"),
            "a merge with no review": (lambda: self.put("a/merged.json", {**rec, "unreviewed": "in a hurry"}), "no review passed"),
            "by hand": (lambda: (self.commit("his own", {"web/x.py": "x"}, cwd=self.main), self.tested()), "did not come through kit merge"),
            "a secret": (lambda: (self.commit("docs", {"docs/.env": "k"}, cwd=self.main), self.tested()), "secret"),
            "a key in a line": (lambda: (self.commit("docs", {"docs/setup.md": "Set it: API_KEY=" + "gh" + "p_" + "a1" * 18 + "\n"}, cwd=self.main), self.commit("away", {"docs/setup.md": None}, cwd=self.main),
                                         self.tested()), "a key stands in the lines of docs/setup.md"),
            "a part left out": (lambda: self.put("a/merged.json", {**rec, "left_out": [{"row": "a-missing-1", "what": "undo", "why": "late"}]}), "a-missing-1"),
            "main went on": (lambda: self.commit("Take in the server's main", {"docs/n.md": "x"}, cwd=self.main), "kit gate ship"),
            "his app runs from it": (lambda: self.put("../.kit/app.json", {"up": "x"}), "kit gate ship"),
            "the server moved on": (lambda: self.colleague("20", "their 20"), "moved on"),
        }
        self.says("push it")
        for name, (do, says) in cases.items():  # the last one leaves the server ahead
            with self.subTest(name):
                tip = self.tip()
                self.put("a/merged.json", rec), self.tested(), do()
                self.stays("git push origin main", says, workdir=self.main)
                (self.top / ".kit/app.json").unlink(missing_ok=True)
                git("reset", "-q", "--hard", tip, cwd=self.main)

    def test_one_word_is_one_push(self):
        sha = self.ready()
        self.says("push it")
        self.goes("git push origin main", "main", sha, workdir=self.main)
        self.job("b", "10", "ten")
        self.merged("b")
        sha = self.tested()
        self.stays("git push origin main", "ask them again", workdir=self.main)
        world = common.read(self.work / "kit/fake.json")  # a fork of the chat brings the word along
        common.write(self.work / "kit/fake.json", {**world, "sessions": [{**world["sessions"][0], "id": "ses_other"}], "messages": {"ses_other": world["messages"]["ses_owner"]}})
        self.stays("git push origin main", "ask them again", chat="ses_other", workdir=self.main)
        self.says("push main")
        self.goes("git push origin main", "main", sha, workdir=self.main)
        self.job("c", "20", "twenty")
        self.merged("c")
        self.tested()
        common.write(self.work / "kit/fake.json", {**world, "sessions": [{**world["sessions"][0], "id": "ses_other"}], "messages": {"ses_other": world["messages"]["ses_owner"]}})
        self.stays("git push origin main", "ask them again", chat="ses_other", workdir=self.main)  # also when the chat has had another word since

    def test_where_the_server_alone_changes_main(self):
        sha = self.ready()
        self.ship("request")
        self.says("push it")
        self.stays("git push origin main", "the server alone", workdir=self.main)
        for to in "kit-work-x", "release":
            self.stays(f"git push origin main:{to}", "no yes to a push", f"exactly `push {to}`", workdir=self.main)
        for says, to in ("push it", asked.send.branch()), ("push it", "a"), ("push kit-work-x", "kit-work-x"):
            self.says(says)
            self.goes(f"git push origin main:{to}", to, sha, workdir=self.main)

    def test_no_server(self):
        self.ready()
        empty = self.tree.parent / "empty"
        git("init", "-q", "--bare", empty)
        git("remote", "set-url", "origin", empty)
        self.says("push it")
        self.stays("git push origin main", "no main yet", "the owner makes the first push: git -C ", workdir=self.main)
        real = shared.git

        def german(*args, env=None, **more):  # git speaks the user's language, unless it is asked for its own
            done = real(*args, env=env, **more)
            if (env or {}).get("LC_ALL") != "C":
                done.stderr = done.stderr.replace("couldn't find remote ref", "konnte Remote-Referenz nicht finden:")
            return done
        with mock.patch.object(shared, "git", german), self.assertRaisesRegex(common.Refused, "no main yet"):
            asked.may({"chat": "ses_owner", "dir": str(self.main), "from": "main", "to": "main"})
        git("remote", "remove", "origin")
        self.says("push it")
        self.stays("git push origin main", "no server", workdir=self.main)


class Yes(unittest.TestCase):
    """Two fixed acts. Anything else is no, whatever it means."""
    SHA = "0123456789abcdef0123456789abcdef01234567"
    TYPED = [f"{lead}{core}{end}" for lead in ("", "yes ", "yes, ", "ok ", "ok, ") for core in ("push", "push it", "push main") for end in ("", ".", "!")]

    def setUp(self):
        self.commands = {}
        patch = mock.patch.object(common, "engine", lambda: mock.Mock(commands=lambda: self.commands))
        patch.start()
        self.addCleanup(patch.stop)

    def yes(self, text, question="", to="main", short=True):
        text, of = (text, "") if question else quotes.typed(text, self.commands)  # as an engine gives it
        return bool(text) and asked.yes({"text": text, "question": question, "command": of}, to, self.SHA, short)

    def test_what_they_type(self):
        for text in self.TYPED:
            for one in text, text.upper(), text.capitalize(), f"{text}\n":
                with self.subTest(one):
                    self.assertTrue(self.yes(one))
        for text, to, short, want in [("push kit-b", "kit-b", False, True), ("OK, push kit-b!", "kit-b", False, True), ("push it", "kit-b", False, False), ("push", "kit-b", False, False), ("push main", "kit-b", False, False),
                                      ("push kit-b", "main", True, False), ("push kit-b2", "kit-b", False, False), ("push kitxb", "kit.b", False, False), ("push it", "kit-b", True, True), ("push main", "kit-b", True, False)]:
            with self.subTest(text, to=to, short=short):
                self.assertIs(self.yes(text, to=to, short=short), want)

    def test_one_word_or_mark_more_is_none(self):
        for text in self.TYPED:
            for one in [f"{x}{text}" for x in ("please ", "now ", "not ", "no, ", "yes yes ", "don't ", "- ", "> ", "/", '"', "(", "`", "да, ", "look:\n", ", ")] + \
                    [f"{text}{x}" for x in (" please", " now", " later", " it", " to main", " main", "?", "!", ".", ",", ":", '"', ")", " \U0001f44d", " пожалуйста", "\nthanks", "\n\nSTOPPED: x", " and go on")]:
                if one.lower() not in self.TYPED:
                    with self.subTest(one):
                        self.assertFalse(self.yes(one))

    def test_the_sentences_that_readers_found(self):
        """Also those that ask for a push: a click or two words more are cheaper than one that nobody wanted."""
        for text, question in json.loads((Path(__file__).parent / "no-push.json").read_text("utf-8")):
            with self.subTest(text, question=question):
                self.assertFalse(self.yes(text, question))

    def test_what_they_pick(self):
        full = f"Запушить {self.SHA[:7]} в main?"
        for text, question, want in [("push it", full, True), ("push it", f"Push main ({self.SHA})?", True), ("Push it", full, False), ("push it (Recommended)", full, False), ("push it.", full, False), ("push", full, False),
                                     ("push main", full, False), ("yes", full, False), ("push it\nand go on", full, False), ("push it", "Push main?", False), ("push it", f"Push {self.SHA[:7]}?", False),
                                     ("push it", f"Push {self.SHA[:6]} to main?", False), ("push it", f"Push {self.SHA[:7]} to maintenance?", False), ("push it", f"Push main?\nPush {self.SHA[:7]}?", False), ("push it", "?", False)]:
            with self.subTest(text, question=question):
                self.assertIs(self.yes(text, question), want)

    def test_the_text_of_a_command_is_not_theirs(self):
        for body, typed, want in [("push it", "push it", False), ("---\ndescription: x\n---\nPush it\n", "push it", False), ("push $ARGUMENTS", "push main", False), ("$1 push it", "yes, push it", False), ("!`echo push it`", "push it", False),
                                  ("push it", "push main", True), ("Tidy up. $ARGUMENTS", "push it", True), ("$ARGUMENTS", "push it", True), ("", "push it", True)]:
            with self.subTest(body, typed=typed):
                self.commands = {"x": body}
                self.assertIs(self.yes(typed), want)
        self.commands = {"x": "push it"}
        self.assertTrue(self.yes("push it", f"Push {self.SHA[:7]} to main?"))  # a pick is no text of a command


if __name__ == "__main__":
    unittest.main()
