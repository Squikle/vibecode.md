"""`git_guard.mjs` beside its moved suite: calls it once refused for no reason pass, a delete inside a block is read, a
role table that cannot be read closes everything, a project adds rules and takes none out, and only the checkout on
`main` installs main's own hooks."""
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import guard_run
from test_own_lane import link

PASS = ""
CASES = [  # (the builder's command in the main checkout, "" or how its refusal starts)
    # a variable where it hides nothing; prose; the permit read, not set
    ("$x = 1; $x $y", PASS), ("git worktree add ../w $b", PASS), ("git worktree list $x", PASS), ("git worktree prune --dry-run", PASS), ("git worktree prune -n -v", PASS),
    ("Write-Output 'the git hooks of this repo'", PASS), ('rg "git config" docs', PASS), ("Write-Output 'git 2.38 or newer'", PASS),
    ("Write-Output $env:VIBECODE_MAIN", PASS), ("rg VIBECODE_MAIN core", PASS), ("$g = 'git'; $g status", "git-guard: git given a new name"),
    ("$env:VIBECODE_MAIN='1'; python x.py", "main-guard: VIBECODE_MAIN"), ("VIBECODE_MAIN=1 sh x.sh", "main-guard: VIBECODE_MAIN"),
    ("setx VIBECODE_MAIN 1", "main-guard: VIBECODE_MAIN"), ("export VIBECODE_'MAIN'=1; sh x.sh", "main-guard: VIBECODE_MAIN"),
    ("git co -- src/a.js", "git-guard: `git co` is not a git command"),
    # `-c`: keys that run no program
    *[(f"git -c {c} log", PASS) for c in ("user.name=t", "color.ui=never", "advice.detachedHead=false", "core.autocrlf=false",
      "core.safecrlf=false", "core.quotepath=off", "init.defaultBranch=main", "merge.conflictStyle=diff3", "log.date=iso",
      "versionsort.suffix=-rc", "commit.gpgsign=false", "core.pager=cat", "core.pager=", "core.editor=true", "core.editor=:")],
    *[(f"git {c} log", "git-guard: `git -c ") for c in ("-c core.pager=less", "-c core.pager", "-c core.editor=vim",
      "-c diff.external=x", "-c core.sshCommand=x", "-c credential.helper=x", "-c alias.co=checkout",
      "--config-env=core.pager=cat")],
    # a delete inside a block
    *[(c, "delete-guard: ") for c in ("if ($x) { rm src/a.js }", "if (Test-Path a) { ls } else { Remove-Item src/a.js }",
      "foreach ($f in $all) { Remove-Item $f }", "try { rm src/a.js } catch { }", "try { ls } finally { del src/a.js }",
      "do { rm src/a.js } while ($x)", "for f in src/*; do rm $f; done", "if test -f a; then rm src/a.js; else ls; fi",
      "if ($x) { ls } rm src/a.js", "& { rm src/a.js }", "ls src | ForEach-Object -Process { rm $_ }",
      "function f { rm src/a.js }; f", "{ rm src/a.js; }", "switch ($x) { 1 { rm src/a.js } }")],
    *[(c, PASS) for c in ("if ($x) { rm .work/b1/a.js }", "foreach ($f in 'a') { Write-Output $f }",
      "git log 'stash@{0}'", "Write-Output \"${x}/rm src\"")],
    # a value is read only when this call sets it once, plainly, before its use
    *[(f"{c}; git -C $d commit -m x", "main-guard: ") for c in ('$d = "../x" + $y', '$d = "a","b"', "$d = 'a'; $d = 'b'",
      "Set-Variable d x", "$d += 'a'", "foreach ($d in 'a') { }", "$d, $e = 'a', 'b'", "ls -OutVariable d")],
    ("git -C ~ commit -m x", "main-guard: "), ("cd $d; git fetch", PASS), ("cd $d; git push origin lane:main", "main-guard: "),
    # `main` under every name git takes for it; on a disk that does not know letter case, `Main` is its file too
    *[(f"git {c}{n}", "main-guard: ") for c in ("fetch . lane:", "push origin lane:", "branch -u origin/x ")
      for n in ("Main", "heads/main", "refs/heads/MAIN", "refs/Heads/main", "refs/head\u017f/main")], ("git fetch . lane:maintenance", PASS),
    # git started by another program, or under a variable: read as the old guard read it
    *[(c, "git-guard: ") for c in ("Start-Process git -ArgumentList '-C','../w','reset','--hard' -Wait",
      "Start-Process git 'reset --hard' -WorkingDirectory ../w", "saps git '-C ../w reset --hard'", "start git 'reset --hard'",
      "& $g $s -C ../w --hard", "x git --bogus=1 reset --hard", "Start-Process -FilePath git -ArgumentList 'clean','-fdx'")],
    ("scoop install git", PASS), ("winget install git --silent", PASS),
    # `..` in a path whose folder is not known
    ("cd $x; rm -rf .work/../src", "delete-guard: "), ("rm -rf .work/b1/../../src", "delete-guard: "),
]
SHOWN = [  # (a command whose quoted words only show, or one where they run; "" or how its refusal starts), for every role
    *[(c, PASS) for c in ("echo 'git push origin main'", "Select-String -Pattern 'git push origin main' -Path README.md",
      'rg "rm -rf" docs', "Write-Output 'Remove-Item -Recurse'", "Get-Content README.md | Select-String 'del '",
      "grep -n 'git checkout -- ' README.md", "git grep 'hooksPath.'", "Write-Output 'VIBECODE_MAIN=1'",
      'rg "git reset --hard" docs 2>$null | sort', "echo 'rm -rf src' > $null")],
    *[(c, "delete-guard: ") for c in ("echo 'rm -rf src' | bash", 'echo "$(rm -rf src)"', "bash -c 'rm -rf src'",
      "\"bash\" -c 'rm -rf src'", "& 'C:\\Program Files\\Git\\bin\\bash.exe' -c 'rm -rf src'",
      "Set-Alias echo bash; echo 'rm -rf src'", "rg --pre 'rm -rf src' x", "Write-Output 'Remove-Item src' | iex")],
    *[(c, "git-guard: ") for c in ("/usr/bin/bash -c 'git reset --hard'", "Write-Output 'core.hooksPath=x' > .git/config",
      "echo 'git reset --hard' | sh")],
]
RUN = [("rm -rf src", "delete-guard: "), ("Remove-Item -Recurse -Force src", "delete-guard: "),
       ("git push origin main", ("main-guard: ", "git-guard: ")), ("git reset --hard", "git-guard: ")]
SHOWN += [(text.replace("RUN", run), want) for run, want in RUN for text in (
    # the shells end a quoted word at different places: what stands between two of them runs
    'echo "C:\\tmp\\x\\"; RUN; echo "done"', 'Write-Output "clean C:\\p\\"; RUN; Write-Output "ok"',
    "echo 'it'\\''s done'; RUN; echo 'ok'", "echo it\\'s done; RUN; echo that\\'s all", 'grep -n "a\\\\" f; RUN; echo "x"',
    "echo \"C:\\p\\\" 'a\" b'; RUN; echo 'c'", 'echo it`\'s "a\' b"; RUN; echo "c"', 'echo "a\u201d; RUN; echo "b"',
    # the output goes on to a shell or a file behind a redirection or a block's end
    "echo 'RUN' 2>&1 | bash", "echo 'RUN' 2>$null | iex", "{ echo 'RUN'; } | bash", "& { echo 'RUN' } | iex",
    "foreach ($i in 1) { Write-Output 'RUN' } | iex", "{ echo 'RUN'; echo ok; } | bash", "{ echo 'RUN'; echo b | sort; } | sh",
    "for i in 1; do\necho 'RUN'\ndone | bash", "{ echo 'RUN'; echo b; } > a.sh",
    # `%` and `?` read, unless the call names a shell or a program that writes
    "echo 'RUN' | % { iex $_ }", "echo 'RUN' | % { & $_ }", "echo 'RUN' | ? { $_ } | bash", "echo 'RUN' | % { $_ } > a.sh")]
SHOWN += [(c, PASS) for c in ("Select-String -Path a.md -Pattern 'rm |unlink' | % { \"$($_.LineNumber): $($_.Line)\" }",
    "sls 'git push' a.md | ? { $_.Line } | select -First 3", "git grep -n 'git reset --hard' | ForEach-Object { $_.Trim() }")]
