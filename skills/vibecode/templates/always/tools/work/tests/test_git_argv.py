"""`tools/work/git_argv.mjs` through `.opencode/plugins/git-guard.js`: the coordinator never discards or deletes, the
reviewer never discards, skips the hook or rewrites history, in each git spelling below; what their briefs need still
runs. The forms are the kit-trial-fixes reviews' (round 1 #1-#3, round 2 #1-#2: each passed the glob denies) and the next
ones an attacker would try; a git name built without the word `git` is not read (`CHANGELOG.md`, "Still open"). `python3 -I -X utf8 -m unittest discover -s tools/work/tests`."""
import json
import os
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
R, P, U = "refuse", "pass", "unread"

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
    # kit-spawn-guards r2 #3: the coordinator never pushes, past git's global options too (the glob deny's gap)
    *[(c, R, R) for c in [
        "git push", "git.exe push", "git -C ../w push", "git -C../w push", "git -c color.ui=never push origin main",
        "git --git-dir=.git push", "git --git-dir .git push", "git --work-tree=. push", "git --no-pager push",
        "git -p push", "git --no-pager -C ../w push --force", "/usr/bin/git push", "cd w && git push -u origin lane",
    ]],
    ("$env:GIT_CONFIG_PARAMETERS=\"'core.hooksPath=x'\"; git commit -m x", P, R),
    ("python3 tools/work/precommit.py remove; git commit -m x", P, R),
    *[(c, P, R) for c in [  # round 2 #2: a config file git reads instead (its hooksPath), named on the call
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

HARNESS = """const m = await import(process.argv[2]); let hook
await m.default.setup({tool: {hook: async (_n, f) => { hook = f }}, location: {directory: process.argv[4]}})
for (const [tool, agent, command] of JSON.parse(process.argv[3])) {
  try { await hook({tool, agent, sessionID: "ses_test", input: {command}}); console.log("pass") }
  catch (e) { console.log("refuse " + e.message.replace(/\\n/g, " ")) } }"""


@unittest.skipIf(NODE is None, "no node")
class GitGuard(unittest.TestCase):
    def hook(self, calls, where=None):  # each call's "pass" or "refuse <why>"; `where`: the session's folder
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        done = subprocess.run([NODE, str(tmp / "h.mjs"), PLUGIN.as_uri(), json.dumps(calls), str(where or tmp)],
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        said = done.stdout.splitlines()
        self.assertEqual(len(said), len(calls), done.stderr)
        return said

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
                 ('$x = "src/a.js"; Remove-Item $x', "delete-guard"), ("Remove-Item $f", "delete-guard")]
        said = self.hook([("shell", agent, c) for c, _ in cases for agent in ("build", "builder")])
        for (command, agent), got in zip([(c, a) for c, _ in cases for a in ("build", "builder")], said):
            want = dict(cases)[command]
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(f"refuse {want}: ") if want else got == "pass", got)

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
            # a hand merge into main skips integrate.py's checks: `build` and `builder` fast-forward only
            ("git merge lane", R, R, P), ('git merge --no-ff lane -m "Merge lane"', R, R, P), ("git pull", R, R, P),
            ("git merge --ff lane", R, R, P), ("git merge --ff-only lane", P, P, P), ("git merge --abort", P, P, P),
            ("git pull --ff-only", P, P, P),
            # review round 3: the last fast-forward option wins; a tree named by `--git-dir`, `GIT_DIR`, two `-C`
            # or a `cd` inside `{ }` (U: refused as not read)
            ("git merge --ff-only --no-ff lane", R, R, P), ("git merge --no-ff --ff-only lane", P, P, P),
            (f'git --git-dir="{repo}/.git" --work-tree="{repo}" commit -am x', U, U, U),
            (f'$env:GIT_DIR = "{repo}/.git"; git commit -am x', U, U, U),
            (f'GIT_DIR="{repo}/.git" GIT_WORK_TREE="{repo}" git commit -am x', U, U, U),
            (f'git -C "{lane}" -C . commit -am x', P, P, P), ("git -C docs -C .. commit -am x", R, R, R),
            (f'if (1) {{ cd "{lane}" }}; git commit -am x', U, U, U),
            (f'try {{ cd "{lane}"; git commit -am x }} finally {{ }}', U, U, U),
            ('git commit -am "GIT_DIR is read now"', R, R, R),
        ]
        staged = [("git commit -m x", R, R, R), ("git commit --message docs/x.md", R, R, R),
                  ('git add docs/MERGES.md; git commit -m "Merge log: b1."', R, R, R)]
        for state, cases in (("nothing staged", on_main), ("src/b.js staged", staged)):
            if cases is staged:
                git("add", "src/b.js")
            said = self.hook([("shell", a, c) for c, *_ in cases for a in whom], repo)
            for k, (command, *want) in enumerate(cases):
                for a, w, got in zip(whom, want, said[3 * k:3 * k + 3]):
                    with self.subTest(state=state, agent=a, command=command):
                        self.assertTrue(got.startswith("refuse main-guard: ") if w in (R, U) else got == "pass", got)
                        self.assertNotIn("switch -c", got)  # advice that would move a shared main tree off `main`
                        if w == U or "$p" in command:
                            self.assertIn("cannot read", got)
                        elif w == R:
                            self.assertIn("is on `main`", got)  # the tree it judged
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
                (allow, "git push origin main", R), (allow, "git push", R), (allow, "git checkout -- x", R)):
            with self.subTest(roles=roles, command=command):
                got = subprocess.run([NODE, str(tmp / "h.mjs"), (WORK / "git_argv.mjs").as_uri(),
                                      json.dumps([roles, [command], bool(moved)])], capture_output=True, text=True,
                                     timeout=60)
                self.assertEqual(got.stdout.strip(), want, got.stderr)


GIT = shutil.which("git")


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
        self.assertNotEqual(git({}, "commit", "-q", "--allow-empty", "-m", "x").returncode, 0, "the hook fires")
        moved = {"GIT_CONFIG_GLOBAL": tmp / "cfg", "GIT_CONFIG_SYSTEM": tmp / "cfg", "HOME": home, "XDG_CONFIG_HOME": xdg}
        commands = []
        for var, at in moved.items():
            env = {var: str(at), **({"GIT_CONFIG_NOSYSTEM": "0"} if var == "GIT_CONFIG_SYSTEM" else {})}
            with self.subTest(var=var):
                self.assertEqual(git(env, "commit", "-q", "--allow-empty", "-m", "x").returncode, 0, f"{var} skips it")
            commands += [f"$env:{var}='{at}'; git commit --allow-empty -m x", f"{var}={at.as_posix()} git commit -m x"]
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        calls = [("shell", "reviewer", c) for c in commands]
        said = subprocess.run([NODE, str(tmp / "h.mjs"), PLUGIN.as_uri(), json.dumps(calls)], capture_output=True,
                              text=True, encoding="utf-8", timeout=60).stdout.splitlines()
        for command, got in zip(commands, said, strict=True):
            with self.subTest(command=command):
                self.assertTrue(got.startswith("refuse git-guard: the pre-commit hook stays on"), got)


if __name__ == "__main__":
    unittest.main()
