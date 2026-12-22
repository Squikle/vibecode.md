"""`git_guard.mjs` beside its moved suite: calls it once refused for no reason pass, a delete inside a block is read, a
role table that cannot be read closes everything, a project adds rules and takes none out, and only the checkout on
`main` installs main's own hooks."""
import json
import os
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
    ("$x = 1; $x $y", PASS), ("git worktree add ../w $b", PASS), ("git worktree list $x", PASS),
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
      "$d = git rev-parse --git-common-dir; gzip $d/hooks/pre-push", "$d = git rev-parse --absolute-git-dir; mv $d/hooks x", "$p = '.git/hooks/pre-push'; gzip $p", "ls .git/hooks | xargs gzip",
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
      "git branch -D x", "git apply -R x.patch", "git update-ref -d refs/heads/x",
      "git push --no-verify", "git commit --no-verify -m x", "git config core.hooksPath x", "git config alias.p 'push -f'",
      "git config --global core.pager x", "git config --edit", "git config remote.o.push +main")],
    *[(c, GONE) for c in ("rm -rf src", "rm -f src/a.js", "rm -r src", "Remove-Item -Recurse src", "Remove-Item src/a.js -Force",
      "rd /s /q src", "del /f src/a.js", "find src -delete", "shred src/a.js", "git rm -f src/a.js", "ls src | rm", "rm $x",
      "alias z='rm -rf'; z src", "cd $y; rm src/a.js", "timeout 5 rm -rf src", "timeout -s KILL 5 rm -rf src", "timeout --signal=KILL 5 rm -rf src", "nice --adjustment=5 rm -rf src", "nice -n 10 rm -rf src", "echo src | parallel rm -rf", "rm {lane}/a.js", "rm nested/src/a.js", "rm olink/src/a.js", "git worktree remove {lane}", "git worktree remove --force x", "rm .", "rm *",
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
        subprocess.run(["git", "-C", str(at or self.root), "-c", "user.name=t", "-c", "user.email=t@t", *a], check=True,
                       capture_output=True)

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

    def test_a_role_the_table_does_not_name_gets_every_rule(self):
        roles = guard_run.table(self.tmp, {**guard_run.ROLES, "open": {}})
        calls = [("rm -rf src", "delete-guard: "), ("git reset --hard", "git-guard: "), ("git clean -fdx", "git-guard: "),
                 ("git push origin HEAD:main", "main-guard: "), ("git commit -m x -- a.js", "main-guard: ")]
        agents = ("general", "plan", "helper", "explore", "")
        said = guard_run.judge(self.root, roles, [{"agent": a, "command": c} for a in agents for c, _ in calls])
        for (agent, (command, want)), got in zip([(a, c) for a in agents for c in calls], said, strict=True):
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(want), got)
        self.assertEqual(guard_run.judge(self.root, roles, [{"agent": "open", "command": "git reset --hard"}]), [""],
                         "a role the table names with no rule stays open")

    def test_a_refusal_names_the_file_its_reader_may_edit(self):
        kit, own, bad = self.tmp / "kit.json", self.tmp / "core" / "roles", self.tmp / "bad"
        own.mkdir(parents=True), bad.mkdir()
        (bad / "roles.json").write_text("{", encoding="utf-8")
        push, new = {"agent": "builder", "command": "git push"}, {"agent": "new", "command": "git reset --hard"}
        table, kits = guard_run.table(self.tmp), guard_run.table(own)
        for roles, call, want in ((table, new, "names it under `roles` in `.kit/kit.json`"), (table, push, "in `.kit/kit.json`"),
                                  (kits, new, "names it under `roles` in `core/roles/roles.json`"), (kits, push, "in `core/roles/roles.json`"),
                                  (bad / "roles.json", new, "the owner puts roles.json right")):
            with self.subTest(roles=roles.parent.name, agent=call["agent"]):
                self.assertIn(want, guard_run.judge(self.root, roles, [call])[0])
        kit.write_text("{", encoding="utf-8")
        self.assertIn("the owner puts .kit/kit.json right", guard_run.judge(self.root, table, [new], kit)[0])
        kit.write_text('{"roles": {"new": {}}}', encoding="utf-8")
        self.assertEqual(guard_run.judge(self.root, table, [new], kit), [""], "the way past works")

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

    def test_a_project_adds_roles_and_rules_and_takes_none_out(self):
        roles, kit = guard_run.table(self.tmp), self.tmp / "kit.json"
        calls = [{"agent": a, "command": c} for a, c in (
            ("coordinator", "git commit -m x -- list.json"), ("coordinator", "git commit -m x -- src/a.js"),
            ("builder", "git push"), ("builder", "rm src/a.js"), ("builder", "git rebase x"), ("expert", "git push"))]
        kit.write_text(json.dumps({"roles": {
            "coordinator": {"agent": {"main_commit": ["list.json"]}},
            "builder": {"agent": {"git_argv": ["history"], "delete_guard": False, "main_commit": ["src/"]}},
            "expert": {"agent": {"git_argv": ["push"]}}}}), encoding="utf-8")
        self.git("switch", "-q", "main")
        said = guard_run.judge(self.root, roles, calls, kit)
        self.assertEqual([bool(s) for s in said], [False, True, True, True, True, True], said)
        kit.write_text("{", encoding="utf-8")
        self.assertIn("could not be read", guard_run.judge(self.root, roles, calls[:1], kit)[0])

    def test_a_checkout_that_calls_its_branch_Main_is_on_main(self):
        self.git("symbolic-ref", "HEAD", "refs/heads/Main")
        said = guard_run.judge(self.root, guard_run.table(self.tmp), [{"agent": "coordinator", "command": c} for c in (
            "git commit -m x -- src/a.js", "git merge lane")])
        self.assertEqual([s[:12] for s in said], ["main-guard: "] * 2, said)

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


if __name__ == "__main__":
    unittest.main()