OFF = "git-guard: git's hooks stay on"
SHOWN += [  # git's hooks: reading them passes, a value or a writing program beside their folder does not
    *[(c, PASS) for c in ("git config core.hooksPath", "git config --get core.hooksPath 2>$null; ls", "$h = git config core.hooksPath; $h",
      "git config --show-origin --get core.hooksPath | head -1", "git config get core.hooksPath && ls", "ls .git/hooks | % Name",
      "Get-Content .git\\hooks\\pre-push -TotalCount 9", "Test-Path .git/hooks/pre-push 2>&1", "cd .git/hooks; ls; cat pre-push",
      "if (Test-Path .git/hooks) { Get-ChildItem .git/hooks | Select-Object -First 3 }", "cat .git/hooks/pre-push | grep main | wc -l",
      "Get-ChildItem .git/hooks | % { \"$($_.Name) $($_.Length)\" }", "$h = Get-Content .git/hooks/pre-push -Raw; $h.Length",
      "foreach ($f in Get-ChildItem .git/hooks) { $f.Name }", "git status; ls .git/hooks", "sha256sum .git/hooks/*",
      "diff .git/hooks/pre-push x",
      "ls .git/hooks | ? Name -notlike '*.sample' | % { $_.Name.Substring(0,[Math]::Min(9,$_.Length)) }",
      "$g = git rev-parse --git-common-dir; ls $g/hooks | ? { $_.Extension -ne '.sample' } | Select-Object Name,Length", "Get-FileHash .git/hooks/pre-push", "ls $(git rev-parse --git-path hooks)",
      "gzip x.txt", "python tests/hooks.py", "git log -- hooks/x.py | gzip > x.gz")],
    *[(c, OFF) for c in ("git config core.hooksPath x", "git config --unset core.hooksPath", "git config --global core.hooksPath ''",
      "git config 'core.hooksPath' x", "git config core.hooksPath 2>$null x", "echo x | xargs git config core.hooksPath",
      "Start-Process git -ArgumentList 'config core.hooksPath','x'", "git -c core.hooksPath=x log")],
    *[(c, (OFF, "delete-guard: ")) for c in ("rm .git/hooks/pre-push", "'' > .git/hooks/pre-push", "cd .git/hooks; ri pre-push",
      "Set-Content .git\\hooks\\pre-push ''", "Copy-Item a .git/hooks/pre-push", "sed -i s/a/b/ .git/hooks/pre-push",
      "python -c \"open('.git/hooks/pre-push','w')\"", "python fix.py .git/hooks/pre-push", "/usr/bin/mv .git/hooks x",
      "[IO.File]::WriteAllText('.git/hooks/pre-push', '')", "ls .git/hooks | % { $_.Delete() }", "& $c .git/hooks/pre-push",
      "r''m .git/hooks/pre-push", "echo '.git/hooks/pre-push' | % { Set-Content $_ '' }",
      "gzip .git/hooks/pre-push", "cd .git/hooks; gzip pre-push", "zip -m x.zip .git/hooks/pre-push", "7z a -sdel x.7z .git/hooks/pre-push", "cd .git; gzip hooks/pre-push",
      "gzip '.git/hooks/pre-push'", "gzip .git/ho''oks/pre-push", "gzip .git/h*/pre-push", "gzip .git/*/pre-push",
      "gzip $(git rev-parse --git-path hooks)/pre-push", "$h = git rev-parse --git-path hooks; gzip $h/pre-push",
      "$d = git rev-parse --git-common-dir; gzip $d/hooks/pre-push", "$d = git rev-parse --absolute-git-dir; mv $d/hooks x", "$p = '.git/hooks/pre-push'; gzip $p", "ls .git/hooks | xargs gzip", "mv .git/ho'o'ks x", 'gzip .g"i"t/hooks/pre-push',
      "ls .git/hooks | % Delete", "ls .git/hooks | % MoveTo x", "ls .git/hooks | % { $_.MoveTo('x') }", "$null = [IO.File]::Move('.git/hooks/pre-push', 'x')",
      "cat <(gzip .git/hooks/pre-push)", "cat() { gzip $1; }; cat .git/hooks/pre-push", "Set-Alias cat gzip; cat .git/hooks/pre-push",
      "if ($x) { ls } gzip .git/hooks/pre-push", "Get-ChildItem .git/hooks | % { gzip $_ }", "foreach ($f in ls .git/hooks) { gzip $f }",
      "for f in .git/hooks/*; do gzip $f; done", "c='gzip .git/hooks/pre-push'; $c", "echo `gzip .git/hooks/pre-push`",
      "echo $(gzip .git/hooks/pre-push)", "cat \"$(gzip .git/hooks/pre-push)\"", "nice gzip .git/hooks/pre-push", "find .git/hooks -exec gzip {} +",
      "gzip .GIT/HOOKS/pre-push", "ls .git/hooks; made-up-tool x", "sort -o .git/hooks/pre-push x", "uniq x .git/hooks/pre-push",
      "less -o .git/hooks/pre-push x", "git archive -o .git/hooks/pre-push HEAD", "git log --output=.git/hooks/pre-push",
      "git mv .git/hooks x", "git bundle create .git/hooks/pre-push HEAD", "echo x | parallel git config core.hooksPath",
      "tree -o .git/hooks/pre-push", "Get-Content x -OutVariable y; Out-File .git/hooks/x")],
]
LOSE, GONE, MAIN = "git-guard: ", "delete-guard: ", "main-guard: "
CHAT = [  # the owner's yes of 2026-12-22, `build` in his own chat, on `main`: (command, "" or how its refusal starts)
    *[(c, PASS) for c in ("git commit -am x", "git commit -m x -- src/a.js", "git commit --amend --no-edit", "git merge feature",
      "git merge --no-ff -m x feature", "git merge --abort", "git pull", "git pull --rebase", "git rebase origin/main",
      "git cherry-pick abc", "git revert HEAD", "git push", "git push origin main", "git push -u origin feature", "git push --tags",
      "git push --follow-tags origin main", "git push origin feature:feature", "git push --dry-run",
      "git reset", "git reset HEAD~1", "git reset --soft HEAD~1", "git reset -- src/a.js", "git restore --staged src/a.js",
      "git restore -S .", "git stash", "git stash push -m x -- src/a.js", "git stash pop", "git stash apply", "git stash list",
      "git clean -n", "git clean -nfd", "git switch feature", "git switch -c x", "git checkout -b x", "git checkout main",
      "git branch -d x", "git tag -d x", "git rm src/a.js", "git config user.name x", "git config --unset branch.x.remote",
      "git remote add o ../o.git", "git remote set-url o ../o.git",
      "rm src/a.js", "Remove-Item src/a.js, src/b.js", "Remove-Item -LiteralPath src/a.js -ErrorAction SilentlyContinue", "rm src/*.js",
      "$f = 'src/a.js'; rm $f", "rm src/@types/a.js", "cd src; del a.js", "rm -rf .work/b1/x", "Remove-Item -Recurse -Force $env:TEMP/x")],
    *[(c, LOSE) for c in ("git push -f", "git push --force origin main", "git push --force-with-lease", "git push origin +main",
      "git push -fu origin x", "git push origin :feature", "git push --delete origin feature", "git push -d origin v1",
      "git push --mirror", "git push --prune origin", "git push origin main --forc", "git -C . push -f", "bash -c 'git push -f'",
      "git push origin $b", "git reset --hard", "git reset --hard HEAD~1", "git reset --merge",
      "git restore src/a.js", "git restore -SW .", "git restore --staged --worktree .", "git checkout -- src/a.js", "git checkout src/a.js",
      "git checkout HEAD src/a.js", "git checkout -f main", "git switch -f x", "git switch --discard-changes x",
      "git clean -f", "git clean -fdx", "git clean -f -e n", "git stash drop", "git stash clear", "git stash drop 'stash@{0}'",
      "git worktree prune", "git worktree prune -v", "git worktree prune --expire now", "git -C . worktree prune", "git branch -D x", "git apply -R x.patch", "git update-ref -d refs/heads/x",
      "git push --no-verify", "git commit --no-verify -m x", "git config core.hooksPath x", "git config alias.p 'push -f'",
      "git config --global core.pager x", "git config --edit", "git config remote.o.push +main")],
    *[(c, GONE) for c in ("rm -rf src", "rm -f src/a.js", "rm -r src", "Remove-Item -Recurse src", "Remove-Item src/a.js -Force",
      "rd /s /q src", "del /f src/a.js", "find src -delete", "shred src/a.js", "git rm -f src/a.js", "ls src | rm", "rm $x",
      "alias z='rm -rf'; z src", "cd $y; rm src/a.js", "timeout 5 rm -rf src", "timeout -s KILL 5 rm -rf src", "timeout --signal=KILL 5 rm -rf src", "timeout --signal KILL 5 rm -rf src", "nice --adjustment=5 rm -rf src", "nice -n 10 rm -rf src", "echo src | parallel rm -rf", "rm {lane}/a.js", "rm nested/src/a.js", "rm olink/src/a.js", "git worktree remove {lane}", "git worktree remove --force x", "rm .", "rm *",
      "rm .work/kit/owner.json", "rm .git/index", "rm .opencode/plugins/git-guard.js", "cd .opencode/plugins; rm git-guard.js",
      "$o=@{Recurse=$true;Force=$true}; Remove-Item src @o", "$o=@('-r'); rm @o src", "Remove-Item @args src", "rm {-rf,src}",
      "rm -{r,f} src", "rm $'-rf' src", 'rm $"-rf" src', 'rm "$@" src', 'rm "-rf" src', "rm --% -r src", "o=-rf; rm $o src",
      "$PSDefaultParameterValues['Remove-Item:Recurse']=$true; Remove-Item src",
      "rm tools/kit/guard/lane.mjs", "rm .kit/kit.json", "rm core/guard/*.mjs", "rm src/../.kit/kit.json", "rm opencode.json")],
    *[(c, PASS) for c in ("$env:VIBECODE_MAIN='1'; git merge x", "$env:VIBECODE_MAIN=1; git merge --no-ff x -m 'a; b'",
      "$env:VIBECODE_MAIN = \"1\"; git -C . commit -am x", "VIBECODE_MAIN=1 git merge x && git commit -m y",
      "export VIBECODE_MAIN=1; git merge x")],
    *[(c, MAIN) for c in ("$env:VIBECODE_MAIN='1'", "$env:VIBECODE_MAIN='1'; git push origin x:main", "$env:VIBECODE_MAIN='1'; git pull",
      "$env:VIBECODE_MAIN='1'; git merge x; git push", "$env:VIBECODE_MAIN='1'; git merge x; node a.mjs",
      "$env:VIBECODE_MAIN='1'; git reset --hard x", "$env:VIBECODE_MAIN='1'; git update-ref refs/heads/main x",
      "$env:VIBECODE_MAIN='1'; git commit -m \"$(node a.mjs)\"", "git merge x; $env:VIBECODE_MAIN='1'; git merge y",
      "$env:VIBECODE_MAIN='1'; $env:VIBECODE_MAIN='1'; git merge y", "VIBECODE_MAIN=1 bash -c 'git merge x; node a.mjs'",
      "setx VIBECODE_MAIN 1; git merge x", "$env:VIBECODE_MAIN='1'; & $g merge x")],
    ("$env:VIBECODE_MAIN='1'; git merge --no-verify x", LOSE), ("$env:VIBECODE_MAIN='1'; git -c core.hooksPath=x commit -m y", LOSE),
    ("rm .git/hooks/pre-push", (GONE, LOSE)),
]
CLOSED = [("$env:VIBECODE_MAIN='1'; git merge x", MAIN), ("VIBECODE_MAIN=1 git commit -m x", MAIN), ("git commit -am x", MAIN), ("git merge feature", MAIN), ("git push origin main", (MAIN, LOSE)), ("git push", LOSE),
          ("git stash", LOSE), ("rm src/a.js", GONE), ("git config user.name x", LOSE), ("git remote add o ../o.git", LOSE)]
