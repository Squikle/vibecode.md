"""The owner's first message to a coordinator, in a folder with nothing set up or in a deployed part, is a real task:
the coordinator finds where it is, sets the kit up itself when nothing is there (the owner never runs init), does its
start reads unasked and then acts on that message, never "ready, what next?". These check the text that carries it
(the agents' bodies and the command); the live run is the manual check in `CHANGELOG.md`'s upgrade steps.
Run: python3 -X utf8 -m unittest discover -s scripts/tests."""
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1].parent
FIRST = "Add a tip calculator page: bill, tip percent, split between people."


def body(agent: Path) -> tuple:
    head, rest = agent.read_text(encoding="utf-8").split("\n---\n", 1)
    return head, rest


class FirstMessage(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def test_the_global_agent_in_an_empty_folder_finds_sets_up_reads_and_acts(self):
        (self.tmp / "empty").mkdir()
        env = {**os.environ, "XDG_CONFIG_HOME": str(self.tmp / "config")}
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", "--global"], env=env,
                              cwd=self.tmp / "empty", capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        head, text = body(self.tmp / "config/opencode/agents/coordinator.md")
        self.assertIn("\nmode: primary\n", head)  # in the agent list (Tab) of every folder
        self.assertEqual(list((self.tmp / "empty").iterdir()), [])  # the install wrote nothing into the folder
        start = text.split("## Start")[1].split("\n## ")[0]
        for step in ("1. **Where you are", "`.vibecode/<part>/`", "2. **Nothing set up, and they want something built: set it up yourself;",
                     "the owner never runs init", "skill `vibecode`", "the first message as the idea",
                     "3. **Start reads, unasked", "4. **Act on the first message", 'never "ready'):
            self.assertIn(step, start)
        self.assertLess(start.index("1. **"), start.index("2. **"), start.index("3. **"))
        # review of kit-coord-first-ask, finding 3: the global coordinator has the same edit deny as a project's
        self.assertIn("a refused edit (`Permission denied: edit`) is this rule: never retried, never asked leave for",
                      " ".join(start.split()))

    def test_a_deployed_part_reads_unasked_and_acts_on_the_first_message(self):
        for name, team in (("solo", False), ("team-2", True)):
            with self.subTest(setup=name):
                (self.tmp / "a.json").write_text(json.dumps(
                    {"PROJECT": "demo", "SETUP": name, "VAULT": False, "USAGE": "tokens", "M_PRODUCT": "p/top",
                     "M_REVIEW": "p/top", "M_PLANREV": "q/top", "M_INTEG": "p/mid", "M_HELPER": "p/small"}),
                    encoding="utf-8")
                part = self.tmp / name
                done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", part,
                                       self.tmp / "a.json"], capture_output=True, text=True, encoding="utf-8",
                                      timeout=180)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                head, text = body(part / ".opencode/agents/coordinator.md")
                self.assertIn("\nmode: primary\n", head)  # still in the Tab list after setup
                self.assertIn("**The first message, whatever it says**", text)
                # its meaning, not one wording (3b221b6 reworded team's to "then do its ask that turn"): the start
                # reads unasked, then that message's ask in the same turn
                rule = text.split("**The first message, whatever it says**", 1)[1].split("\n- **", 1)[0]
                self.assertRegex(" ".join(rule.split()), r"\bunasked\b.*\bthen (?:act on|do)\b[^.]*\bask\b[^.]*"
                                                         r"\b(?:same|that) turn\b")
                self.assertIn('Never reply "ready" or "what next?"', text)
                self.assertEqual("**A compaction keeps this core and the checkpoint.**" in text, team)
                # a live run (2026-12-10) on a project deployed before its first ask: the coordinator skipped its
                # start reads, wrote the feature's tests itself, was refused 15 times and asked the owner for leave;
                # the route and the meaning of a refused edit live in the core, which every turn holds
                flat = " ".join(text.split())  # a rule wrapped over lines reads as one
                self.assertRegex(flat, r"\*\*A refused edit\*\*[^.]*\bnever retry it,? (?:and never|or) ask the owner "
                                       r"for leave\b")  # team's since 3b221b6: "never retry it or ask .."
                self.assertIn("any code change is a lane" if team else "type `/product <their words>`", flat)
                cmd = (part / ".opencode/commands/coordinator.md").read_text(encoding="utf-8")
                prompt = cmd.split("\n---\n", 1)[1].replace("$ARGUMENTS", FIRST)  # what opencode sends
                self.assertLess(prompt.index("act on what I ask below"), prompt.index(FIRST))

    def test_each_start_step_that_runs_a_script_names_its_interpreter(self):
        """A `.py` has no exec bit and no shebang: a bare `tools/work/x.py` does not run as written, and a cheap model
        copies the command it sees (kit-owner-profile r1, finding 1). No exception: the fleet coordinator.md's room
        under its 12 KB cap for team's line is `test_deploy.DeployedDocsFit`'s (kit-owner-profile r3)."""
        for setup in ("solo", "team"):
            text = (SKILL / f"templates/{setup}/docs/workflow/coordinator.md").read_text(encoding="utf-8")
            start = text.split("\n## Start (and every resume)\n", 1)[1].split("\n## ", 1)[0]
            spans = re.findall(r"`([^`\n]+)`", start)
            with self.subTest(setup=setup):
                self.assertTrue(any(".py" in s for s in spans), "the start runs no script: the section moved?")
                bare = [s for s in spans if re.search(r"(^|[;&|]\s*)[\w./-]+\.py(\s|$)", s)]  # also after `cd x &&`
                self.assertEqual(bare, [])

    def test_no_coordinator_agent_writes_code_or_deletes_a_folder(self):
        """A live run (2026-12-09): the global coordinator set the kit up, wrote the app itself, then ran
        `Get-ChildItem | Remove-Item -Recurse -Force` on the kit; "never code" was text only. Each coordinator agent
        (global, solo, team) refuses it in its permissions, read as opencode reads them (the last match wins)."""
        env = {**os.environ, "XDG_CONFIG_HOME": str(self.tmp / "config")}
        done = subprocess.run([sys.executable, "-I", "-X", "utf8", SKILL / "scripts/deploy.py", "--global"], env=env,
                              cwd=self.tmp, capture_output=True, text=True, encoding="utf-8", timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        heads = {"global": body(self.tmp / "config/opencode/agents/coordinator.md")[0]}
        for name in ("solo", "team"):
            heads[name] = body(SKILL / f"templates/{name}/dot-opencode/agents/coordinator.md")[0]
        refused = [("edit", p) for p in ("index.html", "tip-calculator.js", "src/app.py", "C:/x/proj/web/a.ts",
                                         ".opencode/agents/coordinator.md", "docs/../app.js")]
        refused += [("shell", c) for c in ("Remove-Item -Recurse -Force .vibecode", "Remove-Item x -r", "rm -rf docs",
                                           "rm -fr .opencode", "rmdir -r tools", "ls && rm -r tools",
                                           "Get-ChildItem | Remove-Item -Recurse -Force", "rm x -R")]
        # its re-run (2026-12-09): recursive deletes refused, it removed `.gitattributes`, `.gitignore`, `AGENTS.md`
        # one by one; a file goes only under `.work/` or the OS temp folder, and never recursively
        refused += [("shell", c) for c in (
            "Remove-Item -Force .gitattributes", "Remove-Item AGENTS.md", "remove-item .gitignore", "ri docs/a.md",
            "rm AGENTS.md", "del .gitignore", "erase x", "rmdir tools", "git rm AGENTS.md", "git -C . rm -q x",
            "ls; Remove-Item -Force AGENTS.md", "Get-ChildItem *.md | Remove-Item", "Remove-Item .work/../AGENTS.md",
            "pwsh -c \"[IO.File]::Delete('AGENTS.md')\"", "[System.IO.File]::Delete('x')", "rm -r .work/old",
            "Remove-Item .work/a, AGENTS.md", "rm .work/a AGENTS.md", "rm -f AGENTS.md .work/a",
            "Remove-Item $env:TEMP\\..\\..\\x", "rm .work/old -Recurse", "[IO.File]::Delete('.work/a.pid')")]
        # the r2 review's live probe (2026-12-09): a delete inside an inline interpreter ran, as each deny above is
        # keyed on a space before its word; and `git clean`, a method `.Delete()`, an allowed folder itself
        refused += [("shell", c) for c in (
            "cmd /c \"del /q probe1.txt\"", "pwsh -NoProfile -c \"Remove-Item probe2.txt\"",
            "pwsh -c \"Remove-Item -Recurse -Force .\"", "powershell -Command \"rm x\"", "cmd.exe /C del x",
            "& cmd /c del x", "pwsh.exe -command Remove-Item x", "pwsh -EncodedCommand UgBlAG0A", "bash -c 'rm -rf .'",
            "sh -c 'rm x'", "bash -lc 'rm x'", "iex 'Remove-Item x'", "Invoke-Expression 'rm x'",
            "(Get-Item AGENTS.md).Delete()", "git clean -fd", "git -C . clean -fdx", "Remove-Item .work/",
            "rm -Force .work\\", "Remove-Item $env:TEMP/", "Remove-Item -Force .work/.")]
        ran = [("shell", c) for c in (
            "pwsh -NoProfile -File tools/x.ps1 -Path C:/x/y -Force", "pwsh -File C:/x/wt-remove.ps1 -Path C:/x/y",
            "Remove-Item .work/old/x.txt", "git commit -m \"Name the coordinator's limits.\"")]
        passed = [("edit", p) for p in ("docs/BACKLOG.md", "AGENTS.md", ".work/vibecode-answers.json",
                                        "C:/x/proj/.work/watch/expect.json")] + ran
        passed += [("shell", c) for c in (
            "git status", "Remove-Item .work/x.lock", "rm -Force .work/a.pid", "Remove-Item -Force .work\\a.pid",
            "Remove-Item C:\\Users\\me\\AppData\\Local\\Temp\\claude\\s\\x.txt", "rm /tmp/vibecode-answers.json",
            "Remove-Item $env:TEMP\\vibecode-answers.json", "git worktree remove ../demo-wt-a",
            "git status && rm .work/x.lock", "git commit -m \"Order the backlog.\"")]
        for name, head in heads.items():
            for (action, res), want in [(x, "deny") for x in refused] + [(x, "allow") for x in passed]:
                with self.subTest(agent=name, action=action, res=res):
                    self.assertEqual(decide(head, action, res), want)


RULE = re.compile(r'\{action: ("(?:[^"\\]|\\.)+"), resource: ("(?:[^"\\]|\\.)*"), effect: (\w+)\}')  # JSON strings
CHAIN = re.compile(r"\|\||&&|[|;]")


@functools.lru_cache(maxsize=None)
def pattern(pat: str):
    return re.compile(".*".join(map(re.escape, pat.split("*"))), re.S)


def glob(pat: str, text: str) -> bool:
    """opencode 2.4.1 reads a `\\` as `/` in a rule and in a resource (`shell_note` in roles.json)."""
    return pattern(pat.replace("\\", "/")).fullmatch(text.replace("\\", "/")) is not None


def decide(head: str, action: str, res: str, chain: bool = True) -> str:
    """opencode's answer: the last rule whose action and resource match wins (none: allow); a shell chain is checked
    one subcommand at a time, and one refused part refuses it (`chain=False`: `res` is one subcommand)."""
    parts = [p.strip() for p in CHAIN.split(res)] if action == "shell" and chain else [res]
    got = []
    for part in parts:
        eff = "allow"
        for act, pat, e in RULE.findall(head):
            if glob(json.loads(act), action) and glob(json.loads(pat), part):
                eff = e
        got.append(eff)
    return "deny" if "deny" in got else "allow"


if __name__ == "__main__":
    unittest.main()
