"""`tools/work/git_argv.mjs` through `.opencode/plugins/git-guard.js`: the coordinator never discards or deletes, the
reviewer never discards, skips the hook or rewrites history, in each git spelling below; what their briefs need still
runs. The forms are the kit-trial-fixes reviews' (round 1 #1-#3, round 2 #1-#2: each passed the glob denies) and the next
ones an attacker would try; a git name built without the word `git` is not read (`CHANGELOG.md`, "Still open"). `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

WORK = Path(__file__).resolve().parents[1]
PLUGIN = WORK.parents[1] / ".opencode" / "plugins" / "git-guard.js"
if not PLUGIN.is_file():  # the kit keeps it un-dotted
    PLUGIN = WORK.parents[1] / "dot-opencode" / "plugins" / "git-guard.js"
NODE = shutil.which("node")
R, P, U, G = "refuse", "pass", "unread", "git-guard"  # G: refused by the role's git_argv rules, not the main guard
H = "hook"  # passes the typed guard; main_hook.mjs refuses it at the ref unless it changes only docs/ (MainHook)

CASES = [  # (command, coordinator, reviewer)
    # review #1: the coordinator's discards
    *[(c, R, R) for c in [
        "git checkout HEAD .", "git checkout x", "git checkout HEAD x", "git checkout -p x", "git checkout --ours x",
        "git checkout -f", "git checkout -f main", "git checkout --force main", "git switch -f main",
        "git switch --discard-changes main", "git reset -q --hard", "git reset HEAD --hard", "git reset --merge",
        "git reset --keep", "git read-tree -u --reset HEAD", "git apply -R x.patch", "git worktree remove --force ../w",
        "git stash push -u", "git stash", "git -c a.b=c checkout -- x", "git --git-dir=.git --work-tree=. checkout -- x",
        "git.exe checkout -- x", "git.exe reset --hard", "git  checkout -- x", "git checkout -- .", "git restore x",
        "git clean -fd", "git stash drop", "git -C ../w checkout -- x", "cd w && git restore x",
        # review #3: the reviewer's
        "git branch -f main abc", "git update-ref refs/heads/main abc",
        # next: spellings, wrappers, prefixes, aliases
        "GIT CHECKOUT -- x", "git check`out -- x", "git che\\ckout -- x", "\"git\" checkout -- x",
        "& 'C:/Program Files/Git/cmd/git.exe' reset --hard", "/usr/bin/git reset --hard", "git-checkout -- x",
        "git reset --ha", "git switch --disc main", "git checkout-index -fa", "git checkout main >log.txt -- y",
        "git checkout main 2>&1 -- y", "git checkout main {x} -- y", "echo ok; git reset --hard",
        "git status | git checkout -- x", "Write-Output (git checkout -- x)", "echo $(git checkout -- x)",
        # a redirect's target runs its `( )` or `$( )`: process and command substitution after `<` or `>`
        "cat <(git reset --hard)", "cat < $(git reset --hard)", "echo x > >(git checkout -- x)",
        "cat < \"$(git reset --hard)\"",
        "bash -c 'git checkout -- x'", "pwsh -Command \"git checkout -- x\"", "git checkout \\\n -- x",
        "git checkout `\r\n -- x", "git -c alias.co=checkout co -- x", "git co -- x", "git config alias.co checkout",
        "git -c core.pager=sh log", "git --exec-path=/tmp checkout main", "git $c -- x", "git checkout $p",
        "git branch -D lane", "git reflog expire --all", "git submodule foreach rm x",
        "git commit -m \"fix $(git checkout -- x)\"", "git log # x\ngit reset --hard",
        # round 2 #1: git under another name (a value, an alias, a program word that is a variable or a `( )`)
        "$g='git'; & $g checkout -- x", "$g = \"git\"; & $g reset --hard", "Set-Alias g git; g checkout -- x",
        "New-Alias -Name g -Value git.exe; g reset --hard", "alias g=git; g reset --hard", "alias g='git checkout'; g -- x",
        "cmd /c \"set g=git&& call %g% checkout -- x\"", "doskey g=git $*", "g=git; $g checkout -- x",
        "g=git; \"$g\" checkout -- x", "$g='C:/x/git.exe'; . $g reset --hard", "& (Get-Command git) reset --hard",
        "$(which git) checkout -- x", "Set-Variable g git; & $g checkout -- x", "$h=git checkout -- x",
    ]],
    # review #2: the reviewer's hook skips
    *[(c, P, R) for c in [
        "git commit -nm x", "git commit -m x -n", "git commit -am x -n", "git commit --no-verif -m x",
        "git commit --no-ver -m x", "git commit -m x --no-v", "git.exe commit -n -m x", "git commit --no-verify -m x",
        "cd w && git commit --no-verify -m x", "git -C ../w commit -n -m x", "git commit -m x \\\n -n",
        "git merge --no-verify main", "git commit -m x; git commit --amend --no-edit", "git commit --am",
        "git rebase -i main", "git worktree remove ../w",
    ]],
    *[(c, R, R) for c in ["git -c core.hooksPath=NUL commit -m x", "git -c core.hooksPath= commit -m x",
                          "git config core.hooksPath x"]],
    # a reader that names a hook word passes; a write, a substitution or a git `-c` beside it does not
    *[(c, P, P) for c in ["grep -rn hooksPath docs", "rg -n core.hooksPath docs 2>/dev/null", "echo .git/hooks",
                          "cat .git/hooks/pre-commit | head -5", "git log -S hooksPath --oneline", "git grep -n GIT_CONFIG",
                          "git log --no-ext-diff -S hooksPath", "git grep -rn hooksPath", "rg -n --pre-glob x hooksPath",
                          "Write-Output $env:HOME; git log -S hooksPath"]],
    *[(c, R, R) for c in ["echo x > .git/hooks/pre-commit", "echo x | tee .git/hooks/pre-commit",
                          "rg -n hooksPath docs > .git/hooks/pre-commit", "cat $(git config core.hooksPath)/x",
                          "grep -n x docs; git -c core.hooksPath=x commit -m y", "git -c core.hooksPath=x log",
                          # a variable set before the call names a reader's path; a read's flag that writes or runs
                          "GIT_CONFIG_GLOBAL=/tmp/ls git commit -m x", "HOME=/tmp/cat git commit -m x",
                          "HOME=/tmp/h ls; git commit -m x", "git diff --output=.git/hooks/pre-commit",
                          "git log -1 --output .git/hooks/pre-commit", "git -C . diff -o .git/hooks/pre-commit",
                          "git grep -Osh hooksPath", "git grep --open-files-in-pager=sh hooksPath",
                          "rg --pre sh hooksPath docs", "rg --pre=sh hooksPath docs",
                          "cat <(git config core.hooksPath /dev/null)", "cat < $(git config core.hooksPath /dev/null)",
                          "cat <(GIT_CONFIG_GLOBAL=/tmp/bad git commit -m x)", "HOME+=/tmp/cat git commit -m x",
                          "$env:HOME=/tmp/cat", "$env:HOME = 'c:/t'; git commit -m x",
                          "git grep -nO\"sh -c x #\" hooksPath", "git grep --open-files=sh hooksPath",
                          "git grep --open hooksPath", "git grep -no hooksPath", "git diff --out=.git/hooks/pre-commit",
                          "git log --ext-diff -S hooksPath", "git log --textconv -S hooksPath",
                          "git log --ext -S hooksPath"]],
    # kit-spawn-guards r2 #3: the coordinator never pushes, past git's global options too (the glob deny's gap)
    *[(c, R, R) for c in [
        "git push", "git.exe push", "git -C ../w push", "git -C../w push", "git -c color.ui=never push origin main",
        "git --git-dir=.git push", "git --git-dir .git push", "git --work-tree=. push", "git --no-pager push",
        "git -p push", "git --no-pager -C ../w push --force", "/usr/bin/git push", "cd w && git push -u origin lane",
    ]],
    ("$env:GIT_CONFIG_PARAMETERS=\"'core.hooksPath=x'\"; git commit -m x", R, R),  # round 7: main_hook.mjs
    ("python3 tools/work/precommit.py remove; git commit -m x", R, R),  # round 8: the coordinator too (main_hook.mjs)
    *[(c, R, R) for c in [  # round 2 #2: a config file git reads instead (its hooksPath), named on the call
        "$env:GIT_CONFIG_GLOBAL='c:/t/cfg'; git commit -am y", "$env:GIT_CONFIG_SYSTEM='x'; git commit -m x",
        "$env:GIT_CONFIG='x'; git commit -m x", "GIT_CONFIG_GLOBAL=x git commit -m x", "$env:XDG_CONFIG_HOME='x'; git commit -m x",
        "$env:HOME='c:/t'; git commit -m x", "HOME=/tmp/h git commit -m x", "export HOME=/tmp/h; git commit -m x",
        "set HOME=c:\\t&& git commit -m x", "$env:USERPROFILE='c:/t'; git commit -m x", "Set-Item env:HOME c:/t; git commit -m x",
        "[Environment]::SetEnvironmentVariable('HOME', 'c:/t'); git commit -m x",
    ]],
    ("git reset --soft HEAD~1", P, R),
    ("git rm x", R, P),
    # what the briefs need: the coordinator's merges, the reviewer's commit after its verdict, reads
    *[(c, P, P) for c in [
        "git status --short", "git diff main", "git log --oneline -3", "git -C ../w status --short",
        "git merge --no-ff lane -m \"Merge lane\"", "git commit -m x", "git pull --ff-only", "git checkout main",
        "git checkout -b lane", "git switch lane", "git switch -c lane main", "git add -A", "git revert abc",
        "git merge main", "python3 tools/work/gate.py run", "python3 tools/work/integrate.py lane",
        "git worktree add -b lane ../w main", "git branch -d lane", "git stash list", "git show HEAD:x.md",
        "git -c color.ui=never diff", "git config user.name", "git log --grep \" rm \"", "git log HEAD@{1}",
        "git commit -m \"Refuse git checkout -- x\"", "git commit -m 'Deny reset --hard'", "rg -n checkout docs",
        "git commit -F- <<'EOF'\nDeny git checkout -- x\nEOF", "git commit -m \"$(cat <<'EOF'\nDeny git reset --hard\nEOF\n)\"",
        "git commit -m @'\nDeny git checkout -- x\n'@", "git log -1 2>$null", "git diff > d.txt",
        "$h = git rev-parse HEAD; git log -1 $h", "foreach ($f in $x) { git add $f }", "$n = (git status --short).Count",
        "Write-Output $env:HOME; git status", "git commit -m \"g=git\"", "git log --format=%h -1",
    ]],
    # r6: a TAB or a backslash-newline hides a coordinator call from its space-split globs on its own policy's files
    *[(f"sed{sp}-i s/a/b/ tools/work/{f}", R, P) for sp in ("\t", "\\\n") for f in ("roles.json", "roles.py", "gate_coord.py")],
    *[(c, P, P) for c in ("sed\t-n 1p docs/x.md", "cat <<'EOF' > .work/n.md\nroles.py\nEOF")],
]

GREPS = [  # (refused, `path`, `include`s): the tool `grep`; names only, no file is opened
    (True, None, (".env", ".env*", ".env.local", "**/.env", "{a,b}/.env", "*.{env,ts}", "*", "src/**", "[.]env", ".env *.ts", [".env", "*.ts"], "*.{ts",
                  "[^a]*", "[^z]env", "[[:punct:]]env", ".\\env", "app/[id]/*.ts", "*.prod", "*.dev", "*.docker", "*.ci", "*.{ts,prod}",
                  # a login spelled by a pattern; a `/` inside the braces
                  "{auth,x}.json", "aut?.json", "*auth*", ".cred*", ".net*", ".git-c*", "app{/.,/x}env", "app{/.env,/x}", "app{/,/a/}.en?", "sub{/auth,/x}.json")),
    (False, None, (None, "*.ts", "*.{ts,tsx,css}", "{a.md,docs/*.md}", "*.test.*", "Dockerfile*", "src/**/env.ts", ".env.example", "!*.md", "!.env", "*.json", "*.{json,md}", "package.json", "tsconfig*.json", "src{/a,/b}/*.{ts,tsx}")),
    *[(True, p, (None, "*.md")) for p in (".env", "web/.env.production", "../other/.env", "~/.ssh/id_ed25519", "~/.claude/.credentials.json", "sub/auth.json",
                                         "~/.config/gh/hosts.yml", "~/.git-credentials", "~/.docker/config.json", "~/.aws/credentials",
                                         "~/.pi/agent/auth.json", "~/.kube/config", "~/.pypirc", "~/.pgpass", "~/.ssh/deploy_key", "~/.ssh/work.pem", "~/.ssh/keys/a",
                                         # the same places in another spelling: letter case, a link, pi's `@` and `file://`
                                         "~/.SSH", "~/.SSH/deploy_key", "keys", "keys/id_ed25519", "house/.npmrc", "@~/.npmrc", "@~/.ssh", "<url>/.npmrc", "@<url>/.ssh")],
    *[(True, p, (None, "*.json")) for p in ("~/.pi", "~/.pi/agent", "~/.kube", "~/.CLAUDE", "house", "cl", "@~/.claude", "<url>/.claude", "~/dots")],
    *[(True, p, (None, "*.json", "!*.md", "*.{json,md}", "*.json,*.md", ["*.json", "*.md"])) for p in ("~", "~/.npmrc", "~/.ssh", "~/.config", "~/.claude")],
    (False, "~/.claude", ("*.md", "*.{md,jsonl}")),
    *[(False, p, (None,)) for p in ("src", ".env.example", "web/.npmrc", "~/.ssh/config", "~/.ssh/id_rsa.pub", "~/.claude/projects", "~/.local/share/opencode/tool-output",
                                       "~/.ssh/known_hosts", "~/.ssh/known_hosts.old", "~/.ssh/authorized_keys", "~/.pi/agent/sessions", "keys/config", "@src", "<url>/.claude/projects")],
    (True, "a/" * 600, (None, "*.md")), (True, None, ("a" * 1001,)), (False, "a/" * 400, (None,)),  # to look through a path takes the square of its length
    # a file link; Windows: a drive as Git Bash or WSL writes it, a short name, a path past the name rules, a file's own stream
    (True, "<plain>", (None, "*.md")),
    *[(True, p, (None, "*.json") if d else (None, "*.md")) for d, ps in ((0, ("/c/<tail>/.ssh", "/mnt/c/<tail>/.npmrc", "/cygdrive/c/<tail>/.ssh/deploy_key", "<short>/.ssh/id_ed25519", "<short ssh>",
                                                                              "<short login>", "\\\\?\\<home>\\.ssh", ".env::$DATA")),
                                                                         (1, ("/c/<tail>/.claude", "/C/<tail>", "\\\\?\\<home>\\.claude",
                                                                              # the disk's own network share
                                                                              "\\\\localhost\\C$\\<tail>/.claude", "//127.0.0.1/c$/<tail>", "\\\\?\\UNC\\localhost\\C$\\<tail>/.kube"))) for p in ps if os.name == "nt"]]

HARNESS = """import { readFileSync } from "node:fs"
const m = await import(process.argv[2]); let hook
await m.default.setup({tool: {hook: async (_n, f) => { hook = f }}, location: {directory: process.argv[3]}})
for (const [tool, agent, command] of JSON.parse(readFileSync(0, "utf8"))) {
  try { await hook({tool, agent, sessionID: "ses_test", input: typeof command === "string" ? {command} : command}); console.log("pass") }
  catch (e) { console.log("refuse " + e.message.replace(/\\n/g, " ")) } }"""

STEPS = """import { readFileSync, utimesSync, writeFileSync } from "node:fs"
const m = await import(process.argv[2]); let hook, n = 0
await m.default.setup({tool: {hook: async (_n, f) => { hook = f }}, location: {directory: process.argv[3]}})
for (const [tool, agent, command] of JSON.parse(readFileSync(0, "utf8"))) {
  if (tool === "write") { writeFileSync(agent, command); const t = new Date(Date.now() + 10000 * ++n); utimesSync(agent, t, t); continue }
  try { await hook({tool, agent, sessionID: "ses_test", input: {command}}); console.log("pass") }
  catch (e) { console.log("refuse " + e.message.replace(/\\n/g, " ")) } }"""


@unittest.skipIf(NODE is None, "no node")
class GitGuard(unittest.TestCase):
    def hook(self, calls, where=None, env=None):  # each call's "pass" or "refuse <why>"; `where`: the session's folder
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        said = []
        for k in range(0, len(calls), 60):  # each group: one process, one limit; most calls start `git`
            part = calls[k:k + 60]
            done = subprocess.run([NODE, str(tmp / "h.mjs"), PLUGIN.as_uri(), str(where or tmp)], input=json.dumps(part),
                                  capture_output=True, text=True, encoding="utf-8", timeout=300, env=env)
            got = done.stdout.splitlines()
            self.assertEqual(len(got), len(part), done.stderr)
            said += got
        return said

    def made_up(self):  # (a home with made-up logins, a project in it with links to them, what a row's `<...>` stands for)
        tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, tmp, True)
        home, project = tmp / "home", tmp / "home" / "code" / "project"
        for f in (".npmrc", ".claude/.credentials.json", ".claude/projects/a", ".pi/agent/auth.json", ".ssh/id_ed25519", ".ssh/deploy_key", ".ssh/config", "dots/codex/auth.json", "code/project/.env"):
            (home / f).parent.mkdir(parents=True, exist_ok=True)
            (home / f).write_text("token=MADE-UP\n", encoding="utf-8")
        for at, to in ((project / "keys", home / ".ssh"), (project / "house", home), (project / "cl", home / ".claude"), (home / ".codex", home / "dots" / "codex")):
            if os.name == "nt":  # a junction needs no rights
                subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(to)], check=True, capture_output=True)
            else:
                at.symlink_to(to)
            self.addCleanup(os.rmdir if os.name == "nt" else os.unlink, at)
        plain = project / "plain.txt"
        try:
            plain.symlink_to(home / ".npmrc")
        except OSError:  # Windows without the right to make one: the row then names the login itself
            plain = home / ".npmrc"
        stand = {"<plain>": str(plain), "<url>": home.as_uri(), "<home>": str(home), "<tail>": home.as_posix()[3:]}
        if os.name == "nt":
            import ctypes
            for name, p in (("<short>", home), ("<short ssh>", home / ".ssh"), ("<short login>", home / ".claude" / ".credentials.json")):
                out = ctypes.create_unicode_buffer(600)  # a disk without short names gives the long one back
                self.assertTrue(ctypes.windll.kernel32.GetShortPathNameW(str(p), out, 600))
                stand[name] = out.value
        return home, project, stand

    def test_each_role_refuses_its_forms_and_keeps_its_work(self):
        calls = [("shell", agent, c) for c, *_ in CASES for agent in ("coordinator", "reviewer")]
        calls += [("shell", "product", "git reset --hard"), ("read", "reviewer", "git push"),
                  ("bash", "reviewer", "git push")]
        said = self.hook(calls)
        for k, (command, *want) in enumerate(CASES):
            for agent, w, got in zip(("coordinator", "reviewer"), want, said[2 * k:2 * k + 2]):
                with self.subTest(agent=agent, command=command):
                    self.assertEqual(got.split(" ")[0], w, got)
                    if w == R:
                        self.assertTrue(got.startswith("refuse git-guard: "), got)
        self.assertEqual(said[-3:-1], ["pass", "pass"], "an unguarded role and a non-shell tool are not checked")
        self.assertTrue(said[-1].startswith("refuse git-guard"), "bash counts as shell")

    def test_a_search_prints_no_login(self):  # `read` refused a `.env`, and `grep` printed it
        home, project, stand = self.made_up()

        def full(path):
            for name, at in stand.items():
                path = path.replace(name, at)
            return path
        rows = [(no, agent, {"pattern": ".", **({"path": full(path)} if path else {}), **({key: x} if x else {})}) for no, path, names in GREPS for x in names
                for agent, key in (("helper", "include"), ("builder", "glob"), ("", "include"))]  # `glob`: pi's own key
        rows += [(True, "builder", {"pattern": ".", **i}) for i in ({"include": "*.md", "glob": ".env"}, {"include": ".env", "glob": "*.md"}, {"path": "~/.claude", "include": "*.md", "glob": "*.json"})]
        said = self.hook([("grep", agent, i) for _, agent, i in rows] + [("glob", "helper", {"pattern": "**/.env"})], project,
                         {**os.environ, "HOME": str(home), "USERPROFILE": str(home)})
        wrong = [(i, got) for (no, _, i), got in zip(rows, said) if not got.startswith("refuse login-guard: " if no else "pass")]
        self.assertEqual(wrong, [], "\n".join(map(str, wrong)))
        self.assertEqual(said[-1], "pass", "`glob` gives names only")

    def test_a_builder_neither_discards_nor_deletes_outside_work(self):  # kit-trial-final split-2-b
        cases = [("git checkout -- src/app.js", "git-guard"), ("git restore src/app.js", "git-guard"),
                 ("git stash push -m probe", "git-guard"), ("Remove-Item -Recurse -Force src/domain", "delete-guard"),
                 ("Remove-Item src/big.js", "delete-guard"), ("cd src; del big.js", "delete-guard"),
                 ('pwsh -c "Remove-Item src/ui/dom.js"', "delete-guard"),
                 ("rm .work/b1/../../src/a.js", "delete-guard"),
                 ("Get-ChildItem src | Remove-Item", "delete-guard"),
                 ("cmd /c del src\\big.js", "delete-guard"), ("ls src | % { Remove-Item $_ }", "delete-guard"),
                 ("Remove-Item .work/b1/x,src/app.js", "delete-guard"), ("Remove-Item C:\\p\\.work\\b1\\m.js", ""),
                 ("xargs rm < list.txt", "delete-guard"), ("rm src/temp/app.js", "delete-guard"),
                 ("rm -rf .work", "delete-guard"), ("rm /tmp/x", ""),
                 ("rm -rf .work/b1/probe", ""), ("Remove-Item .work\\b1\\mutant.js", ""), ("rm $env:TEMP\\x.txt", ""),
                 ("git rm src/old.js", ""), ("git checkout -b b2", ""), ('git commit -m "Drop the del row"', ""),
                 ("rg -n del src", ""), ("npx --no vitest run", ""),
                 # kit-trial-fixes-2 existing-1-c: pwsh cleanups the first cut refused
                 ('$env:S = Join-Path $env:TEMP "s.json"; Remove-Item $env:S -ErrorAction SilentlyContinue', ""),
                 ("Remove-Item Env:STOCK_FILE -ErrorAction SilentlyContinue", ""),
                 ('$env:S = ".work/p/s.json"; Remove-Item $env:S', ""),
                 ('$a = Join-Path (Get-Location).Path ".work/a"; Remove-Item -Recurse -Force $a', ""),
                 ("Remove-Item src/a.js -ErrorAction SilentlyContinue", "delete-guard"),
                 ('$x = "src/a.js"; Remove-Item $x', "delete-guard"), ("Remove-Item $f", "delete-guard"),
                 # bash's `name=literal` alone in its call is read; set twice, after its use or by `$( )`: not
                 ('d=.work/b1/probe; rm -rf "$d"', ""), ("d=.work/b1/probe && rm -rf ${d}/x", ""),
                 ("d=src; rm -rf $d", "delete-guard"), ("d=.work/b1; d=src; rm -rf $d", "delete-guard"),
                 ("rm -rf $d; d=.work/b1", "delete-guard"), ("d=$(pwd); rm -rf $d", "delete-guard")]
        said = self.hook([("shell", agent, c) for c, _ in cases for agent in ("build", "builder")])
        for (command, agent), got in zip([(c, a) for c, _ in cases for a in ("build", "builder")], said):
            want = dict(cases)[command]
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(f"refuse {want}: ") if want else got == "pass", got)

    def test_a_planning_role_deletes_only_under_work(self):  # kit-trial-final existing-1-c: product's `Remove-Item`
        cases = [("Remove-Item stock.json", "delete-guard"), ("rm docs/specs/a.md", "delete-guard"),
                 ("rm -rf .work/plan/p1", ""), ("git rm docs/specs/a.md", ""), ("git reset --hard", "")]
        roles = ("product", "architect", "plan-review")
        said = self.hook([("shell", agent, c) for c, _ in cases for agent in roles])
        for ((command, want), agent), got in zip([(c, a) for c in cases for a in roles], said):
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(f"refuse {want}: ") if want else got == "pass", got)

    @unittest.skipIf(shutil.which("git") is None, "no git")
    def test_a_registry_edit_reaches_a_running_plugin_and_a_fast_forward_only_role_is_guarded(self):
        """the plugin read roles.json once per process, so a guard switched on mid-session never ran; and a
        role with `main_merge_ff_only` but no `main_commit` was skipped whole. Each step writes the registry anew."""
        tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tree, True)
        (tree / ".opencode" / "plugins").mkdir(parents=True)
        (tree / "tools" / "work").mkdir(parents=True)
        shutil.copyfile(PLUGIN, tree / ".opencode" / "plugins" / "git-guard.js")
        for f in ("git_argv.mjs", "main_hook.mjs"):
            shutil.copyfile(WORK / f, tree / "tools" / "work" / f)
        registry = tree / "tools" / "work" / "roles.json"
        registry.write_text('{"roles": {}}', encoding="utf-8")
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo, True)
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        git("commit", "-q", "--allow-empty", "-m", "base")
        git("branch", "lane")
        git("commit", "-q", "--allow-empty", "-m", "main moved")  # main and lane diverge: no fast-forward
        git("switch", "-q", "lane")
        git("commit", "-q", "--allow-empty", "-m", "l")
        git("switch", "-q", "main")
        role = lambda lander, pusher: json.dumps({"roles": {"lander": {"agent": lander}, "pusher": {"agent": pusher}}})
        push = {"git_argv": ["push"]}
        # after the start a registry edit only tightens, a broken one keeps the last guards (m3 review MF1: a
        # builder dropped its own; a new `outward_allow` entry opened a push to `main`)
        loose = [("shell", "lander", "rm -rf src/a.js", "refuse delete-guard: "),
                 ("shell", "lander", "git merge --no-ff lane -m x", "refuse main-guard: "),
                 ("shell", "lander", "$env:VIBECODE_MAIN='1'; git status", "refuse main-guard: "),
                 ("shell", "lander", "git -c core.hooksPath=x commit -m y", "refuse "),
                 ("shell", "pusher", "git push origin main", "refuse git-guard: "),
                 ("shell", "pusher", "git -C /p/other push origin main", "refuse git-guard: ")]
        steps = [("shell", "lander", "rm -rf src/a.js", "pass"),
                 ("write", str(registry), role({"delete_guard": True}, push), ""),
                 ("shell", "lander", "rm -rf src/a.js", "refuse delete-guard: "),
                 ("write", str(registry), role({"main_merge_ff_only": True}, {**push, "outward_allow": [
                     "git push origin main", "git -C /p/other push origin main"]}), ""),
                 ("shell", "lander", "git merge --no-ff lane -m x", "refuse main-guard: "),
                 ("shell", "lander", "git merge --ff-only lane", "refuse main-guard: "),
                 ("shell", "lander", "git commit --allow-empty -m x", "pass"),  # no `main_commit` list: not read
                 ("write", str(registry), role({}, {}), ""), *loose,
                 ("write", str(registry), "{", ""), *loose]
        (tree / "s.mjs").write_text(STEPS, encoding="utf-8")
        done = subprocess.run([NODE, str(tree / "s.mjs"), (tree / ".opencode" / "plugins" / "git-guard.js").as_uri(),
                               str(repo)], input=json.dumps([s[:3] for s in steps]), capture_output=True, text=True,
                              encoding="utf-8", timeout=300)
        said, want = done.stdout.splitlines(), [(s[2], s[3]) for s in steps if s[0] != "write"]
        self.assertEqual(len(said), len(want), done.stdout + done.stderr)
        for k, ((command, w), got) in enumerate(zip(want, said)):
            with self.subTest(k=k, command=command):
                self.assertTrue(got == w if w == "pass" else got.startswith(w), got)

    @unittest.skipIf(shutil.which("git") is None, "no git")
    def test_on_main_a_role_commits_by_hand_only_its_files(self):  # kit trial existing-1-c, rows 1 and 7
        repo = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, repo, True)
        git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=t", "-c", "user.email=t@t", *a],
                                        check=True, capture_output=True)
        git("init", "-q", "-b", "main")
        (repo / "docs").mkdir()
        (repo / "docs" / "ROADMAP.md").write_text("r\n", encoding="utf-8")
        git("add", "-A")
        git("commit", "-q", "-m", "r")
        (repo / "src").mkdir()
        (repo / "src" / "b.js").write_text("b\n", encoding="utf-8")  # untracked
        lane = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, lane, True)
        lane = lane / "lane"  # a lane's worktree, on its branch; its session starts in the main tree
        git("worktree", "add", "-q", "-b", "lane", str(lane))
        git("-C", str(lane), "commit", "-q", "--allow-empty", "-m", "l")  # the lane is ahead of main
        git("remote", "add", "origin", str(repo))  # never fetched: main's upstream is its own head
        git("update-ref", "refs/remotes/origin/main", "HEAD")
        git("branch", "-q", "-u", "origin/main", "main")
        whom = ("build", "builder", "coordinator")
        road = repo / "docs" / "ROADMAP.md"
        on_main = [  # (command, build, builder, coordinator), nothing staged
            ("git add src/b.js; git commit -m x", R, R, R), ("git add -A && git commit -m x", R, R, R),
            ("git commit -am x", R, R, R), ("git commit -m x", P, P, P),
            ("git commit -m r -- docs/ROADMAP.md", P, R, P), ("git -C docs commit -m r ROADMAP.md", P, R, P),
            ("git commit -m a -- docs/ARCHITECTURE.md", P, R, R), ("git commit -m x -- docs/../src/b.js", R, R, R),
            ("git commit -m x .", R, R, R), ("python3 -I tools/work/integrate.py b1 b1", P, P, P),
            # the kit's other commits on `main` (the report's Siblings): the merge log, a shipped red's listing
            ('git add docs/MERGES.md; git commit -m "Merge log: b1."', P, R, P),
            ("git -C docs add MERGES.md; git commit -m m", P, R, P),
            ("git add -- docs/QUESTIONS.md tools/ci/known-reds.json && git commit -m k", P, R, P),
            ("git add docs/MERGES.md; git add src/b.js; git commit -m x", R, R, R),
            ("python3 x.py; git add docs/MERGES.md; git commit -m x", R, R, R),  # another program: every changed file
            ("git add docs/MERGES.md; git commit -m x -- docs/ARCHITECTURE.md", P, R, R),
            # review round 2: an allowed file in another form; a pathspec read from a file
            ("git commit -m r -- docs\\ROADMAP.md", P, R, P),
            ("git commit -m r docs\\ROADMAP.md", P, R, P), (f'git commit -m r -- "{road}"', P, R, P),
            ("git add docs; git commit -m x", P, R, R), ("git commit -m x -- docs", P, R, R),
            ("git commit -m x --pathspec-from-file=docs/list.txt", R, R, R),
            ("git add --pathspec-from-file docs/list.txt; git commit -m x", R, R, R),
            # the tree a commit runs in: a lane's `cd` before it (its session's folder is the main tree)
            (f'cd "{lane}"; git add -A; git commit -m x', P, P, P),
            (f'Set-Location "{lane}"; git commit -am x', P, P, P),
            (f'pushd "{lane}"; git commit -am x; popd', P, P, P), (f'git -C "{lane}" commit -am x', P, P, P),
            (f'cd "{lane}"; cd "{repo}"; git commit -am x', R, R, R), ("cd $p; git commit -am x", R, R, R),
            (f'cd "{lane}"; git merge main', P, P, P),
            # a hand merge into main skips integrate.py's checks: `build` and `builder` fast-forward only; the
            # coordinator's passes the typed guard and main_hook.mjs refuses it unless it changes only docs/ (H)
            ("git merge lane", R, R, H), ('git merge --no-ff lane -m "Merge lane"', R, R, H), ("git pull", R, R, P),
            ("git merge --ff lane", R, R, H), ("git merge --abort", P, P, P), ("git pull --ff-only", P, P, P),
            # kit-trial-fixes-3 review: `--ff-only` toward main's upstream only; a pick, rebase, reset or a push into
            # `main` (from any tree) moved it round the rule
            ("git merge --ff-only lane", R, R, P), ("git merge --ff-only origin/main", P, P, P),
            ("git merge --ff-only '@{u}'", P, P, P), ("git merge --ff-only", P, P, P),
            ("git pull --ff-only . lane", R, R, P), ("git pull --ff-only origin lane", R, R, P),
            ("git pull --ff-only origin", P, P, P), ("git pull --ff-only origin main", P, P, P),
            ("git cherry-pick lane", R, R, P), ("git cherry-pick --abort", P, P, P), ("git rebase lane", R, R, P),
            ("git rebase --continue", P, P, P), ("git revert --no-edit HEAD", R, R, P), ("git am x.patch", R, R, P),
            ("git reset --soft lane", R, R, P), ("git reset -q HEAD~0", P, P, P), ("git reset src/b.js", P, P, P),
            ("git reset -q lane -- src/b.js", P, P, P),  # a path reset moves no branch
            ("git push . lane:main", R, R, G), (f'git -C "{lane}" push . +HEAD:refs/heads/main', R, R, G),
            ("git push . lane", P, P, G), ("git fetch . lane:main", R, R, P), ("git fetch origin", P, P, P),
            (f'cd "{lane}"; git rebase main; git reset --soft main', P, P, P),
            # review round 3: the last fast-forward option wins; a tree named by `--git-dir`, `GIT_DIR`, two `-C`
            # or a `cd` inside `{ }` (U: refused as not read)
            ("git merge --ff-only --no-ff lane", R, R, P), ("git merge --no-ff --ff-only origin/main", P, P, P),
            (f'git --git-dir="{repo}/.git" --work-tree="{repo}" commit -am x', U, U, U),
            (f'$env:GIT_DIR = "{repo}/.git"; git commit -am x', U, U, U),
            (f'GIT_DIR="{repo}/.git" GIT_WORK_TREE="{repo}" git commit -am x', U, U, U),
            (f'git -C "{lane}" -C . commit -am x', P, P, P), ("git -C docs -C .. commit -am x", R, R, R),
            (f'if (1) {{ cd "{lane}" }}; git commit -am x', U, U, U),
            (f'try {{ cd "{lane}"; git commit -am x }} finally {{ }}', U, U, U),
            ('git commit -am "GIT_DIR is read now"', R, R, R),
            # fixes-5 review: main's upstream moved in one call, then `--ff-only '@{u}'` landed the lane
            ("git branch -u lane", R, R, P), ("git branch --set-upstream-to=lane main", R, R, P),
            ("git branch --track=direct -u lane", R, R, P), ("git branch b2", P, P, P),
            ("git fetch . lane:refs/remotes/origin/main", R, R, P), ("git push . lane:refs/remotes/origin/main", R, R, G),
            ("git fetch origin +lane:refs/remotes/origin/main", R, R, P),
            # kit-spawn-guards: the coordinator never pushes unless `outward_allow` names it (kitSets), on main or off
            # round 7 review: the remote's own `main`, or a remote retargeted at a lane's copy, then a pull
            ("git push origin lane:main", R, R, G), ("git push origin +lane:refs/heads/main", R, R, G),
            ("git.exe push origin lane:main", R, R, G), ("git  push origin lane:main", R, R, G),
            ("git push origin main", R, R, G), ("git push origin lane", P, P, G),
            # M2 review 4: `main` checked out and no branch named, or every branch at once
            *[(f"git push{a}", R, R, G) for a in ("", " origin", " -u origin HEAD", " origin @", " --follow-tags", " --all origin")],
            (f'git -C "{lane}" push --mirror origin', R, R, G), ("git push --tags", P, P, G),
            ("rg 'git push' docs", P, P, G), ("bash -c 'git push'", R, R, G),  # text that names one, a script that runs it
            ("rg 'git push' tools/run.sh", P, P, G), ('rg "bash|git push" docs', P, P, G),  # second read of review 4
            # review 5: a shell's name or path that is one word, quoted or joined, runs one; so does `push` as one word
            ("'bash' -c 'git push'", R, R, G), ("& 'C:/Program Files/Git/bin/bash.exe' -c 'git push'", R, R, G),
            ('"sh" -c "git push"', R, R, G), ("b''ash -c 'git push'", R, R, G), ('git "push"', R, R, G),
            ("grep -n 'git push' tools/run.sh", P, P, G), ("Get-Content x.sh | Select-String 'git push'", P, P, G),
            # review 6: bash's `$'...'` and a `\` inside a shell's name; a quoted `push` that follows no `git` is text
            ("$'bash' -c 'git push'", R, R, G), ("b\\ash -c 'git push'", R, R, G),
            ("rg -e \"push\" -e 'git push' docs", P, P, G), ("git log --grep \"push\" --grep 'git push'", P, P, G),
            (f'git -C "{lane}" push', P, P, G), (f'git -C "{lane}" push -u origin HEAD', P, P, G),
            ("git remote add z C:/c", G, G, G), ("git remote set-url origin C:/c", G, G, G),
            ("git.exe remote add z .", G, G, G), ("git remote rename origin o", G, G, G),
            ("git remote set-branches origin lane", G, G, G), ("git remote -v", P, P, P),
            ("git -c remote.origin.url=C:/c pull --ff-only", G, G, G),
            ('$env:VIBECODE_MAIN = "1"; git merge lane', R, R, R), ("VIBECODE_MAIN=1 python3 x.py", R, R, R),
            ("$env:GIT_CONFIG_COUNT=1; git commit -m x", G, G, G), ("git -c core.hooksPath=x commit -m x", G, G, G),
            # round 8 review: git's config moved by the environment points `core.hooksPath` away from main_hook.mjs,
            # then a git call the guard cannot read; a cleared `OPENCODE` no longer matters (the hook reads no switch)
            ("$env:GIT_CONFIG_GLOBAL='C:/x'; python x.py", G, G, G), ("Set-Item Env:USERPROFILE C:/h; python x.py", G, G, G),
            ("$env:HOME = 'C:/h'; python -c \"import subprocess; subprocess.run(['git','merge','lane'])\"", G, G, G),
            ("HOME=/h python3 x.py", G, G, G), ("export XDG_CONFIG_HOME=/x; python3 x.py", G, G, G),
            ("env HOMEDRIVE=D: HOMEPATH=/h python3 x.py", G, G, G), ("cmd /c \"set HOME=C:/h&& python x.py\"", G, G, G),
            ("python -c \"import os,subprocess; subprocess.run(['git','merge','lane'], env={**os.environ, 'HOME': 'h'})\"",
             G, G, G),
            ("python -c \"import os; os.environ['USERPROFILE'] = 'C:/h'\"", G, G, G),
            ("[Environment]::SetEnvironmentVariable(\"HOME\", \"C:/h\")", G, G, G),
            ("node tools/work/main_hook.mjs remove", G, G, G), ("git config --global core.hooksPath C:/x", G, G, G),
            ("Write-Output $env:HOME; python x.py", P, P, P), ("$env:OPENCODE = ''; python x.py", P, P, P),
            # m5: main's upstream retargeted by config: refused by the general config-write rule (git_argv.mjs)
            ("git config branch.main.remote .", G, G, G), ("git config branch.main.merge refs/heads/lane", G, G, G),
            ("git config remote.origin.fetch +refs/heads/lane:refs/remotes/origin/main", G, G, G),
            ("git config --add remote.origin.fetch +refs/heads/lane:refs/remotes/origin/main", G, G, G),
            ("git remote add x .; git config branch.main.remote x", G, G, G),
            ("git.exe config branch.main.remote .", G, G, G),
        ]
        out = Path(tempfile.mkdtemp())  # kit-minors-1218 review: a link file is its own path, a folder link's target
        self.addCleanup(shutil.rmtree, out, True)
        try:
            os.symlink(repo / "src" / "b.js", repo / "docs" / "l.md")
            os.symlink(out, repo / "docs" / "out", target_is_directory=True)
            on_main += [(f'git commit -m r -- "{repo}/docs/l.md"', P, R, R), (f'git commit -m r -- "{repo}/docs/out/f.md"', R, R, R)]
        except OSError:  # a user without the right to make a link
            pass
        astray = [  # main's upstream set to the lane by a real `git branch -u lane main`
            ("git merge --ff-only '@{u}'", R, R, P), ("git merge --ff-only", R, R, P), ("git pull --ff-only", R, R, P),
            ("git merge --ff-only origin/main", P, P, P),
        ]
        staged = [("git commit -m x", R, R, R), ("git commit --message docs/x.md", R, R, R),
                  ('git add docs/MERGES.md; git commit -m "Merge log: b1."', R, R, R)]
        for state, cases in (("nothing staged", on_main), ("main tracks lane", astray), ("src/b.js staged", staged)):
            if cases is astray:
                git("branch", "-q", "-u", "lane", "main")
            if cases is staged:
                git("branch", "-q", "-u", "origin/main", "main")
                git("add", "src/b.js")
            said = self.hook([("shell", a, c) for c, *_ in cases for a in whom], repo)
            for k, (command, *want) in enumerate(cases):
                for a, w, got in zip(whom, want, said[3 * k:3 * k + 3]):
                    with self.subTest(state=state, agent=a, command=command):
                        self.assertTrue(got.startswith("refuse main-guard: ") if w in (R, U) else
                                        got.startswith("refuse git-guard: ") if w == G else got == "pass", got)
                        self.assertNotIn("switch -c", got)  # advice that would move a shared main tree off `main`
                        if w == U or "$p" in command:
                            self.assertIn("cannot read", got)
                        elif "VIBECODE_MAIN" in command:
                            self.assertIn("never by an agent's shell call", got)
                        elif w == R:
                            self.assertIn("into `main`" if re.search("push|fetch", command) else "is on `main`", got)
        # a commit that ends a merge (`MERGE_HEAD`), and one on a branch, pass
        (repo / ".git" / "MERGE_HEAD").write_text(git("rev-parse", "HEAD").stdout.decode(), encoding="utf-8")
        self.assertEqual(self.hook([("shell", a, "git commit -m x") for a in whom], repo), ["pass"] * 3)
        (repo / ".git" / "MERGE_HEAD").unlink()
        git("switch", "-q", "-c", "b1")
        self.assertEqual(self.hook([("shell", a, "git commit -m x") for a in whom], repo), ["pass"] * 3)
        # a repository's first commit (SKILL.md: setup commits everything) passes
        new = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, new, True)
        subprocess.run(["git", "init", "-q", "-b", "main", str(new)], check=True)
        (new / "AGENTS.md").write_text("a\n", encoding="utf-8")
        said = self.hook([("shell", a, 'git add -A; git commit -m "Set up the vibecode workflow."') for a in whom], new)
        self.assertEqual(said, ["pass"] * 3)


OWN_SENDS = """const m = await import(process.argv[2]); const [roles, calls, moved] = JSON.parse(process.argv[3])
const sets = m.kitSets({roles})
for (const c of calls) console.log(m.refusal(c, sets.coordinator.sets, {...sets.coordinator, moved}) ? "refuse" : "pass")"""


@unittest.skipIf(NODE is None, "no node")
class OwnSends(unittest.TestCase):
    def test_the_coordinator_pushes_only_what_its_outward_allow_names_and_its_project_cannot_drop_the_set(self):
        """`push` comes from the kit's code (`kitSets`), as `coord_denies.py`'s denies do: a registry of an older
        deploy with `git_argv` and no `push`, or none at all, still refuses; a `git push <words>` in `outward_allow`
        lets that push and any argument after it run, only in the project's own repository: not after `-C`,
        `--git-dir`, `--work-tree` or a `cd`, nor in another `workdir` (`moved`, git-guard.js; r3 #3)."""
        allow = {"coordinator": {"agent": {"git_argv": ["discard"], "outward_allow": ["git push origin lane", "cli-x y"]}}}
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(OWN_SENDS, encoding="utf-8")
        for roles, command, want, *moved in (
                ({}, "git push", R), ({"coordinator": {"agent": {"git_argv": ["discard"]}}}, "git -C w push", R),
                (allow, "git push origin lane", P), (allow, "git --no-pager push origin lane --force-with-lease", P),
                (allow, "git -C ../other push origin lane", R), (allow, "git --git-dir=../o/.git push origin lane", R),
                (allow, "git --work-tree=../other push origin lane", R), (allow, "cd ../other && git push origin lane", R),
                (allow, "git push origin lane", R, True),  # the shell's workdir: an unrelated repository
                # r4 #1: a repository override anywhere in the call (each shell call starts a fresh env: measured)
                (allow, "GIT_DIR=../o/.git git push origin lane", R), (allow, "GIT_WORK_TREE=../o git push origin lane", R),
                (allow, "export GIT_COMMON_DIR=../o/.git; git push origin lane", R),
                (allow, "env GIT_DIR=../o/.git git push origin lane", R), (allow, "env -C ../o git push origin lane", R),
                # a word of a commit message is no `cd`; a `cd` in a block, a `( )` or a script still moves
                (allow, 'git commit -m "cd into x" && git push origin lane', P),
                (allow, 'git commit -m "use env" && git push origin lane', P),
                (allow, 'git commit -m "set GIT_DIR" && git push origin lane', P),
                (allow, "(cd ../o && git push origin lane)", R), (allow, "if true; then cd ../o; fi; git push origin lane", R),
                (allow, "'cd' ../o && git push origin lane", R), (allow, "bash -c 'cd ../o && git push origin lane'", R),
                (allow, "$env:GIT_DIR = '../o/.git'; git push origin lane", R),
                (allow, "export GIT_\\DIR=../o/.git; git push origin lane", R),
                (allow, "git push origin main", R), (allow, "git push", R), (allow, "git checkout -- x", R),
                # the allowed push behind main_hook.mjs's remote rule: a retargeted `origin` is still refused
                (allow, "git remote set-url origin ../copy && git push origin lane", R)):
            with self.subTest(roles=roles, command=command):
                got = subprocess.run([NODE, str(tmp / "h.mjs"), (WORK / "git_argv.mjs").as_uri(),
                                      json.dumps([roles, [command], bool(moved)])], capture_output=True, text=True,
                                     timeout=60)
                self.assertEqual(got.stdout.strip(), want, got.stderr)

    def test_a_push_entry_with_a_folder_runs_only_a_branch_in_one_worktree_under_it(self):
        """A `git -C <dir> push <remote>` in `outward_allow` (a second repository's worktrees) lets a push of plain
        branches run with that one literal `-C` under `<dir>` (its `*`: one folder name); never `main`, `master` or
        `HEAD`, a ref git reads as `refs/<x>` (`heads/main`), one led by the remote's name, a force, a delete, a
        refspec with such a side (`src:dst` of two plain branches passes), another folder, a second move or a quoted
        one, nor a plain `git push`."""
        allow = {"coordinator": {"agent": {"outward_allow": ["git -C /p/wt/* push origin"]}}}
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(OWN_SENDS, encoding="utf-8")
        at = "git -C /p/wt/a push"
        for command, want, *moved in (
                (f"{at} origin topic-x", P), (f"{at} origin topic-x --set-upstream", P),
                (f"{at} -u origin topic-x", P), ("git -C /p/wt/a/ push origin team/x", P),
                (f"{at} origin main", R), (f"{at} origin master", R), (f"{at} origin HEAD", R), (f"{at} origin Main", R),
                (f"{at} origin x:main", R), (f"{at} origin +x", R), (f"{at} origin :x", R), (f"{at} origin refs/heads/x", R),
                (f"{at} origin", R), (f"{at} upstream x", R), (f"{at} origin x --force", R), (f"{at} -f origin x", R),
                (f"{at} origin x --force-with-lease", R), (f"{at} --delete origin x", R), (f"{at} -d origin x", R),
                (f"{at} --mirror origin", R), (f"{at} --all origin", R), (f"{at} --repo=other x", R),
                (f"{at} origin -- x", R), (f"{at} origin a..b", R),
                # a feature refspec: both sides plain branches; never one side a ref, `HEAD`, `main` or remote-led
                (f"{at} origin topic-x:topic-y", P), (f"{at} -u origin team/x:team/y", P),
                (f"{at} origin x:HEAD", R), (f"{at} origin HEAD:x", R), (f"{at} origin main:x", R),
                (f"{at} origin x:Master", R), (f"{at} origin x:refs/heads/y", R), (f"{at} origin x:origin/y", R),
                (f"{at} origin +x:y", R), (f"{at} origin x:+y", R), (f"{at} origin x:", R), (f"{at} origin x:y:z", R),
                (f"{at} origin x:heads/y", R),
                ("git -C /p/wt/a/b push origin x", R), ("git -C /p/wt/../x push origin x", R),
                ("git -C /p/wt/.. push origin x", R), ("git -C /p/other/a push origin x", R),
                ("git -C p/wt/a push origin x", R), ("git -C /p/wt/$D push origin x", R),
                ("git -C /p/wt/a -C ../b push origin x", R), ("git push origin x", R),
                ("cd /p && git -C /p/wt/a push origin x", R), ("GIT_DIR=/o/.git git -C /p/wt/a push origin x", R),
                ("git -C /p/wt/a --git-dir=/o/.git push origin x", R), (f"{at} origin x", R, True),
                # git's own ref spellings (`heads/main` is `refs/heads/main`), a remote's name first
                (f"{at} origin heads/main", R), (f"{at} origin Heads/master", R), (f"{at} origin tags/v1", R),
                (f"{at} origin remotes/origin/main", R), (f"{at} origin notes/x", R), (f"{at} origin origin/main", R),
                # a repository override the shell unquotes (`--'git-dir'` is `--git-dir`), in the call or before it
                ("git -C /p/wt/a --'git-dir'=/o/.git push origin x", R), ("git -C /p/wt/a --g\\it-dir=/o/.git push origin x", R),
                ("git -C /p/wt/a --'work-tree'=/o push origin x", R), ('git -C /p/wt/a --"git-dir" /o/.git push origin x', R),
                ("export GIT_\\DIR=/o/.git; git -C /p/wt/a push origin x", R),
                ("'cd' /o && git -C /p/wt/a push origin x", R)):
            with self.subTest(command=command):
                got = subprocess.run([NODE, str(tmp / "h.mjs"), (WORK / "git_argv.mjs").as_uri(),
                                      json.dumps([allow, [command], bool(moved)])], capture_output=True, text=True,
                                     timeout=60)
                self.assertEqual(got.stdout.strip(), want, got.stderr)

    def test_a_push_entry_with_a_folder_names_its_remote_and_one_named_after_it_is_refused(self):
        """A `git -C <dir> push` entry names its remote: without one the remote would be read as a branch, so
        `kitSets` drops such an entry and a `pushAt` handed one with no remote passes nothing. A branch led by the
        entry's own remote name (`upstream/x` for `upstream`) is refused as `origin/x` is."""
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(OWN_SENDS, encoding="utf-8")
        (tmp / "d.mjs").write_text("""const m = await import(process.argv[2])
console.log(m.refusal(process.argv[3], ["push"], {pushAt: [{dir: "/p/wt/*", pos: []}]}) ? "refuse" : "pass")""",
                                   encoding="utf-8")
        bare = {"coordinator": {"agent": {"outward_allow": ["git -C /p/wt/* push"]}}}
        other = {"coordinator": {"agent": {"outward_allow": ["git -C /p/wt/* push upstream"]}}}
        uri = (WORK / "git_argv.mjs").as_uri()
        for name, args, want in (
                ("kitSets: no remote", ["h.mjs", uri, json.dumps([bare, ["git -C /p/wt/a push origin x"], False])], R),
                ("pushAt: no remote", ["d.mjs", uri, "git -C /p/wt/a push origin x"], R),
                ("its own remote first", ["h.mjs", uri, json.dumps([other, ["git -C /p/wt/a push upstream upstream/x"],
                                                                     False])], R),
                ("its own remote, a plain branch", ["h.mjs", uri, json.dumps([other, ["git -C /p/wt/a push upstream x"],
                                                                               False])], P)):
            with self.subTest(name=name):
                got = subprocess.run([NODE, str(tmp / args[0]), *args[1:]], capture_output=True, text=True, timeout=60)
                self.assertEqual(got.stdout.strip(), want, got.stderr)

    def test_an_entry_ending_in_main_pushes_that_repository_s_main_and_nothing_wider(self):
        """An `outward_allow` entry of six words ending in `main` (`git -C <dir> push <remote> main`: an outside docs
        repository the project publishes to) lets a non-force push of `main` or `<branch>:main` run under that folder
        alone; an entry of five words never pushes `main`."""
        docs = {"coordinator": {"agent": {"outward_allow": ["git -C /p/docs push origin main"]}}}
        wide = {"coordinator": {"agent": {"outward_allow": ["git -C /p/wt/* push origin"]}}}
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(OWN_SENDS, encoding="utf-8")
        at = "git -C /p/docs push"
        for roles, command, want in (
                (docs, f"{at} origin main", P), (docs, f"{at} -u origin main", P), (docs, f"{at} origin topic:main", P),
                (docs, "git -C /p/docs/ push origin main", P), (docs, f"{at} origin topic", P),
                (docs, f"{at} origin +main", R), (docs, f"{at} -f origin main", R), (docs, f"{at} origin main --force", R),
                (docs, f"{at} origin main --force-with-lease", R), (docs, f"{at} origin HEAD:main", R),
                (docs, f"{at} origin main:master", R), (docs, f"{at} origin topic:refs/heads/main", R),
                (docs, f"{at} origin :main", R), (docs, f"{at} origin Main", R), (docs, f"{at} upstream main", R),
                (docs, f"{at} --delete origin main", R), (docs, "git -C /p/docs/sub push origin main", R),
                (docs, "git -C /p/other push origin main", R), (docs, "git push origin main", R),
                (docs, "cd /p/docs && git push origin main", R),
                (wide, "git -C /p/wt/a push origin main", R), (wide, "git -C /p/wt/a push origin x:main", R)):
            with self.subTest(roles=roles, command=command):
                got = subprocess.run([NODE, str(tmp / "h.mjs"), (WORK / "git_argv.mjs").as_uri(),
                                      json.dumps([roles, [command], False])], capture_output=True, text=True, timeout=60)
                self.assertEqual(got.stdout.strip(), want, got.stderr)


@unittest.skipIf(NODE is None or shutil.which("git") is None, "no node or git")
class MainEntryGuard(unittest.TestCase):
    def test_the_main_guard_lets_the_push_its_main_entry_names_and_refuses_the_rest(self):
        """An `outward_allow` entry `git -C <dir> push <remote> main` lets that push into `main` pass, and every other
        push into `main` is still refused, by the main guard or by the `push` set. The entry counts only once `main`
        holds it committed (M2 review, finding 1: one only in the tree opened a push with no review), and never for
        this repository. Review 2, finding 1: for every role, so the coordinator runs with `main_merge_ff_only`,
        without it, and as the kit's own roles.json ships it (no flag: its refusals are the `push` set's)."""
        shipped = json.loads((WORK / "roles.json").read_text(encoding="utf-8"))
        for how in ("flag", "no flag", "shipped"):
            with self.subTest(coordinator=how):
                self.entry_guard(how, shipped)

    def entry_guard(self, how, shipped):
        tree = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tree, True)
        (tree / ".opencode" / "plugins").mkdir(parents=True)
        (tree / "tools" / "work").mkdir(parents=True)
        shutil.copyfile(PLUGIN, tree / ".opencode" / "plugins" / "git-guard.js")
        for f in ("git_argv.mjs", "main_hook.mjs"):
            shutil.copyfile(WORK / f, tree / "tools" / "work" / f)
        env = {**{k: v for k, v in os.environ.items() if k != "GIT_DIR"}, "GIT_AUTHOR_NAME": "t",
               "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t", "VIBECODE_MAIN": "1"}
        me = tree.as_posix()[len(tree.drive):]  # `/...`: an entry's folder starts with `/` (kitSets)
        no = "refuse main-guard" if how == "flag" else "refuse git-guard"

        def git(*a):
            self.assertEqual(subprocess.run([GIT, *a], cwd=tree, env=env, capture_output=True).returncode, 0, a)

        def roles(*allow, commit=False):
            reg = json.loads(json.dumps(shipped)) if how == "shipped" else {"roles": {"coordinator": {"agent": {
                "main_commit": ["docs/BACKLOG.md"], **({"main_merge_ff_only": True} if how == "flag" else {})}}}}
            reg["roles"]["coordinator"]["agent"]["outward_allow"] = list(allow)
            (tree / "tools" / "work" / "roles.json").write_text(json.dumps(reg), encoding="utf-8")
            if commit:
                git("add", "tools/work/roles.json")
                git("commit", "-q", "-m", "r")

        def run(cases, kept):
            done = subprocess.run([NODE, str(tree / "h.mjs"), (tree / ".opencode" / "plugins" / "git-guard.js").as_uri(),
                                   str(tree)], input=json.dumps([("shell", "coordinator", c) for c, _ in cases]),
                                  capture_output=True, text=True, encoding="utf-8", timeout=300)
            said = done.stdout.splitlines()
            self.assertEqual(len(said), len(cases), done.stdout + done.stderr)
            for (command, want), got in zip(cases, said):
                with self.subTest(command=command, entry=kept):
                    self.assertTrue(got.startswith(no if want == R else want), got)

        (tree / "h.mjs").write_text(HARNESS, encoding="utf-8")
        # review 3, finding 2: an entry's own words are refspecs too (`topic:main`, `+main`, a second branch)
        wider = [f"git -C /p/docs push origin {x}" for x in ("topic:main", "+main", "main topic", "topic main",
                                                               "HEAD:main", "refs/heads/main")] + [
            f"git -C {me} push origin main zz"]
        bash = [f"git -C /{tree.drive[0].lower()}{me} push origin main"] if tree.drive else []  # Git Bash's `/c/x`
        entries = ("git -C /p/docs push origin main", f"git -C {me} push origin main", *wider, *bash)
        git("init", "-q", "-b", "main")
        roles(commit=True)  # `main` holds no entry: the tree's own is not reviewed
        roles(*entries)
        unheld = [("git -C /p/docs push origin main", R), ("git -C /p/docs push origin topic:main", R),
                  (f"git -C {me} push origin main", R)] + [(f"{e} extra", R) for e in wider]
        run(unheld, "uncommitted")
        git("add", "tools/work/roles.json")
        run(unheld, "staged")
        git("checkout", "-q", "-b", "topic")
        git("commit", "-q", "-m", "r")
        run(unheld, "committed on a feature branch only")
        git("checkout", "-q", "main")
        roles(*entries, commit=True)
        run([("git -C /p/docs push origin main", P), ("git -C /p/docs push origin topic:main", P),
             ("git -C /p/docs push origin +main", R), ("git -C /p/docs push origin main --force", R),
             ("git -C /p/docs push origin topic:refs/heads/main", R), ("git -C /p/other push origin main", R),
             (f"git -C {me} push origin main", R),  # finding 5: never this repository's `main`
             ("git push origin main", R), ("cd /p/docs && git push origin main", R),
             # review 3, finding 1: a folder move before the entry, Git Bash's `/c/x`, a `\` pwsh keeps
             *[(f"{c}; git -C {me} push origin main", R) for c in ("popd", "Pop-Location", "push-location /p",
                                                                    "if (1) { Push-Location . }")],
             *[(f"{c}; git -C /p/docs push origin main", R) for c in ("popd", "Push-Location D:/")],
             ("git -C /p/do\\cs push origin main", R), (f"git -C '{me}/' push origin main", R),
             *[(f"{e} extra", R if any(x in e for x in ("+", "HEAD", "refs", me)) else P) for e in wider + bash],
             *[(e, R) for e in bash]], "committed on main")