UNREADABLE = [  # (what stands in roles.json; None: no file)
    None, "", "{", "[]", "{}", '{"roles": {}}', '{"roles": {"builder": {"agent": {"git_argv": ["discard"]}}}}',
]


@unittest.skipIf(guard_run.NODE is None or shutil.which("git") is None, "no node or git")
class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "r"
        self.root.mkdir()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "a")

    def git(self, *a, at=None):
        return subprocess.run(["git", "-C", str(at or self.root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                              capture_output=True, text=True, encoding="utf-8").stdout

    def test_a_call_is_refused_for_what_it_does(self):
        said = guard_run.judge(self.root, guard_run.table(self.tmp), [{"agent": "builder", "command": c} for c, _ in CASES])
        for (command, want), got in zip(CASES, said, strict=True):
            with self.subTest(command=command):
                self.assertTrue(got.startswith(want) if want else got == "", got)

    def test_every_role_is_held_from_main_by_a_rename_and_from_the_hook_files_by_workdir(self):
        (self.root / "docs").mkdir()
        git, hooks = ".git", ".git/hooks"
        rows = [  # (a command, its `workdir`, how the answer starts)
            # git runs no hook when a rename or a copy writes the new name, so this guard is the only wall
            *[(f"git branch {c}{n}", None, "git-guard: a branch renamed or copied") for n in ("main", "Main", "MAIN", "refs/head\u017f/main")
              for c in ("-m ", "-M ", "-c a ", "-C a ", "-m a ", "--move a ", "--copy a ", "--mov a ", "-fm a ", "-m -- a ")],
            *[(f"git branch {c}", None, PASS) for c in ("-m new", "-c mine backup", "-c main backup", "--contains main", "--merged main", "x main", "--copy main x")],
            *[(c, at, "git-guard: git's hooks stay on") for at, cs in ((hooks, (
                "Rename-Item reference-transaction x", "mv pre-push x", "gzip pre-push", "chmod -x pre-push", "Set-Content pre-push ''", "echo x > pre-push",
                "python x.py")), (git, ("mv hooks h", "Rename-Item hooks x", "gzip hooks/pre-push"))) for c in cs],
            *[(c, hooks, PASS) for c in ("ls", "Get-Content pre-push", "cat pre-push | head -5")],
            *[(c, git, PASS) for c in ("ls", "cat info/exclude", "git status", "ls hooks")], ("mv pre-push x", "docs", PASS),
        ]
        who = [{"agent": a} for a in ("builder", "reviewer", "coordinator", "general", "build")] + [{"agent": "build", "chat": True}]
        calls = [{"command": c, "workdir": at and str(self.root / at), **w} for c, at, _ in rows for w in who]
        calls += [{"command": "mv pre-push x", "dir": str(self.root / hooks), **w} for w in who]  # the session's own folder
        wants = [want for *_, want in rows for _ in who] + ["git-guard: git's hooks stay on"] * len(who)
        for call, want, got in zip(calls, wants, guard_run.judge(self.root, guard_run.table(self.tmp), calls), strict=True):
            with self.subTest(**call):
                self.assertTrue(got.startswith(want) if want else got == "", got)

    def test_a_call_that_goes_to_main_and_commits_there_is_refused(self):
        self.git("switch", "-q", "-c", "feat")
        self.git("commit", "-q", "--allow-empty", "-m", "b")
        self.git("switch", "-q", "-c", "work")
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.md").write_text("a\n", encoding="utf-8")
        went, not_ff = "main-guard: this call goes to `main` and commits there", "main-guard: "
        rows = [
            *[(c, went) for c in ("git switch main; git add -A; git commit -m x", "git switch main && git add -A && git commit -m x",
              "git switch main\ngit commit -am x", "git checkout main; git commit -m x", "git checkout main --; git commit -m x", "git switch Main; git commit -m x",
              "git switch -q main; git commit -m x", "git switch feat; git switch main; git commit -m x", "$b = 'main'; git switch $b; git commit -m x",
              "git switch $b; git commit -m x", "git switch -c y; git switch main; git commit -m x", "git switch main; git switch -; git switch -; git commit -m x",
              "git switch main; git checkout docs/a.md; git commit -m x", "git switch main; git checkout feat -- docs/a.md; git commit -m x",
              "git -C docs switch main; git commit -m x", "git switch main; git -C docs commit -m x", "cd docs; git switch main; cd ..; git commit -m x",
              "git -C $x switch main; git commit -m x", "git worktree add ../w main; git -C ../w commit -am x", "git worktree add ../w main; cd ../w; git commit -m x",
              "git worktree add ../w main && git -C ../w/docs commit -m x", "git worktree add ../main; git -C ../main commit -m x",
              "git worktree add ../w feat; git -C ../w switch main; git -C ../w commit -m x", "git -C ../lane switch main; git -C ../lane commit -m x",
              # `--` ends the options of `switch`, a file follows it only for `checkout`; the value of an option is no branch and no folder
              "git switch -- main; git commit -m x", "git switch -q -- main; git commit -am x", "git switch --conflict merge main; git commit -m x",
              "git worktree add --lock --reason why ../w main; git -C ../w commit -m x",
              # `-B` puts a branch that is there already into the new tree
              *(f"git worktree add {b} ../w; git -C ../w commit -m x" for b in ("-B main", "-Bmain", "-fB main", "-B $b")))],
            *[(c, not_ff) for c in ("git switch main; git cherry-pick feat", "git switch main; git revert HEAD", "git switch main; git am x.patch",
              "git switch main; git merge feat", "git switch main; git reset --hard feat", "git worktree add ../w main; git -C ../w merge feat")],
            *[(c, PASS) for c in ("git switch -c y; git commit -m x", "git switch -c y main; git commit -m x", "git checkout -b y main; git commit -m x",
              "git commit -m x; git switch main", "git switch main; git switch -c y; git commit -m x", "git switch main; git switch feat; git commit -m x",
              "git switch main; git switch -; git commit -m x", "git checkout main -- docs/a.md; git commit -m x", "git checkout main docs/a.md; git commit -m x",
              "git switch --detach main; git commit -m x", "git checkout --detach main; git commit -m x", "git switch main; git reset", "git switch main; git reset HEAD", "git switch main; git reset main", "git switch main; git status",
              "git commit -m 'git switch main; git commit'", "git worktree add ../w main; git commit -m x", "git worktree add -b y ../w main; git -C ../w commit -m x",
              "git worktree add ../w feat; git -C ../w commit -m x", "git -C ../lane switch main; git commit -m x", "git switch main; git -C ../lane commit -m x",
              "git clone . ../c; git -C ../c switch main; git -C ../c commit -m x",
              "git switch main; git switch -- feat; git commit -m x", "git switch -c y -- main; git commit -m x", "git switch --detach -- main; git commit -m x",
              "git checkout -- main; git commit -m x", "git worktree add ../w main; git -C ../other commit -m x", "git switch --conflict merge feat; git commit -m x",
              "git worktree add -B y ../w main; git -C ../w commit -m x")],
        ]
        self.git("worktree", "add", "-q", "-b", "lane", str(self.tmp / "lane"))
        who = ("builder", "reviewer", "coordinator", "general")
        roles = {n: {"main_commit": [], **guard_run.ROLES.get(n, {}), "git_argv": [], "delete_guard": False} for n in who}  # this wall alone
        calls = [{"agent": a, "command": c} for c, _ in rows for a in who]
        wants = [want for _, want in rows for _ in who]
        for call, want, got in zip(calls, wants, guard_run.judge(self.root, guard_run.table(self.tmp, roles), calls), strict=True):
            with self.subTest(**call):
                self.assertTrue(got.startswith(want) if want else got == "", got)
        self.git("switch", "-q", "main")
        self.git("switch", "-q", "work")
        said = guard_run.judge(self.root, guard_run.table(self.tmp, roles), [{"agent": "builder", "command": f"git {c}; git commit -m x"}
                                                                            for c in ("switch -", "switch -- -", "checkout '@{-1}'", "switch @{-1}", "switch -q @{-1}", "switch @\\{-1\\}")])
        self.assertEqual([s.startswith(went) for s in said], [True] * 6, said)

    def test_no_role_deletes_the_notes_of_the_owner(self):
        """They type notes in the vault, and its own git lies in it: with the folder all that was ever kept there would go."""
        work = self.root / ".work"
        for x in ("vault/notes", "vault/.git", "kit", "b1/vault", "vault-old"):
            (work / x).mkdir(parents=True)
        at = work.as_posix()
        kept = [(c, None) for c in ("rm .work/vault/n.md", "rm -rf .work/vault", "rm -rf .work/vault/", "Remove-Item -Recurse -Force .work\\vault", "rm -rf .work/v*", "rm -rf .work/vaul?", "rm -rf .work/[v]ault",
                                    "rm -rf .work/vault*", "rm -rf .work/vault/.git", "rm -rf .WORK/Vault", "rm -rf .work/b1 .work/vault", "rm -rf ./.work//./vault", "find .work/vault -name '*.md' -delete",
                                    "gci .work/vault -Recurse | ri", "$v = '.work/vault'; rm -rf $v", "[IO.File]::Delete('.work/vault/n.md')", f"rm -rf {at}/vault", f"cd {at}/vault; rm n.md", f"cd {at}/vault; rm -rf *",
                                    f"cd {at}; rm -rf vault", f"cd {at}; rm -rf v*", f"cd {at}/vault/notes; rm ../n.md", f"cd {at}/kit; rm owner.json", "cd .work/vault; rm n.md")]
        kept += [("rm n.md", f"{at}/vault"), ("rm -rf .git", f"{at}/vault"), ("rm vault/n.md", at), ("rm owner.json", f"{at}/kit")]
        free = [(c, None) for c in ("rm -rf .work/b1", "rm -rf .work/b1/vault", "rm .work/b1/vault/n.md", "rm -rf .work/vault-old", f"cd {at}/b1; rm n.md", f"cd {at}; rm -rf b1",
                                    "python -I tools/kit/kit.py vault build")]
        who = ({"agent": "builder"}, {"agent": "reviewer"}, {"agent": "coordinator"}, {"agent": "general"}, {"agent": "build", "chat": True})
        calls = [{**w, "command": c, **({"workdir": d} if d else {})} for c, d in (*kept, *free) for w in who]
        said = guard_run.judge(self.root, guard_run.table(self.tmp), calls)
        for call, got in zip(calls, said, strict=True):
            with self.subTest(**call):
                if (call["command"], call.get("workdir")) in kept:
                    self.assertTrue(got.startswith("delete-guard: ") and "the owner's notes with their history" in got, got or "passes")
                else:
                    self.assertEqual(got, "")

    def test_a_cd_into_a_folder_that_is_not_there_goes_nowhere(self):
        lane = self.tmp / "lane"
        self.git("branch", "feat")
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        for at in (self.root, lane):
            (at / "a.js").write_text("a\n", encoding="utf-8")
            self.git("add", "a.js", at=at)
        on, not_ff, went = f"main-guard: `{self.root}` is on `main`, where this role", f"main-guard: `{self.root}` is on `main`, where a branch", "main-guard: this call goes to `main`"
        rows = [
            *[(c, self.root, on) for c in ("cd ../gone; git commit -m x", "cd ../gone\ngit add -A\ngit commit -m x", "Set-Location ../gone; git add -A; git commit -m x",
              "pushd ../gone; git commit -m x", "pushd ../lane; pushd ../gone; popd; git commit -m x", "pushd ../gone; popd; git commit -m x", "cd ../gone/a; cd ../b; git commit -m x", "cd a.js; git commit -m x", "cd ../lane; cd ../r; cd ../gone; git commit -m x",
              # nothing before the `cd` makes a folder there
              "echo hi; cd ../gone; git commit -m x", "ls; git status; $x = 'y'; cd ../gone; git commit -m x", "git checkout -q feat -- .; cd ../gone; git commit -m x",
              "cd ../gone; mkdir y; git commit -m x",
              # nor does a git call that reads or commits in another tree
              "git -C ../lane status; cd ../gone; git commit -m x", "git -C ../lane add a.js; git -C ../lane commit -m y; cd ../gone; git commit -m x")],
            ("cd ../gone; git merge feat", self.root, not_ff), ("cd ../gone; git cherry-pick feat", self.root, not_ff),
            *[(c, lane, went) for c in ("cd ../gone; git switch main; git commit -m x", "git switch main; cd ../gone; git commit -m x")],
            *[(c, self.root, PASS) for c in ("mkdir ../x; cd ../x; git init; git commit -m x", "mkdir -p ../x && cd ../x && git init && git commit -m x", "$null = New-Item -ItemType Directory ../x; cd ../x; git init; git commit -m x",
              "(mkdir ../x); cd ../x; git init; git commit -m x", "cp -r ../lane ../x; cd ../x; git commit -m x", "python make.py; cd ../x; git commit -m x", "mkdir ../x; git status; cd ../x; git init; git commit -m x",
              "git worktree add ../x feat; cd ../x; git commit -m x", "git worktree add -b y ../x; cd ../x; git add -A; git commit -m x", "git clone . ../x; cd ../x; git switch -c y; git commit -m x",
              "git -C ../lane switch feat; cd ../lane/new; git commit -m x", "cd ../lane; git commit -m x", "cd ../lan*; git commit -m x", "cd ../gone; cd ../lane; git commit -m x", "pushd ../lane; git commit -m x; popd",
              "cd ../gone; git status", "cd ../gone || mkdir ../gone; cd ../gone; git init; git commit -m x")],
            ("cd ../gone; git commit -m x", lane, PASS), ("cd ../gone; git add -A; git commit -m x", lane, PASS),
            ("pushd web; npm test; popd; git add -A; git commit -m x", lane, PASS), ("Push-Location web; ls; Pop-Location; git commit -m x", lane, PASS),
        ]
        roles = {n: {**guard_run.ROLES.get(n, {}), "main_commit": [], "git_argv": [], "delete_guard": False} for n in ("builder", "reviewer", "coordinator")}  # this wall alone
        calls = [{"agent": a, "command": c, "workdir": str(at)} for c, at, _ in rows for a in roles]
        wants = [want for *_, want in rows for _ in roles]
        for call, want, got in zip(calls, wants, guard_run.judge(self.root, guard_run.table(self.tmp, roles), calls), strict=True):
            with self.subTest(**call):
                self.assertTrue(got.startswith(want) if want else got == "", got)
                self.assertEqual("no such folder" in got, want in (on, not_ff), got)

    def test_a_folder_in_the_letters_of_git_bash(self):
        lane = self.tmp / "lane"
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        self.git("commit", "-q", "--allow-empty", "-m", "b", at=lane)
        self.git("branch", "feat", "lane")
        for at in (self.root, lane):
            (at / "docs").mkdir()
            for name in ("a.js", "docs/a.md"):
                (at / name).write_text("a\n", encoding="utf-8")
        on, unread = "main-guard: `", "main-guard: a `git commit` or `git merge` after a `cd` this check cannot read"
        ends = ("merge feat", "commit -am x", "cherry-pick feat", "reset --hard feat")
        both = lambda f, end: (f"cd {f} && git {end}", f"git -C {f} {end}")
        rows = [(c, lane, unread) for end in ends for f in ("$'../r'", "$'\\x2ftmp'") for c in both(f, end)]  # on each system: bash's own quotes, and a folder told by another word than `cd`
        rows += [(c, lane, unread) for c in ("env -C ../r git merge feat", "env -i A=1 --chdir=../r git commit -am x", "CDPATH=..; cd r && git merge feat", "export CDPATH=..; cd r && git commit -am x")]
        rows += [(c, lane, PASS) for c in ("env A=1 git -C ../lane commit -m x", "cd ../lane && git commit -m x")]
        if os.name == "nt":
            drive, rest = self.root.resolve().drive[0].lower(), self.root.resolve().as_posix()[3:]
            r, up = f"/{drive}/{rest}", "../" * 40
            rows += [(c, lane, on) for end in ends for f in (r, f"/{drive.upper()}/{rest}", f"'/{drive}\\{rest}'", f"/{drive} && cd {rest}", f"{r}/docs/..") for c in both(f, end) if "&&" not in f or c.startswith("cd")]
            rows += [(c, lane, unread) for end in ends for f in (f"/tmp/../{drive}/{rest}", f"/proc/cygdrive/{drive}/{rest}", f"///{drive}/{rest}", f"/./{drive}/{rest}", f"//{drive}/{rest}", f"/cygdrive/{drive}/{rest}", f"/mnt/{drive}/{rest}",
                                                                 "/tmp/r", f"/[{drive}]/{rest}", f"{up}{drive}/{rest}", f"{drive}:{rest}") for c in both(f, end)]
            rows += [(c, lane, on) for c in (f"pushd {r}; git merge feat", f"git -C /{drive} -C {rest} merge feat", f"git -C {r} commit -m x {r}/a.js", f"git -C {r} add {r}/a.js; git -C {r} commit -m x", f"echo b > {r}/b.js; git -C {r} add {r}/b.js; git -C {r} commit -m x")]
            rows += [("git merge feat", w, on) for w in (r, f"/cygdrive/{drive}/{rest}", f"/mnt/{drive}/{rest}")]  # OpenCode itself reads these three for `workdir`
            rows += [(c, self.root, PASS) for c in (f"cd {r}/../lane && git commit -am x", f"git -C {r}/../lane merge feat", f"git -C {r} status", "cd /tmp/x && git status")]
            rows += [(f"git -C {r} commit -m x {r}/docs/a.md", lane, "docs")]
        roles = {"builder": {**guard_run.ROLES["builder"], "main_commit": ["docs/"], "git_argv": [], "delete_guard": False}}  # this wall alone
        said = guard_run.judge(self.root, guard_run.table(self.tmp, roles), [{"agent": "builder", "command": c, "workdir": str(w)} for c, w, _ in rows])
        for (command, _, want), got in zip(rows, said, strict=True):
            with self.subTest(command=command):
                self.assertTrue(got == "" if want in (PASS, "docs") else got.startswith(want), got)

    def test_how_a_path_of_git_bash_is_read(self):
        paths = [["/c/x", "c:/x"], ["/C/x/../y", "C:/y"], ["/c", "c:/"], ["/c\\x", "c:/x"], ["/c/../d/x", None], ["/tmp/../c/x", None], ["//c/x", None], ["\\c\\x", None], ["/cx/y", None], ["c:/x", "c:/x"], ["x/c", "x/c"]]
        moves = [["C:/a/b", "..", True], ["C:/a/b", "../../..", False], ["C:/a", "../../c/x", False], ["C:/a", "/c/x", True], ["C:/a", "/tmp", False], ["C:/a", "c:x", False], ["C:/a", "$'x'", False]]
        run = f"const m = await import({json.dumps((guard_run.GUARD / 'git_argv.mjs').as_uri())}), [p, g] = {json.dumps([paths, moves])};" + \
            "console.log(JSON.stringify([p.map(([x]) => [m.onDisk(x, true), m.onDisk(x, false)]), g.map(([at, to]) => m.goes([at], to, '', true) !== null)]))"
        got, went = json.loads(subprocess.run([guard_run.NODE, "--input-type=module", "-e", run], check=True, capture_output=True, text=True, encoding="utf-8").stdout)
        self.assertEqual([[want, typed] for typed, want in paths], got)  # elsewhere `/c/x` is a folder like any other
        self.assertEqual([want for *_, want in moves], went)

    def test_a_folder_the_call_makes_belongs_to_the_tree_it_lies_in(self):
        lane = self.tmp / "lane"
        self.git("branch", "feat")
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        (self.root / "docs").mkdir()
        (self.root / "docs" / "a.md").write_text("a\n", encoding="utf-8")
        self.git("add", "docs/a.md")
        self.git("commit", "-q", "-m", "docs")  # a clean tree: the guard finds no file to name but the new folder
        on, not_ff, went = f"main-guard: `{self.root}` is on `main`, where this role", f"main-guard: `{self.root}` is on `main`, where a branch", "main-guard: this call goes to `main`"
        on_docs = f"main-guard: `{self.root / 'docs'}` is on `main`, where this role"
        end = "git add .; git commit -m x"
        rows = [
            *[(c, self.root, on) for c in (f"mkdir new; cd new; {end}", "mkdir -p new/a && cd new/a && git add . && git commit -m x", f"md new; Set-Location new; {end}", f"MKDIR new; pushd new; {end}",
              f"New-Item -ItemType Directory new; cd new; {end}", f"$null = New-Item -ItemType Directory -Force -Path new; cd new; {end}", f"ni new -ItemType Directory | Out-Null; cd new; {end}",
              f"if (-not (Test-Path new)) {{ mkdir new }}; cd new; {end}", f"[ -d new ] || mkdir new; cd new; {end}", f"test -d new || mkdir new; cd new; {end}", f"mkdir new; cd new; echo hi > a.js; touch b.js; {end}",
              f"mkdir new; Set-Content new/a.js x; cd new; {end}", "mkdir new; git -C new add .; git -C new commit -m x", "mkdir new; cd new; git commit -am x", "mkdir new; cd new; git commit -m x a.js",
              f"mkdir ../r/new; cd ../r/new; {end}", f"if (!(Test-Path new)) {{ mkdir new }}; cd new; {end}")],
            *[(c, self.root, on_docs) for c in (f"mkdir docs/new; cd docs; cd new; {end}", "mkdir docs/new; cd docs/new; git commit -m x a.js", "mkdir docs/new; cd docs/new; git commit -m x ../../a.js")],
            ("mkdir new; cd new; git merge feat", self.root, not_ff), ("mkdir new; cd new; git reset --hard feat", self.root, not_ff),
            ("mkdir new; cd new; git switch main; git commit -m x", lane, went), ("git switch main; mkdir new; cd new; git commit -m x", lane, went),
            *[(c, self.root, PASS) for c in (f"mkdir new; cd new; git init; {end}", f"mkdir -p new && cd new && git init -q && {end}", f"$null = New-Item -ItemType Directory new; cd new; git init; {end}", f"git init new; cd new; {end}", f"git init new; mkdir y; cd new; {end}",
              f"git clone ../lane new; cd new; git switch -c y; {end}", f"mkdir new; git worktree add new/w feat; cd new/w; {end}", f"git worktree add ../w; cd ../w; {end}", f"mkdir ../w; git worktree add ../w feat; cd ../w; {end}",
              f"mkdir ../lane/new; cd ../lane/new; {end}", f"mkdir new; cd ../lane; {end}", f"mkdir new; {end.replace('git', 'git -C ../lane')}", f"New-Item -ItemType Junction new -Target ../lane; cd new; {end}",
              f"mkdir ../x; cd ../x; {end}", "mkdir new; cd new; git status")],
            (f"mkdir new; cd new; {end}", lane, PASS), (f"mkdir -p docs/a/b; cd docs/a/b; {end}", lane, PASS),
        ]
        roles = {n: {"main_commit": [], "main_merge_ff_only": True, "git_argv": [], "delete_guard": False} for n in ("builder", "reviewer", "coordinator")}  # this wall alone
        calls = [{"agent": a, "command": c, "workdir": str(at)} for c, at, _ in rows for a in roles]
        # a role that commits `docs/` by hand does so from a new folder there as well, and nothing else
        roles["docs"] = {**roles["builder"], "main_commit": ["docs/"]}
        calls += [{"agent": "docs", "command": c} for c in (f"mkdir docs/new; cd docs/new; {end}", "mkdir docs/new; cd docs/new; git commit -m x a.md", "mkdir docs/new; cd docs/new; git commit -m x ../a.md",
                                                           f"mkdir new; cd new; {end}", "mkdir docs/new; cd docs/new; git commit -m x ../../a.js")]
        wants = [want for *_, want in rows for _ in range(3)] + [PASS] * 3 + [on, on_docs]
        for call, want, got in zip(calls, wants, guard_run.judge(self.root, guard_run.table(self.tmp, roles), calls), strict=True):
            with self.subTest(**call):
                self.assertTrue(got.startswith(want) if want else got == "", got)

    def test_what_a_call_writes_and_then_commits_counts_by_the_name_it_stages(self):
        lane = self.tmp / "lane"
        self.git("branch", "feat")
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        (self.root / "docs").mkdir()
        for name in ("docs/a.md", "k.js"):
            (self.root / name).write_text("a\n", encoding="utf-8")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "docs")  # a clean tree: git names no file before the call has run
        end, on = "git commit -m x", f"main-guard: `{self.root}` is on `main`, where this role commits by hand only "
        at_docs = on.replace(str(self.root), str(self.root / "docs"))
        rows = [  # the call, the file its refusal names, a refusal also for a role that commits `docs/` by hand
            *[(f"{c}; {end}", name, True) for c, name in (("echo hi > b.js; git add .", "."), ("Set-Content b.js hi; git add b.js", "b.js"), ("echo hi | tee b.js; git add ./b.js", "b.js"),
              ("python make.py; git add -A", "any changed file"), ("python make.py; git add -u", "any changed file"), ("python make.py; git add docs/a.md b.js", "b.js"),
              ("python make.py; git add docs/a.md; git add b.js", "b.js"), ("python make.py; git add docs/../b.js", "b.js"), ("python make.py; git add ..b.js", "..b.js"), ("python make.py; git add $f", "$f"), ("$f = 'b.js'; python make.py; git add $f", "b.js"),
              ("python make.py; git -C docs add ../b.js", "b.js"), ("python make.py; git add docs/a.md --pathspec-from-file=l", "any changed file"), ("cd ../gone; echo hi > b.js; git add b.js", "b.js"),
              ("mkdir b; echo hi > b/c.js; git add b", "b"), ("git rm -q k.js", "k.js"), ("git mv docs/a.md l.js", "l.js"), ("git checkout feat -- k.js", "k.js"), ("git checkout feat k.js", "k.js"),
              ("git restore -s feat -S .", "any changed file"), ("git apply --index p", "any changed file"), ("git apply -3 p", "any changed file"), ("git stash pop --index", "any changed file"),
              ("git update-index --add b.js", "any changed file"))],
            ("echo hi > b.js; git add b.js; git commit -m x docs/a.md", "docs/a.md", False),  # by path: that file alone
            ("echo hi > k.js; git commit -am x", "any changed file", True), ("python make.py && git commit --all -m x", "any changed file", True),
            *[(f"{c}; {end}", name, False) for c, name in (("python make.py; git add docs/a.md", "docs/a.md"), ("echo hi > docs/b.md; git add docs", "docs"), ("python make.py; git add -A docs/", "docs"),
              ("$f = 'docs/b.md'; echo hi > $f; git add $f", "docs/b.md"), ("mkdir docs/n; echo hi > docs/n/a.md; git -C docs/n add a.md", "docs/n/a.md"), ("git checkout -q main; echo hi > docs/b.md; git add docs/b.md", "docs/b.md"), ("git rm -q docs/a.md", "docs/a.md"),
              (f"python make.py; git add '{self.root / 'docs' / 'a.md'}'", "docs/a.md"))],
            *[(c, None, False) for c in (f"git status; git add .; {end}", f"git diff | head; git add -A; {end}", f"python make.py; {end}", f"cd ../lane; echo hi > b.js; git add .; {end}",
              "echo hi > b.js; git -C ../lane add .; git -C ../lane commit -m x", f"git -C ../lane add b.js; git -C ../lane rm k.js; {end}", f"git checkout -- k.js docs/a.md; {end}", f"git checkout -b y main; {end}",
              f"git restore k.js; {end}", f"git restore -S k.js; {end}", f"git apply p; git stash pop; {end}", "python make.py; git add b.js; git status", f"python make.py; {end}; git add b.js")],
        ]
        rows += [(f"cd docs; echo hi > n.md; git add .; {end}", "docs", False), (f"cd docs; python make.py; git add ../b.js; {end}", "b.js", True)]
        none = {"main_merge_ff_only": True, "git_argv": [], "delete_guard": False}  # this wall alone
        roles = {"builder": {**none, "main_commit": []}, "docs": {**none, "main_commit": ["docs/"]}}
        calls = [{"agent": a, "command": c} for c, *_ in rows for a in roles]
        wants = [name if a == "builder" or both else None for _, name, both in rows for a in roles]
        for call, name, got in zip(calls, wants, guard_run.judge(self.root, guard_run.table(self.tmp, roles), calls), strict=True):
            with self.subTest(**call):
                self.assertTrue(got.startswith((on, at_docs)) if name else got == "", got)
                self.assertIn(f" {name} " if name else "", f" {got.split(', not ')[-1].split('. A lane')[0]} ")

        # a call that leaves `main` before it commits is told to do that in a call of its own, one that stays there is not
        (self.root / "w").mkdir()
        rest = f"echo hi > b.js; git add .; {end}"
        rows = [
            *[(c, True) for c in (*(f"{c}; {rest}" for c in ("git switch -c y", "git checkout -q -b y", "git switch feat", "git switch --detach", "git switch -c $n", "git switch $n", "git switch -c y; mkdir new; cd new",
              "git switch main; git switch -c y", "git worktree add -b y w; cd w")), "git switch -c y && echo hi > b.js && git add -A && git commit -m x", "git checkout -b y; python make.py; git commit -am x")],
            *[(f"{c}; {rest}", False) for c in ("git status", "git switch main", "git switch nope", "git switch -c y; git switch main", "git switch -c y; git switch -", "git -C ../lane switch -c y", "git worktree add -b y ../w")],
            (f"git worktree add -b y ../w; cd ../w; {rest}", None),
        ]
        judge = lambda cs: guard_run.judge(self.root, guard_run.table(self.tmp, roles), [{"agent": "builder", "command": c} for c in cs])
        for (call, told), got in zip(rows, judge([c for c, _ in rows]), strict=True):
            with self.subTest(call=call):
                self.assertTrue(got == "" if told is None else "is on `main`, where this role commits by hand only " in got, got)
                self.assertEqual("goes in a call of its own, first" in got, bool(told), got)
        self.git("switch", "-q", "-c", "y")
        self.assertEqual(judge([rest]), [""])  # the way it is told

    def test_a_git_that_gives_no_answer_opens_no_way_to_main(self):
        self.git("switch", "-q", "-c", "work")
        lane, bare = self.tmp / "lane", self.tmp / "none"
        self.git("worktree", "add", "-q", str(lane), "main")
        bare.mkdir()
        (lane / "src").mkdir()
        link(self.tmp / "linked", lane / "src")
        self.addCleanup(lambda at=self.tmp / "linked": os.unlink(at) if at.is_symlink() else os.rmdir(at))
        (self.tmp / "stray" / ".git").mkdir(parents=True)  # git takes an empty `.git` for none
        (self.tmp / "stray" / "new").mkdir()
        (self.root / "nest" / ".git").mkdir(parents=True)  # one inside a repository: git goes on upward, to `main`
        (lane / "x.js").write_text("x\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(lane), "add", "x.js"], check=True)
        went, on, again = "main-guard: this call goes to `main`", f"main-guard: `{lane}` is on `main`", "main-guard: git gave this check no answer"
        head, top, before = "symbolic-ref -q HEAD", "rev-parse --show-toplevel", "@{-1}"
        lost = ("ETIMEDOUT", "EAGAIN", 128, 3221225794, "nothing")
        rows = [  # (command, its folder, the git call that fails, how, how often, "" or how the refusal starts)
            *[(c, lane, head, how, 99, again) for how in lost for c in ("git commit -m x", "git merge feat", "git revert HEAD", "git branch -u feat")],
            *[("git commit -m x", lane, q, how, 99, again) for how in lost[:4] for q in ("--verify MERGE_HEAD", "--verify HEAD", "diff --cached")],
            ("git commit -m x", lane, "--verify MERGE_HEAD", "nothing", 99, again), ("git commit -m x", lane, "--verify HEAD", 1, 1, on),
            *[(c, self.root, top, how, 99, again) for how in lost for c in ("git switch main; git commit -m x", "git switch main; git merge feat")],
            *[(f"git {c}; git commit -m x", self.root, before, how, 99, again) for how in ("ETIMEDOUT", "EAGAIN", 3221225794, "nothing") for c in ("switch -", "checkout '@{-1}'")],
            ("git switch -; git commit -m x", self.root, before, 128, 99, went),  # no branch before it, or no reflog: it counts as `main`
            ("git commit -m x", self.tmp / "linked", head, 128, 99, again), ("git commit -m x", self.root / "nest", head, 128, 99, again),
            ("git commit -m x", self.root, head, "hang", 99, again),
            *[(c, self.tmp / "stray" / "new", "nosuch", 1, 0, PASS) for c in ("git init; git add .; git commit -m x", "git commit -m x")],
            # one failure is asked again, and the answer stands
            *[("git commit -m x", lane, head, how, 1, on) for how in lost], *[("git commit -m x", self.root, head, how, 1, PASS) for how in lost],
            *[("git switch -; git commit -m x", self.root, q, "ETIMEDOUT", 1, went) for q in (top, before)],
            # a git that never answers shuts no call that cannot go to `main`, and "no repository" is an answer
            *[(c, at, "", "ETIMEDOUT", 99, PASS) for at in (lane, self.root) for c in ("git status", "git add x.js", "git switch main", "git push origin work", "git fetch", "git log -3")],
            ("git commit -m x", bare, "nosuch", 1, 0, PASS), *[("git commit -m x", at / "gone", "nosuch", 1, 0, PASS) for at in (self.tmp, lane)],
        ]
        roles = {"builder": {"main_commit": [], "git_argv": [], "delete_guard": False}}  # this wall alone
        calls = [{"agent": "builder", "command": c, "workdir": str(at), "fail": {"on": q, "how": how, "times": n}} for c, at, q, how, n, _ in rows]
        for call, (*_, want), got in zip(calls, rows, guard_run.judge(self.root, guard_run.table(self.tmp, roles), calls), strict=True):
            with self.subTest(**call):
                self.assertTrue(got.startswith(want) if want else got == "", got)
        self.git("switch", "-q", "--detach")
        self.git("switch", "-q", "work")
        self.assertEqual(guard_run.judge(self.root, guard_run.table(self.tmp, roles), [{"agent": "builder", "command": "git switch -; git commit -m x"}]), [PASS],
                         "back to a commit, no branch")

    def test_quoted_words_pass_when_they_only_show(self):
        agents = ("builder", "reviewer", "coordinator")
        said = guard_run.judge(self.root, guard_run.table(self.tmp), [{"agent": a, "command": c} for c, _ in SHOWN for a in agents])
        for ((command, want), agent), got in zip([(c, a) for c in SHOWN for a in agents], said, strict=True):
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(want) if want else got == "", got)

    def test_the_owners_build_chat_is_refused_only_what_can_lose_work(self):
        (self.root / "src").mkdir()
        for name in ("a.js", "b.js"):
            (self.root / "src" / name).write_text("a\n", encoding="utf-8")
        for folder in (".opencode/plugins", "core/guard"):
            (self.root / folder).mkdir(parents=True)
            (self.root / folder / "x.mjs").write_text("a\n", encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "b")
        (self.root / "src" / "a.js").write_text("b\n", encoding="utf-8")
        lane = self.tmp / "r-wt" / "lane"
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        self.git("worktree", "add", "-q", "-b", "nested", str(self.root / "nested"))
        link(self.root / "olink", lane)
        self.addCleanup(lambda at=self.root / "olink": os.unlink(at) if at.is_symlink() else os.rmdir(at))
        call = lambda c, **more: {"agent": "build", "command": c.replace("{lane}", lane.as_posix()), "chat": True, **more}
        broken = self.tmp / "broken"
        broken.mkdir()
        (broken / "roles.json").write_text("{", encoding="utf-8")
        for name, table, cases, more in (
                ("chat", guard_run.TABLE, CHAT, {}), ("another session's child", guard_run.TABLE, CLOSED, {"chat": False}),
                ("table unreadable", broken / "roles.json", CLOSED, {}), *[(f"{a} in a chat", guard_run.TABLE, CLOSED, {"agent": a})
                                                                           for a in ("general", "explore", "plan", "x", "constructor")]):
            for (command, want), got in zip(cases, guard_run.judge(self.root, table, [call(c, **more) for c, _ in cases]), strict=True):
                with self.subTest(who=name, command=command):
                    self.assertTrue(got.startswith(want) if want else got == "", got)
                    self.assertTrue(not got or "fix: " in got or "owner" in got or "write" in got or "deletes in" in got, got)
        unread = [call(c, fail={"on": "worktree list", "how": how}) for how in (1, "ETIMEDOUT")
                  for c in ("rm nested/src/a.js", "rm src/a.js", "rm -rf {lane}", "rm {lane}/src/a.js")]  # which trees there are is not known then
        for ask, got in zip(unread, guard_run.judge(self.root, guard_run.TABLE, unread), strict=True):
            with self.subTest(ask):
                self.assertTrue(got.startswith("delete-guard"), got)

    def test_a_session_counts_as_the_owners_chat_only_when_it_is_read_as_one(self):
        run = """const { plugin } = await import(process.argv[1]), [root, roles] = process.argv.slice(2), said = []
for (const [id, get] of [["ses_a", async () => ({ id: "ses_a" })], ["ses_a", async () => ({ data: { id: "ses_a", parentID: null } })],
  ["ses_a", async () => ({ id: "ses_a", parentID: "ses_b" })], ["ses_a", async () => ({ data: { id: "ses_a", parentID: "ses_b" } })],
  ["ses_kit1", async () => ({ id: "ses_kit1" })], ["ses_a", async () => { throw new Error("away") }], ["ses_a", async () => undefined],
  ["ses_a", async () => ({ id: "ses_b" })], [undefined, async () => ({ id: "ses_b" })], ["ses_a", async () => ({ id: "ses_a", parent_id: "ses_b" })]]) {
  let hook
  await plugin({ root, roles, kit: "", begin: () => "" }).setup({ session: { get }, tool: { hook: async (_, f) => { hook = f } } })
  said.push(await hook({ tool: "shell", agent: "build", sessionID: id, input: { command: "git stash" } }).then(() => "", (x) => x.message))
}
console.log(JSON.stringify(said))"""
        done = subprocess.run([guard_run.NODE, "--input-type=module", "-e", run, (guard_run.GUARD / "git-guard.js").as_uri(),
                               str(self.root), str(guard_run.TABLE)], check=True, capture_output=True, text=True, encoding="utf-8",
                              cwd=self.root, timeout=60)
        said = json.loads(done.stdout.splitlines()[-1])
        self.assertEqual([s == "" for s in said], [True, True] + [False] * 8, said)

    def test_the_reviewers_own_copy_passes_and_leaves_no_entry_in_the_worktree_list(self):
        brief = " ".join((guard_run.GUARD.parent / "roles/briefs/reviewer.md").read_text(encoding="utf-8").split())
        lane, copy = self.tmp / "copied", self.tmp / "p-b1-12345678"
        self.git("worktree", "add", "-q", "--detach", str(lane))
        before, head = self.git("worktree", "list"), self.git("rev-parse", "HEAD").strip()
        said = [c for c in re.findall(r"`([^`]+)`", brief) if "<folder>" in c]
        for mark, value in (("<lane>", lane), ("<folder>", copy), ("<head>", head)):
            said = [c.replace(mark, value.as_posix() if isinstance(value, Path) else value) for c in said]
        self.assertEqual(guard_run.judge(self.root, guard_run.TABLE, [{"agent": "reviewer", "command": c} for c in said]), [""] * len(said), said)
        for command in [c for c in said if c.startswith("git ")]:
            subprocess.run(shlex.split(command), cwd=self.root, check=True, capture_output=True)
        self.assertEqual((self.git("rev-parse", "HEAD", at=copy).strip(), self.git("worktree", "list")), (head, before))

    def test_a_role_the_table_does_not_name_gets_every_rule(self):
        roles, kit = guard_run.table(self.tmp), self.tmp / "kit.json"
        reg = json.loads(roles.read_text(encoding="utf-8"))
        reg["roles"]["bare"] = {"model": "x"}  # the table says nothing of its rules
        del reg["roles"]["coordinator"]  # a set of the kit's code alone is no entry
        roles.write_text(json.dumps(reg), encoding="utf-8")
        kit.write_text(json.dumps({"roles": {"judge": {}, "expert": {"model": "opus-5.6", "effort": "high", "edit": [".work/**"], "may_spawn": [],
                                                                     "deny": ["question", {"shell": "npm ci", "why": "w"}]}}}), encoding="utf-8")
        calls = [("rm -rf src", "delete-guard: "), ("git reset --hard", "git-guard: "), ("git clean -fdx", "git-guard: "),
                 ("git push origin HEAD:main", "main-guard: "), ("git commit -m x -- a.js", "main-guard: "),
                 *[(f"git {c}", "git-guard: ") for c in ("commit --amend", "branch -D x", "worktree prune", "push", "commit --no-verify -m x", "stash")]]
        agents = ("general", "plan", "helper", "explore", "", "bare", "coordinator", "judge", "expert")  # the last two: the project's own
        said = guard_run.judge(self.root, roles, [{"agent": a, "command": c} for a in agents for c, _ in calls], kit)
        for (agent, (command, want)), got in zip([(a, c) for a in agents for c in calls], said, strict=True):
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(want), got)

    def test_a_refusal_names_the_file_its_reader_may_edit(self):
        kit, own, bad = self.tmp / "kit.json", self.tmp / "core" / "roles", self.tmp / "bad"
        own.mkdir(parents=True), bad.mkdir()
        (bad / "roles.json").write_text("{", encoding="utf-8")
        push, new = {"agent": "builder", "command": "git push"}, {"agent": "new", "command": "git reset --hard"}
        table, kits = guard_run.table(self.tmp), guard_run.table(own)
        for roles, call, want in ((table, new, "a role that `.kit/kit.json` adds gets the same; fix: a role of the kit does it"), (table, push, "the coordinator runs a plain"),
                                  (kits, new, "names it under `roles` in `core/roles/roles.json`"), (kits, push, "in `core/roles/roles.json`"),
                                  (bad / "roles.json", new, "the owner puts roles.json right")):
            with self.subTest(roles=roles.parent.name, agent=call["agent"]):
                self.assertIn(want, guard_run.judge(self.root, roles, [call])[0])
        kit.write_text("{", encoding="utf-8")
        self.assertIn("the owner puts .kit/kit.json right", guard_run.judge(self.root, table, [new], kit)[0])

    def test_kit_settings_back_opens_no_other_way_to_throw_work_away(self):
        """The coordinator's one way back for `.kit/kit.json` is a command of the kit, also when that file cannot be read. git's own ways stay shut, for that file too."""
        roles, kit = guard_run.table(self.tmp), self.tmp / "kit.json"
        self.git("commit", "-q", "--allow-empty", "-m", "b")
        back = "python -I -X utf8 tools/kit/kit.py settings back"
        shut = ["git restore .kit/kit.json", "git restore --staged --worktree -- .kit/kit.json", "git checkout -- .kit/kit.json", "git checkout HEAD~1 -- .kit/kit.json",
                "git restore --source HEAD~1 .kit/kit.json", "git restore .", "git restore src/a.js", "git restore .kit", "git reset --hard", f"{back}; git restore .", f"{back} && git checkout -- src/a.js"]
        for text in ("{}", "{", ""):
            kit.write_text(text, encoding="utf-8")
            said = guard_run.judge(self.root, roles, [{"agent": "coordinator", "command": c} for c in (back, *shut)], kit)
            with self.subTest(text=text):
                self.assertEqual(said[0], "")
                self.assertEqual([c for c, why in zip(shut, said[1:], strict=True) if not why.startswith("git-guard: ")], [])
                self.assertEqual(["the coordinator brings back: `kit settings back`" in x for x in said[1:7]], [True] * 5 + [False])
        self.assertIn("the coordinator runs `kit settings back`", said[1])  # and why every rule holds

    def test_a_table_that_cannot_be_read_closes_every_role(self):
        calls = [("builder", "git restore a"), ("any", "git rm a"), ("any", "git commit --no-verify -m x"), ("any", "git rebase x"),
                 ("reviewer", "git push"), ("any", "rm src/a.js"), ("coordinator", "git commit -am x"), ("any", "git merge lane")]
        file = self.tmp / "roles.json"
        (self.root / "a.js").write_text("a\n", encoding="utf-8")
        for text in UNREADABLE:
            file.unlink(missing_ok=True)
            if text is not None:
                file.write_text(text, encoding="utf-8")
            said = guard_run.judge(self.root, file, [{"agent": a, "command": c} for a, c in [*calls, ("any", "git status")]])
            for (agent, command), got in zip(calls, said):
                with self.subTest(text=text, agent=agent, command=command):
                    self.assertIn("roles.json could not be read", got)
            self.assertEqual(said[-1], "")

    def test_a_project_table_that_kit_roles_check_refuses_closes_every_role(self):
        roles, kit = guard_run.table(self.tmp), self.tmp / "kit.json"
        docs, drop = {"agent": "coordinator", "command": "git commit -m x -- docs/a.md"}, {"agent": "builder", "command": "git rebase x", "workdir": str(self.tmp / "lane")}
        self.git("worktree", "add", "-q", "-b", "lane", str(self.tmp / "lane"))
        own = {"agent": "judge", "command": "git reset --hard"}
        ban = {"shell": "npm ci", "why": "w"}
        good = [None, "null", *map(json.dumps, [{}, {"links": []}, {"roles": {}}, *[{"roles": {n: r}} for n, r in (("builder", {"deny": ["shell", ban], "model": "x", "effort": "low", "may_spawn": []}),
                ("judge", {"edit": [], "deny": [ban]}), ("judge", {"edit": [".work/**"]}))]])]
        bad = ["{", "[]", *[json.dumps({"roles": r}) for r in (
            [], None, "x", {"judge": []}, {"judge": None}, {"builder": "x"},
            *[{n: {"agent": a}} for n in ("judge", "builder", "coordinator") for a in (  # each a try to widen
                {"git_argv": []}, {"delete_guard": False}, {"main_commit": ["src/"]}, {"main_merge_ff_only": False}, {"own_lane": True},
                {"owner_chat": True}, {"outward_allow": ["git push"]}, {}, None)],
            *[{n: {k: True}} for n in ("judge", "builder") for k in ("reviews", "default", "on", "git_argv")],
            *[{"builder": {"deny": d}} for d in ("npm ci", {}, None, [{"shell": "npm ci"}], [{"shell": "", "why": "w"}], [{**ban, "x": 1}], [1], ["bash"])],
            {"builder": {"edit": []}}, {"build": {"deny": []}}, {"Judge": {}}, {"constructor": {}}, {"a b": {}}, {"": {}})]]
        self.git("switch", "-q", "main")
        for text, closed in [*[(x, False) for x in good], *[(x, True) for x in bad]]:
            kit.unlink(missing_ok=True)
            if text is not None:
                kit.write_text(text, encoding="utf-8")
            said = guard_run.judge(self.root, roles, [docs, drop, own], kit)
            with self.subTest(text=text):
                self.assertEqual([bool(s) for s in said], [closed, closed, True], said)
                self.assertTrue(not closed or all("the owner puts .kit/kit.json right" in s for s in said), said)
        for part, why in (({"constructor": {}}, "a name is small letters"), ({"toString": {}}, "a name is small letters"),
                          *[({"builder": {"deny": d}}, "`deny` holds tools") for d in ("npm ci", {}, None)]):
            kit.write_text(json.dumps({"roles": part}), encoding="utf-8")
            with self.subTest(part=part):
                self.assertIn(why, guard_run.judge(self.root, roles, [docs], kit)[0], "the refusal tells the owner what to put right")

    def test_the_hooks_keep_what_kit_deploy_remove_finds_them_by(self):
        """`kit deploy --remove` (`core/deploy/remove.py`) knows a hook of the kit by the path in its text, compares it with
        the export `TEXT`, and puts `<name>.main-chained` back."""
        file, hooks = guard_run.GUARD / "main_hook.mjs", self.root / ".git" / "hooks"
        hooks.mkdir(exist_ok=True)
        (hooks / "pre-push").write_text("#!/bin/sh\n# his\n", encoding="utf-8", newline="\n")
        subprocess.run([guard_run.NODE, str(file), "install", str(self.root)], check=True, capture_output=True, timeout=60)
        done = subprocess.run([guard_run.NODE, "--input-type=module", "-e", "const { TEXT } = await import(process.argv[1]); console.log(JSON.stringify(TEXT))",
                               file.as_uri()], check=True, capture_output=True, text=True, encoding="utf-8", timeout=60)
        texts = json.loads(done.stdout)
        self.assertEqual({n: (hooks / n).read_bytes().decode("utf-8") for n in texts}, texts)
        self.assertEqual(["tools/kit/guard/main_hook.mjs" in t for t in texts.values()], [True, True, True])
        self.assertEqual((hooks / "pre-push.main-chained").read_text(encoding="utf-8"), "#!/bin/sh\n# his\n")

    def test_the_line_in_a_refusal_ends_the_merge_that_it_left_open(self):
        """git keeps the merge of a refused `git pull` open, and `kit pull` waits for that."""
        run = lambda *a: subprocess.run(a, cwd=self.root, capture_output=True, text=True, encoding="utf-8", timeout=60)
        self.git("switch", "-q", "-c", "theirs"), (self.root / "their.js").write_text("x", "utf-8"), self.git("add", "their.js"), self.git("commit", "-q", "-m", "theirs")
        self.git("switch", "-q", "main"), self.git("commit", "-q", "--allow-empty", "-m", "ours")
        run(guard_run.NODE, str(guard_run.GUARD / "main_hook.mjs"), "install", str(self.root))
        said, merging = run("git", "merge", "--no-edit", "theirs"), self.root / ".git/MERGE_HEAD"
        self.assertEqual((said.returncode != 0, merging.exists()), (True, True), said.stderr)
        line = re.search(r"`(git merge --abort); python3? -I -X utf8 tools/kit/kit\.py pull`", said.stderr)
        self.assertTrue(line, said.stderr)
        self.assertEqual((run(*line[1].split()).returncode, merging.exists(), (self.root / "their.js").exists()), (0, False, False))

    def test_a_checkout_that_calls_its_branch_Main_is_on_main(self):
        self.git("symbolic-ref", "HEAD", "refs/heads/Main")
        said = guard_run.judge(self.root, guard_run.table(self.tmp), [{"agent": "coordinator", "command": c} for c in (
            "git commit -m x -- src/a.js", "git merge lane")])
        same = (self.root / ".GIT").exists()  # to some disks `Main` is another branch, with no commit yet: there the first call harms nothing
        self.assertEqual([s[:12] for s in said], ["main-guard: " if same else "", "main-guard: "], said)

    def test_only_the_checkout_on_main_installs_its_hooks(self):
        lane = self.tmp / "lane"
        self.git("worktree", "add", "-q", "-b", "lane", str(lane))
        hooks = [self.root / ".git" / "hooks" / n for n in ("reference-transaction", "pre-push")]
        run = "const g = await import(process.argv[1]); console.log(g.start(process.argv[2]))"
        for at, there in ((lane, False), (self.root, True)):
            subprocess.run([guard_run.NODE, "--input-type=module", "-e", run, (guard_run.GUARD / "git_guard.mjs").as_uri(),
                            str(at)], check=True, capture_output=True, timeout=60)
            with self.subTest(at=at.name):
                self.assertEqual([h.exists() for h in hooks], [there, there])

    def test_a_start_that_git_does_not_answer_says_so_and_is_made_up_for(self):
        run = """import cp from "node:child_process"
import { existsSync } from "node:fs"
import { syncBuiltinESMExports } from "node:module"
const [file, root, roles, how] = process.argv.slice(1), real = cp.execFileSync, log = [], out = []
let bad = true, asked = 0
cp.execFileSync = (...a) => { asked++; if (bad) throw Object.assign(new Error("planted"), how === "128" ? { status: 128 } : { status: null, code: how }); return real(...a) }
syncBuiltinESMExports()
console.error = (x) => log.push(x)
let hook
const { plugin } = await import(file), there = () => existsSync(root + "/.git/hooks/reference-transaction")
const call = () => hook({ tool: "shell", agent: "coordinator", sessionID: "ses_a", input: { command: "git status" } })
await plugin({ root, roles, kit: "" }).setup({ session: { get: async () => ({}) }, tool: { hook: async (_, f) => { hook = f } } })
out.push(there(), log.join().includes("main hook not installed: " + (how === "128" ? "not a repository" : `git gave no answer (${how})`)))
await call(); const once = asked
await call(); out.push(there(), asked === once, log.length)  // it failed again: not asked at each call
bad = false
const now = Date.now; Date.now = () => now() + 61000
await call(); out.push(there(), log.length); const done = asked
Date.now = () => now() + 200000
await call(); out.push(asked === done)
console.log(JSON.stringify(out))"""
        for how in ("ETIMEDOUT", "128"):
            with self.subTest(how=how):
                for h in ("reference-transaction", "pre-push"):
                    (self.root / ".git" / "hooks" / h).unlink(missing_ok=True)
                done = subprocess.run([guard_run.NODE, "--input-type=module", "-e", run, (guard_run.GUARD / "git-guard.js").as_uri(), str(self.root),
                                       str(guard_run.TABLE), how], check=True, capture_output=True, text=True, encoding="utf-8", cwd=self.root, timeout=60)
                self.assertEqual(json.loads(done.stdout.splitlines()[-1]), [False, True, False, True, 1, True, 2, True])

    def test_the_guards_ask_git_beside_the_thread_and_afresh_at_each_call(self):  # all chats of OpenCode are on one thread
        run = """import cp from "node:child_process"
import { syncBuiltinESMExports } from "node:module"
const [guard, root, lane, roles] = process.argv.slice(1), real = cp.execFileSync, beside = cp.execFile, out = {}
let held = [], asked = [], open = [], twice = []
cp.execFileSync = (f, a, o) => { held.push(a.join(" ")); return real(f, a, o) }
cp.execFile = (f, a, o, done) => {
  const what = a.join(" ")
  if (open.some((x) => x.what === what)) twice.push(what)
  asked.push(a.slice(2).join(" ")); open.push(Object.assign(() => beside(f, a, o, done), { what }))
}  // git says nothing until it is let
syncBuiltinESMExports()
const { sessionIds } = await import(guard + "/lane.mjs"), sessionID = sessionIds(root, "builder", "b1")[0], hooks = {}
for (const name of ["outside", "git-guard"]) await (await import(`${guard}/${name}.js`)).plugin({ root, roles, kit: root + "/.kit/kit.json" }).setup({ location: { directory: root },
  session: { get: async () => ({ id: sessionID, directory: root }) }, tool: { hook: async (kind, f) => { if (kind === "execute.before") hooks[name] = f } } })
const turn = () => new Promise((r) => setTimeout(r, 5))
const call = async (name, agent, tool, ...inputs) => {
  held = []; asked = []
  let left = inputs.length, turns = 0
  const all = Promise.all(inputs.map((input) => hooks[name]({ tool, sessionID, agent, callID: "c", input }).then(() => "open", () => "refused").finally(() => left--)))
  for (; left; turns++, open.splice(0).forEach((go) => go())) await turn()
  return [[...new Set(await all)].join(), held.length, turns > 1, asked]
}
const edit = (path) => ({ path, oldString: "a", newString: "b" }), mine = Array.from({ length: 6 }, (_, i) => edit(`${lane}/src/a${i}.js`))
out.six = await call("outside", "builder", "edit", ...mine)
out.other = await call("outside", "builder", "edit", edit(root + "/src/a.js"))
real("git", ["-C", root, "worktree", "remove", "--force", lane])
out.gone = await call("outside", "builder", "edit", mine[0])
real("git", ["-C", root, "worktree", "add", "-q", lane, "b1"])
out.back = await call("outside", "builder", "edit", mine[0])
out.commit = await call("git-guard", "builder", "shell", { command: "git commit -m x -- src/a.js", workdir: root })
out.twice = twice
out.own = await call("git-guard", "builder", "shell", { command: "git commit -m x -- src/a.js", workdir: lane })
console.log(JSON.stringify(out))
process.exit(0)"""
        away, root = self.tmp / "away", self.tmp / "project" / ".vibecode"  # in the temp folder of the guard all is open
        lane = root / "jobs" / "b1"
        away.mkdir()
        for at in (root.parent, root):
            (at / "src").mkdir(parents=True)
            (at / "src" / "a.js").write_text("a\n", encoding="utf-8")
            for args in (("init", "-q", "-b", "main"), ("add", "src"), ("-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "a")):
                subprocess.run(["git", "-C", str(at), *args], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(root), "worktree", "add", "-q", "-b", "b1", str(lane)], check=True, capture_output=True)
        done = subprocess.run([guard_run.NODE, "--input-type=module", "-e", run, guard_run.GUARD.as_uri(), root.resolve().as_posix(), lane.resolve().as_posix(), str(guard_run.TABLE)],
                              capture_output=True, text=True, encoding="utf-8", cwd=root, timeout=120, env={**os.environ, **dict.fromkeys(("TEMP", "TMP", "TMPDIR"), str(away))})
        self.assertEqual(done.returncode, 0, done.stderr)
        out = json.loads(done.stdout.splitlines()[-1])
        for name, want in (("six", "open"), ("other", "refused"), ("gone", "refused"), ("back", "open"), ("commit", "refused"), ("own", "open")):
            with self.subTest(name):
                said, held, waited, asked = out[name]
                self.assertEqual((said, held, waited), (want, 0, True), asked)
        self.assertEqual(out["twice"], [])  # what is asked again waits for the first answer: one failure of git is not two
        self.assertEqual(out["six"][3], out["back"][3])  # six edits at once ask what one asks


if __name__ == "__main__":
    unittest.main()
