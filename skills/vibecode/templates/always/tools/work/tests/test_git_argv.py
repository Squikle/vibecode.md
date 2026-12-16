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
R, P = "refuse", "pass"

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
await m.default.setup({tool: {hook: async (_n, f) => { hook = f }}})
for (const [tool, agent, command] of JSON.parse(process.argv[3])) {
  try { await hook({tool, agent, sessionID: "ses_test", input: {command}}); console.log("pass") }
  catch (e) { console.log("refuse " + e.message.replace(/\\n/g, " ")) } }"""


@unittest.skipIf(NODE is None, "no node")
class GitGuard(unittest.TestCase):
    def test_each_role_refuses_its_forms_and_keeps_its_work(self):
        calls = [("shell", agent, c) for c, *_ in CASES for agent in ("coordinator", "reviewer")]
        calls += [("shell", "builder", "git reset --hard"), ("read", "reviewer", "git push"), ("bash", "reviewer", "git push")]
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "h.mjs").write_text(HARNESS, encoding="utf-8")
        done = subprocess.run([NODE, str(tmp / "h.mjs"), PLUGIN.as_uri(), json.dumps(calls)], capture_output=True,
                              text=True, encoding="utf-8", timeout=60)
        said = done.stdout.splitlines()
        self.assertEqual(len(said), len(calls), done.stderr)
        for k, (command, *want) in enumerate(CASES):
            for agent, w, got in zip(("coordinator", "reviewer"), want, said[2 * k:2 * k + 2]):
                with self.subTest(agent=agent, command=command):
                    self.assertEqual(got.split(" ")[0], w, got)
                    if w == R:
                        self.assertTrue(got.startswith("refuse git-guard: "), got)
        self.assertEqual(said[-3:-1], ["pass", "pass"], "a builder and a non-shell tool are not checked")
        self.assertTrue(said[-1].startswith("refuse git-guard"), "bash counts as shell")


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