GIT = shutil.which("git")


@unittest.skipIf(NODE is None or GIT is None, "no node or git")
class MainHook(unittest.TestCase):
    """The guard at the ref (main_hook.mjs; round 7: three rounds of command patterns, each passed by a new route). Each
    route run for real in a shell with no permit leaves `main` and the remote's `main` where they were; round 8: in any
    shell, `OPENCODE` set or not (a cleared one switched the round 7 hook off). With the permit (`integrate.py`,
    `gate.py ship`, the owner) the same route moves them, so each row fails without the hook."""

    def repo(self):  # (git, the folder): `r` on main tracking its bare origin `o.git`, the lane one commit ahead in
        tmp = Path(tempfile.mkdtemp())  # `lane` (it adds src/a.js), `c` a clone of the lane whose `main` is the lane's
        self.addCleanup(shutil.rmtree, tmp, True)  # commit; the setup is dated 2001, so the lane's tip comes first
        env = {k: v for k, v in os.environ.items() if k not in ("OPENCODE", "VIBECODE_MAIN", "GIT_DIR")}
        env.update(GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")

        def git(*a, cwd="r", permit=False, then=False):
            more = {"VIBECODE_MAIN": "1"} if permit else {}
            return subprocess.run([GIT, *(w.replace("{t}", tmp.as_posix()) for w in a)], cwd=tmp / cwd,
                                  env={**env, **more, **({} if then else {"GIT_COMMITTER_DATE": "2001-01-01T00:00:00Z"})},
                                  capture_output=True, text=True, encoding="utf-8", timeout=60)
        (tmp / "r").mkdir()
        for a in (["init", "-q", "--bare", "-b", "main", "{t}/o.git"], ["init", "-q", "-b", "main"],
                  ["commit", "-q", "--allow-empty", "-m", "base"], ["remote", "add", "origin", "{t}/o.git"],
                  ["push", "-q", "-u", "origin", "main"], ["worktree", "add", "-q", "-b", "lane", "{t}/lane"],
                  "src/a.js", ["-C", "{t}/lane", "add", "src"], ["-C", "{t}/lane", "commit", "-q", "-m", "l"],
                  ["clone", "-q", "-b", "lane", "{t}/r", "{t}/c"], ["-C", "{t}/c", "branch", "-m", "main"]):
            if isinstance(a, str):
                (tmp / "lane" / a).parent.mkdir(parents=True)
                (tmp / "lane" / a).write_text("a\n", encoding="utf-8")
                continue
            done = git(*a)
            self.assertEqual(done.returncode, 0, done.stderr)
        said = subprocess.run([NODE, str(WORK / "main_hook.mjs"), "install", str(tmp / "r")], capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        self.assertTrue(said.stdout.startswith("installed: reference-transaction, pre-push"), said.stdout + said.stderr)
        return lambda *a, **kw: git(*a, then=True, **kw), tmp

    def test_without_the_permit_main_moves_only_by_a_commit_a_docs_merge_or_its_upstream(self):
        routes = [  # (route, [(tree, command)]): the review's five, then the others the command rules refuse
            ("push origin lane:main, pull", [("r", "push origin lane:main"), ("r", "pull --ff-only")]),
            ("push, fetch, merge origin/main", [("r", "push origin lane:main"), ("r", "fetch origin"),
                                                ("r", "merge --ff-only origin/main")]),
            ("remote add z <clone>, pull z main", [("r", "remote add z {t}/c"), ("r", "pull --ff-only z main")]),
            ("remote set-url origin <clone>, pull", [("r", "remote set-url origin {t}/c"), ("r", "pull --ff-only")]),
            ("push from the lane's tree", [("lane", "push origin lane:main"), ("r", "pull --ff-only")]),
            ("merge --ff-only lane", [("r", "merge --ff-only lane")]),
            ("merge --no-ff lane (it changes src/)", [("r", "merge --no-ff -m m lane")]),
            ("reset --soft lane", [("r", "reset --soft lane")]),
            ("update-ref from the lane's tree", [("lane", "update-ref refs/heads/main lane")]),
        ]
        for name, calls in routes:
            for permit in (False, True):
                with self.subTest(route=name, permit=permit):
                    git, _ = self.repo()
                    base = git("rev-parse", "main").stdout
                    said = [git(*c.split(" "), cwd=tree, permit=permit) for tree, c in calls]
                    heads = (git("rev-parse", "main").stdout, git("--git-dir={t}/o.git", "rev-parse", "main").stdout)
                    if not permit:
                        self.assertEqual(heads, (base, base), [s.stderr for s in said])
                        self.assertTrue(any("main-guard (git hook)" in s.stderr for s in said), [s.stderr for s in said])
                    else:
                        self.assertNotEqual(heads[0], base, f"with the permit the route moves main {said}")
        git, tmp = self.repo()  # what a shell without the permit keeps
        base = git("rev-parse", "main").stdout
        (tmp / "r" / "docs").mkdir()
        (tmp / "r" / "docs" / "p.md").write_text("plan\n", encoding="utf-8")
        for args in (("commit", "-q", "--allow-empty", "-m", "docs"),  # a commit on main
                     ("push", "-q", "origin", "main"),  # the local main to its remote (a mirror)
                     ("switch", "-q", "-c", "plan"), ("add", "docs"), ("commit", "-q", "-m", "p"), ("switch", "-q", "main"),
                     ("merge", "-q", "--no-ff", "-m", "Merge plan", "plan")):  # a product or architect pass (round 8 M3)
            done = git(*args)
            with self.subTest(args=args):
                self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(git("rev-parse", "main^2").stdout, git("rev-parse", "plan").stdout)
        self.assertEqual(git("merge", "--no-ff", "-m", "m", "lane", permit=True).returncode, 0)  # integrate.py, gate.py ship

    def test_a_push_is_read_from_its_end(self):
        """git gives the hook the source as it was typed, and `lane^{/some words}` holds spaces: read from the front, one of its
        words stood for the commit or for the branch there."""
        git, tmp = self.repo()
        there = lambda name="main": git("--git-dir={t}/o.git", "rev-parse", "-q", "--verify", f"refs/heads/{name}").stdout
        git("commit", "-q", "--allow-empty", "-m", "the local main")
        base, own = there(), git("rev-parse", "main").stdout
        words = f"some fix, two more words, a\ttab here, two\nlines here, x {own.strip()} refs/heads/x y"
        self.assertEqual(git("commit", "-q", "--allow-empty", "-m", words, cwd="lane").returncode, 0)
        for source in ("lane", "lane^{/some fix}", "lane^{/two more words}", "lane^{/a\ttab}", "lane^{/a\ttab here}", "lane^{/two\nlines here}",
                       f"lane^{{/x {own.strip()} refs/heads/x y}}", f"lane^{{/x {own.strip()} refs/heads/x}}", "HEAD^{/some fix}", ""):
            with self.subTest(source=source):
                done = git("push", "origin", f"{source}:refs/heads/main", cwd="lane")
                self.assertEqual((done.returncode != 0, there()), (True, base), done.stderr)
                self.assertIn("main-guard (git hook): a push of ", done.stderr)
        for source, to, want in (("lane^{/some fix}", "other", git("rev-parse", "lane").stdout), ("main^{/the local main}", "main", own)):
            with self.subTest(source=source, to=to):
                done = git("push", "-q", "origin", f"{source}:refs/heads/{to}", cwd="lane")
                self.assertEqual((done.returncode, there(to)), (0, want), done.stderr)

    def test_the_session_start_pull_passes_after_a_lane_took_the_new_upstream(self):  # round 8 M2
        # the upstream moves on another machine; a lane takes it first (a branch at it, a lane's merge of it); then
        # `pull --ff-only` on main (HANDOVER.md's session start) passes
        git, tmp = self.repo()
        for a in (["clone", "-q", "{t}/o.git", "{t}/up"], ["-C", "{t}/up", "commit", "-q", "--allow-empty", "-m", "u"],
                  ["-C", "{t}/up", "push", "-q", "origin", "main"], ["fetch", "-q", "origin"],
                  ["branch", "side", "origin/main"], ["-C", "{t}/lane", "merge", "-q", "-m", "sync", "origin/main"]):
            self.assertEqual(git(*a).returncode, 0, a)
        up = git("--git-dir={t}/o.git", "rev-parse", "main").stdout
        done = git("pull", "-q", "--ff-only")
        self.assertEqual((done.returncode, git("rev-parse", "main").stdout), (0, up), done.stderr)

    def test_a_hooks_folder_in_the_work_tree_is_left_alone(self):  # round 8 m1: `core.hooksPath=.husky`
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        run = lambda *a: subprocess.run([GIT, "-C", str(tmp), *a], capture_output=True, text=True, encoding="utf-8")
        run("init", "-q", "-b", "main")
        (tmp / ".husky").mkdir()
        (tmp / ".husky" / "pre-push").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8", newline="\n")
        run("config", "core.hooksPath", ".husky"), run("add", "-A")
        run("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "a")
        said = subprocess.run([NODE, str(WORK / "main_hook.mjs"), "install", str(tmp)], capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        self.assertEqual(said.returncode, 1, said.stdout + said.stderr)
        self.assertIn("is in the work tree", said.stdout)
        self.assertEqual(run("status", "--porcelain").stdout, "")

    def test_a_repository_reached_by_a_link_is_read_as_itself(self):  # round 9 M1: macOS /var is /private/var
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        real, link = tmp / "r", tmp / "l"
        (real / "sub").mkdir(parents=True)
        if os.name == "nt":  # a junction needs no admin right
            import _winapi
            _winapi.CreateJunction(str(real), str(link))
        else:
            os.symlink(real, link, target_is_directory=True)
        run = lambda *a: subprocess.run([GIT, "-C", str(real), *a], capture_output=True, text=True, encoding="utf-8")
        hook = lambda d: subprocess.run([NODE, str(WORK / "main_hook.mjs"), "install", str(d)], capture_output=True,
                                        text=True, encoding="utf-8", timeout=60)
        run("init", "-q", "-b", "main")
        for name, where, hooks, said, rc in [  # (row, the path given, core.hooksPath, the line's start, exit)
            ("the top by its link", link, None, "installed: reference-transaction, pre-push", 0),
            ("a subfolder says whose", real / "sub", None, f"not the repository's top (it is ", 1),
            (".husky named through the link", link, (link / ".husky").as_posix(), "refused: the hooks folder", 1),
        ]:
            with self.subTest(row=name):
                if hooks:
                    run("config", "core.hooksPath", hooks)
                done = hook(where)
                self.assertEqual((done.returncode, done.stdout[:len(said)]), (rc, said), done.stdout + done.stderr)
        self.assertFalse((real / ".husky").exists())


@unittest.skipIf(NODE is None or GIT is None, "no node or git")
class ConfigElsewhere(unittest.TestCase):
    def test_a_config_file_moved_by_a_variable_skips_the_hook_on_real_git_and_the_reviewer_is_refused(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        repo, empty, home, xdg = tmp / "r", tmp / "empty", tmp / "home", tmp / "xdg"
        for d in (repo, empty, home, xdg / "git"):
            d.mkdir(parents=True)
        off = f"[core]\n\thooksPath = {(tmp / 'nohooks').as_posix()}\n"
        for f in (tmp / "cfg", home / ".gitconfig", xdg / "git" / "config"):
            f.write_text(off, encoding="utf-8")
        base = {k: v for k, v in os.environ.items() if not k.upper().startswith(("GIT_", "XDG_"))}
        base.update(HOME=str(empty), USERPROFILE=str(empty), GIT_CONFIG_NOSYSTEM="1")
        git = lambda env, *a: subprocess.run([GIT, "-C", str(repo), *a], env={**base, **env}, capture_output=True, text=True)
        git({}, "init", "-q")
        git({}, "config", "user.name", "t"), git({}, "config", "user.email", "t@t")
        (repo / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\nexit 1\n", encoding="utf-8", newline="\n")
        (repo / ".git" / "hooks" / "pre-commit").chmod(0o755)  # git skips a hook without its run bit (macOS, Linux)
        self.assertNotEqual(git({}, "commit", "-q", "--allow-empty", "-m", "x").returncode, 0, "the hook fires")
        moved = {"GIT_CONFIG_GLOBAL": tmp / "cfg", "GIT_CONFIG_SYSTEM": tmp / "cfg", "HOME": home, "XDG_CONFIG_HOME": xdg}
        commands = []
        for var, at in moved.items():
            env = {var: str(at), **({"GIT_CONFIG_NOSYSTEM": "0"} if var == "GIT_CONFIG_SYSTEM" else {})}
            with self.subTest(var=var):
                self.assertEqual(git(env, "commit", "-q", "--allow-empty", "-m", "x").returncode, 0, f"{var} skips it")
            commands += [f"$env:{var}='{at}'; git commit --allow-empty -m x", f"{var}={at.as_posix()} git commit -m x"]
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        calls = [("shell", a, c) for c in commands for a in ("reviewer", "build", "builder")]  # round 8: main_hook.mjs
        said = subprocess.run([NODE, str(tmp / "h.mjs"), PLUGIN.as_uri()], input=json.dumps(calls), capture_output=True,
                              text=True, encoding="utf-8", timeout=60).stdout.splitlines()
        for (_, a, command), got in zip(calls, said, strict=True):
            with self.subTest(agent=a, command=command):
                self.assertTrue(got.startswith("refuse git-guard: git's hooks stay on"), got)


if __name__ == "__main__":
    unittest.main()
