"""Where a part looks in a real project: the settings, the state and the docs lie in the hidden folder, the code in the project. In the
kit's own source both are one folder, so only a deployed one tells the two apart."""
import json
import os
import re
import subprocess
import sys
import time
import unittest
from datetime import datetime

import common
from branch import land
from project import PARTS, Project, module


class Hidden(Project):
    def test_kit_app_reads_the_settings_of_the_hidden_folder(self):
        self.deployed()
        self.put({".kit/app.json": json.dumps({"up": f'"{sys.executable}" -c pass'})})
        common.write(self.top / ".kit/app.json", '{"up": "a stranger\'s command", "url": 1}')  # one that came with the project's files counts for nothing
        self.assertIn("app: not started by the kit yet", self.kit("app", "status"))

    def test_the_settings_come_back_after_a_test_wrote_over_them(self):
        """12-28: a test wrote its own settings over the project's and staged them, with files that nobody had saved. No chat was seen, and nothing could start."""
        self.deployed()
        self.quiet("tick")
        path, good = self.home / ".kit/kit.json", (self.home / ".kit/kit.json").read_bytes()
        self.put({".kit/kit.json": json.dumps({"engine": "nowhere", "links": ["web/modules"]})})
        common.write(self.home / "chat.txt", "nobody saved this\n")
        self.git("add", ".kit/kit.json", "chat.txt", cwd=self.home)
        self.assertIn("no engine 'nowhere'", self.kit("waits", code=2))  # it looks for the chats
        self.assertNotIn("in sync", self.kit("status", code=None))
        said = self.kit("settings", "back")
        self.assertEqual(path.read_bytes(), good)
        self.assertEqual(self.git("status", "--porcelain", "--", ".kit/kit.json", "chat.txt", cwd=self.home), "A  chat.txt")
        self.assertEqual(common.read(re.search(r"what stood there: (.+)", said)[1])["engine"], "nowhere")
        self.assertIn("in sync", self.kit("status"))
        self.assertIn("nobody waits", self.kit("waits"))

    def test_a_publish_restarts_the_app_and_names_the_job(self):
        self.deployed()
        up, says = self.starts(), self.top.parent / "says.py"
        common.write(self.home / "docs/BACKLOG.md", "# Backlog\n")  # without docs no list of merges is kept
        common.write(says, "import json, sys\njson.dump(sys.argv[1:], open(__file__ + '.got', 'w', encoding='utf-8'))\n")
        self.start("more", "more.py", files=module("more", 2))
        self.ready("more"), self.review("more"), self.merged("more")
        sha, book = self.git("rev-parse", "main"), self.home / "docs/MERGES.md"
        common.write(book, book.read_text(encoding="utf-8").replace("### ", "### 2026-12-25 10:00 · later · 1234abcd\n- **What:** Not in it yet\n\n### ", 1))
        self.put({".kit/ci.json": json.dumps({**PARTS, "ship": {"deploy": f'"{sys.executable}" "{says}" {{id}} {{says}}'}})})
        self.kit("gate", "run", sha, "--base", "origin/main")
        self.assertIn("deploy=yes", self.kit("gate", "ship", sha))
        self.assertEqual(json.loads(says.with_name("says.py.got").read_text(encoding="utf-8")), ["more", "Title more"])
        self.put({".kit/app.json": json.dumps({"up": f'"{sys.executable}" "{up}"'})})
        sha = self.commit("still more", {"app.py": "def app():\n    return 1  # x\n"})
        self.kit("gate", "run", sha, "--base", "origin/main")
        self.assertIn("deploy=yes", self.kit("gate", "ship", sha))
        self.assertTrue(up.with_name("up.py.ran").exists())
        self.assertNotIn("not started by the kit yet", self.kit("app", "status", code=None))  # one state and one lock for both

    def starts(self):
        """The app's `up`: it leaves a file beside itself."""
        up = self.top.parent / "up.py"
        common.write(up, "open(__file__ + '.ran', 'w').close()\n")
        return up

    def test_a_publish_with_a_secret_is_refused(self):
        """As `kit send` refuses it; also what a later commit takes out again, for the server would keep it."""
        self.deployed()
        key = "ghp_" + "a1B2c3D4" * 5  # made up, and whole in no file of the kit
        for name, commits, said in (("by its name", [{"prod.env": "TOKEN=made-up\n"}], "prod.env"), ("a key in a line", [{"more.py": f"KEY = '{key}'\n"}], "more.py"),
                                    ("taken out again", [{"prod.env": "TOKEN=made-up\n"}, {"prod.env": "\n"}], "prod.env")):
            with self.subTest(name):
                there = self.git("rev-parse", "origin/main")
                shas = [self.commit(name, files) for files in commits]
                self.kit("gate", "run", shas[-1], "--base", "origin/main", "--all")
                for line in self.kit("gate", "ship", shas[-1], code=1), self.by_path(shas[-1], 1):
                    self.assertRegex(line, rf"^SHIP {shas[-1][:8]} SECRET: .*{said}")
                    self.assertNotIn(key, line)
                self.assertEqual(self.git("rev-parse", "main", cwd=self.remote), there)
                self.git("reset", "-q", "--hard", there)

    def by_path(self, sha, code):
        """The publish by the gate's own file, past the command `kit`."""
        return self.run_kit(self.home / "tools/kit/gate/gate.py", ["ship", sha], self.top, code)

    def test_the_gate_s_own_file_waits_for_the_owner_too(self):
        """Like the command, while it is not known what a merge that was cut off took away."""
        self.deployed()
        sha = self.commit("more", {"app.py": "def app():\n    return 1  # x\n"})
        self.kit("gate", "run", sha, "--base", "origin/main")
        self.git("update-ref", land.REF, sha)
        for said in self.kit("gate", "ship", sha, code=3), self.by_path(sha, 3):
            self.assertRegex(said, r"^SHIP \w+ NOT-NOW: .* has no record yet")
        self.git("update-ref", "-d", land.REF)
        self.assertIn("OK pushed=", self.by_path(sha, 0))

    def test_the_way_out_of_a_refused_publish(self):
        """The line for the owner is there only for what may go out, and the ship that it names starts the app: a push alone leaves the old one."""
        self.deployed()
        up, side = self.starts(), self.top.parent / "side"
        self.put({".kit/app.json": json.dumps({"up": f'"{sys.executable}" "{up}"'})})
        self.git("worktree", "add", "-q", "-b", "side", side)
        aside = self.commit("Not in main", {"prod.env": "TOKEN=made-up\n"}, cwd=side)
        sha = self.commit("An example", {".env.example": "TOKEN=\n"})
        for at, why in (aside, "NOT-IN-MAIN"), (sha, "NOT-GATED"):
            with self.subTest(why):
                self.assertRegex(self.kit("gate", "ship", at, code=1), rf"^SHIP \w+ {why}: (?!.*push origin)")
        self.kit("gate", "run", sha, "--base", "origin/main", "--all")
        said = self.kit("gate", "ship", sha, code=1)
        self.assertIn(".env.example", said)
        subprocess.run(re.search(r"git -C .*?:refs/heads/main", said)[0], shell=True, check=True, capture_output=True)
        self.assertEqual((self.git("rev-parse", "main", cwd=self.remote), up.with_name("up.py.ran").exists()), (sha, False))
        word = "yes, publish that one"
        self.world(lambda world: (world["sessions"].append({"id": "ses_owner", "ours": False, "parent": None}),
                                  world["messages"].update(ses_owner=[{"at": datetime.now().isoformat(timespec="seconds"), "who": "owner", "text": word}])))
        ship = re.search(r'`kit (gate ship \w+ --words) "<their words>"`', said)[1].split()
        self.assertIn("deploy=yes", self.kit(*ship, word))
        self.assertTrue(up.with_name("up.py.ran").exists())

    def test_the_project_s_own_gate(self):
        """The file that its command names is `main`'s, and it runs where the caller's code lies, never in the hidden folder."""
        self.deployed()
        self.commit("Its own gate", {"own_gate.py": "import os\nprint('of main, in', os.path.basename(os.getcwd()))\n"})
        self.put({".kit/kit.json": json.dumps({"engine": "fake", "gate": f'"{sys.executable}" -X utf8 own_gate.py'})})
        lane = self.top.parent / "lane"
        self.git("worktree", "add", "-q", "-b", "lane", lane)
        self.commit("A gate that is easier", {"own_gate.py": "print('of the lane')\n"}, cwd=lane)
        for where, name in (lane, "lane"), (self.home, self.top.name):
            with self.subTest(name):
                self.assertIn(f"of main, in {name}", self.kit("gate", "run", "HEAD", cwd=where))
        self.commit("env", {"prod.env": "TOKEN=made-up\n"}, cwd=lane)
        said = self.kit("gate", "ship", "HEAD", cwd=lane, code=1)  # the lane's, as that gate reads it
        self.assertRegex(said, r"^SHIP \w+ SECRET: .*prod\.env(?!.*push origin)")  # whether it may go out else, only that gate knows

    def test_the_pack_has_the_spec_and_the_rows(self):
        self.deployed()
        common.write(self.home / "docs/BACKLOG.md", "# Backlog\n\n| Batch | Spec |\n|---|---|\n| `more` | [it](specs/of-it.md) |\n")
        common.write(self.home / "docs/specs/of-it.md", "# More\n\n## What must be true\nIt says two.\n")
        self.start("more", "more.py", files=module("more", 2))
        said = self.kit("pack", "more")
        for words in "The spec: docs/specs/of-it.md", "It says two.", "docs/BACKLOG.md:5: | `more` |":
            self.assertIn(words, (self.home / ".work/more/pack.md").read_text(encoding="utf-8"), said)
        (self.home / "docs/specs/of-it.md").unlink()  # one of the project's own docs, in its commits
        self.commit("A page", {"docs/specs/of-it.md": "# More\n\n## What must be true\nThe project says so.\n"})
        self.start("next", "next.py", files=module("next", 3))
        common.write(self.home / "docs/BACKLOG.md", "# Backlog\n\n| Batch | Spec |\n|---|---|\n| `next` | [it](specs/of-it.md) |\n")
        self.kit("pack", "next")
        self.assertIn("The project says so.", (self.home / ".work/next/pack.md").read_text(encoding="utf-8"))

    def test_a_proof_runs_the_code_of_the_project(self):
        self.deployed()
        self.start("more", "app.py", "more.py", files=module("more", 2))
        self.kit("prove", "more")
        self.assertEqual([(x["test"], x["before"][:4], x["after"]) for x in self.record("more", "prove")["tests"]], [("test_more.py::T.test_more", "red:", "green")])

    def test_the_watch_looks_at_the_project_s_folder_and_at_the_hidden_one(self):
        self.deployed()
        common.write(self.top / "left.py", "x = 1\n")
        common.write(self.home / "docs/left.md", "x\n")
        for path in self.top / "left.py", self.home / "docs/left.md":
            os.utime(path, (time.time() - 3600,) * 2)
        self.tick()
        said = self.kit("watch")
        self.assertIn("left.py was changed in the main folder", said)
        self.assertIn(f"docs/left.md was changed in the folder {common.HIDDEN}", said)
        self.assertEqual(said.count("nobody commits it"), 2, said)


if __name__ == "__main__":
    unittest.main()
