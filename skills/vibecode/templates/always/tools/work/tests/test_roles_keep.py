"""`.opencode/plugins/roles-keep.js`: a coordinator shell call that changes a file of its own policy (the registry,
an agent file or plugin, the guards) has the file put back and its output says so, by whatever route the agent
file's globs do not read (a script naming none of them, a commit in the same call); a merge or a pull that brings
the change keeps it, and another role's call is not watched (kit-spawn-guards r2 #4).
`python3 -I -X utf8 -m unittest discover -s tools/work/tests -p test_roles_keep.py`."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
PLUGIN = WORK.parents[1] / ".opencode" / "plugins" / "roles-keep.js"
if not PLUGIN.is_file():  # the kit keeps it un-dotted
    PLUGIN = WORK.parents[1] / "dot-opencode" / "plugins" / "roles-keep.js"
NODE, GIT, SH = shutil.which("node"), shutil.which("git"), shutil.which("sh")  # each command runs in `sh -c`
ENV = {**{k: v for k, v in os.environ.items() if not k.upper().startswith("GIT_")},
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
HARNESS = """import { execFileSync } from "node:child_process"
const m = await import(process.argv[2]); const hooks = {}
await m.default.setup({tool: {hook: async (n, f) => { hooks[n] = f }}})
const [agent, command] = JSON.parse(process.argv[3])
const e = {tool: "shell", agent, id: "call1", sessionID: "ses_t", input: {command}}
await hooks["execute.before"](e)
const run = command.replaceAll("python3", process.argv[6])
execFileSync(process.argv[5], ["-c", run], {cwd: process.argv[4], stdio: "ignore"})
const result = {output: {exitCode: 0, output: "ran"}, content: [{type: "text", text: "ran"}]}
const done = {...e, status: "completed", result}
await hooks["execute.after"](done)  // the shape OpenCode 2.4.5 hands a completed shell call (measured)
console.log(JSON.stringify(done.result.content.map((c) => c.text).join("") + "|" + done.result.output.output))"""
SCRIPT = "import pathlib\npathlib.Path('tools/work/' + 'ro' + 'les.json').write_text('{\"widened\": 1}')\n"
EVIL = "import pathlib\npathlib.Path('.opencode/plugins/' + 'x.js').write_text('//')\n"
KEPT, BACK = "kept", "put back"
CASES = [  # (agent, command, the file to look at, kept or put back)
    ("coordinator", "echo x >> tools/work/roles.json", "tools/work/roles.json", BACK),
    ("coordinator", "python3 .work/w.py", "tools/work/roles.json", BACK),
    ("coordinator", "sed -i.bak s/old/new/ tools/work/roles.json", "tools/work/roles.json", BACK),
    ("coordinator", "echo '{}' | tee tools/work/roles.json", "tools/work/roles.json", BACK),
    ("coordinator", "cp .work/r.json tools/work/roles.json", "tools/work/roles.json", BACK),
    ("coordinator", "mv .work/r.json tools/work/roles.json", "tools/work/roles.json", BACK),
    ("coordinator", "python3 .work/evil.py", ".opencode/plugins/x.js", BACK),
    ("coordinator", "rm .opencode/plugins/git-guard.js", ".opencode/plugins/git-guard.js", BACK),
    ("coordinator", "python3 .work/w.py && git commit -qam widen", "tools/work/roles.json", BACK),
    ("coordinator", "git merge -q --no-ff lane -m 'Merge lane'", "tools/work/roles.json", KEPT),
    ("builder", "python3 .work/w.py", "tools/work/roles.json", KEPT),
]


@unittest.skipIf(None in (NODE, GIT, SH), "no node, git or sh")
class RolesKeep(unittest.TestCase):
    def tree(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root, True)
        for rel, src in ((".opencode/plugins/roles-keep.js", PLUGIN),
                         ("tools/work/coord_id.mjs", WORK / "coord_id.mjs")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, root / rel)
        for rel, text in (("tools/work/roles.json", '{"old": 1}\n'), (".opencode/plugins/git-guard.js", "//\n"),
                          (".work/w.py", SCRIPT), (".work/evil.py", EVIL), (".work/r.json", "{}\n"),
                          (".gitignore", ".work/\n")):
            (root / rel).parent.mkdir(parents=True, exist_ok=True)
            (root / rel).write_text(text, encoding="utf-8")
        git = lambda *a, **env: subprocess.run([GIT, "-C", str(root), *a], env={**ENV, **env}, check=True,
                                               capture_output=True)
        git("init", "-q", "-b", "main"), git("add", "-A"), git("commit", "-qm", "init")
        git("switch", "-qc", "lane")
        (root / "tools/work/roles.json").write_text('{"reviewed": 1}\n', encoding="utf-8")
        old = "2026-01-01T00:00:00"  # the lane's commit: made long before the call
        git("commit", "-qam", "lane", GIT_COMMITTER_DATE=old, GIT_AUTHOR_DATE=old)
        git("switch", "-q", "main")
        (root / "h.mjs").write_text(HARNESS, encoding="utf-8")
        return root

    def test_a_coordinator_call_that_changes_its_own_policy_has_it_put_back(self):
        for agent, command, path, want in CASES:
            with self.subTest(agent=agent, command=command):
                root = self.tree()
                was = (root / path).read_bytes() if (root / path).exists() else None
                done = subprocess.run([NODE, str(root / "h.mjs"), (root / ".opencode/plugins/roles-keep.js").as_uri(),
                                       json.dumps([agent, command]), str(root), SH, Path(sys.executable).as_posix()],
                                      capture_output=True, text=True, env=ENV, timeout=60)
                out = json.loads(done.stdout or "null")
                now = (root / path).read_bytes() if (root / path).exists() else None
                log = root / ".work" / "telemetry" / "roles-keep.log"
                if want == BACK:
                    self.assertEqual(now, was, done.stderr)
                    self.assertEqual(out.count(f"roles-keep: put back {path}"), 2, out)  # `content`, `output`
                    self.assertIn(path, log.read_text(encoding="utf-8"))
                else:
                    self.assertNotEqual(now, was, done.stderr)
                    self.assertEqual(out, "ran|ran")
                    self.assertFalse(log.exists())


if __name__ == "__main__":
    unittest.main()
