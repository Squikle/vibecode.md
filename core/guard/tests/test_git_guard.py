"""`git_guard.mjs` beside its moved suite: calls it once refused for no reason pass, a delete inside a block is read, a
role table that cannot be read closes everything, a project adds rules and takes none out, and only the checkout on
`main` installs main's own hooks."""
import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import guard_run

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
      "Get-Content .git\\hooks\\pre-push -TotalCount 9", "Test-Path .git/hooks/pre-push 2>&1", "python x.py; ls .git/hooks")],
    *[(c, OFF) for c in ("git config core.hooksPath x", "git config --unset core.hooksPath", "git config --global core.hooksPath ''",
      "git config 'core.hooksPath' x", "git config core.hooksPath 2>$null x", "echo x | xargs git config core.hooksPath",
      "Start-Process git -ArgumentList 'config core.hooksPath','x'", "git -c core.hooksPath=x log")],
    *[(c, (OFF, "delete-guard: ")) for c in ("rm .git/hooks/pre-push", "'' > .git/hooks/pre-push", "cd .git/hooks; ri pre-push",
      "Set-Content .git\\hooks\\pre-push ''", "Copy-Item a .git/hooks/pre-push", "sed -i s/a/b/ .git/hooks/pre-push",
      "python -c \"open('.git/hooks/pre-push','w')\"", "python fix.py .git/hooks/pre-push", "/usr/bin/mv .git/hooks x",
      "[IO.File]::WriteAllText('.git/hooks/pre-push', '')", "ls .git/hooks | % { $_.Delete() }", "& $c .git/hooks/pre-push",
      "r''m .git/hooks/pre-push", "echo '.git/hooks/pre-push' | % { Set-Content $_ '' }")],
]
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

    def test_quoted_words_pass_when_they_only_show(self):
        agents = ("builder", "reviewer", "coordinator")
        said = guard_run.judge(self.root, guard_run.table(self.tmp), [{"agent": a, "command": c} for c, _ in SHOWN for a in agents])
        for ((command, want), agent), got in zip([(c, a) for c in SHOWN for a in agents], said, strict=True):
            with self.subTest(agent=agent, command=command):
                self.assertTrue(got.startswith(want) if want else got == "", got)

    def test_a_role_the_table_does_not_name_gets_every_rule(self):
        roles = guard_run.table(self.tmp, {**guard_run.ROLES, "open": {}})
        calls = [("rm -rf src", "delete-guard: "), ("git reset --hard", "git-guard: "), ("git clean -fdx", "git-guard: "),
                 ("git push origin HEAD:main", "main-guard: "), ("git commit -m x -- a.js", "main-guard: ")]
        agents = ("general", "build", "helper", "explore", "")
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
