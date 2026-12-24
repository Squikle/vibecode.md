"""The ways to run a program: one table, and both guards run against it. Where `git_guard.mjs` refuses a `git push`, `outside.mjs`
refuses a write on GitHub, a login shown, a send, a publish, a ban's command and another role's `kit` command in the same place.
They find the program each by a way of its own (`git_argv.mjs`, `calls.mjs`), so a new way is a new row here. Text only: none is run."""
import subprocess
import tempfile
import unittest
from pathlib import Path

import guard_run
import test_outside

CALLS = {"gh pr merge 3": "writes on GitHub", "gh auth token": "shows a login", "curl -X POST https://a.com": "not to this machine", "npm publish": "publishes",
         "npm ci": "rule 7", "kit drop x": "is the coordinator's"}
WAYS = [
    "{}", "cd x; {}", "true && {}", "false || {}", "echo y | {}", "$x = $({})", "echo \"$({})\"", "if ($ok) { {} }", "for i in 1 2; do {}; done", "& { {} }", "time {}",
    "npx {}", "if {}; then echo a; fi", "until {}; do sleep 1; done", "while {}; do sleep 1; done", "while ! {}; do sleep 1; done", "! {}", "if ! {}; then echo a; fi",
    "if true; then echo a; elif {}; then echo b; fi", "return {}", "function f { return {} }", "f() { {}; }; f", "f() { {}; }", "function f { {} }; f", "rtk {}", "rtk proxy {}",
    "rtk err {}", "rtk test {}", "rtk summary {}", "rtk -v {}", "rtk --ultra-compact {}", "rtk proxy --x {}", "cd x && rtk {}", "rtk bash -c '{}'", "rtk proxy bash -c '{}'",
    "rtk.exe {}", "C:\\x\\rtk.exe {}", "time rtk {}", "$x = rtk {}", "@'\n{}\n'@ | ssh box 'bash -s'", "@'\n{}\n'@ | ssh box 'tr -d \"\\r\" | bash -s'",
    "@'\n{}\n'@ | ssh -o BatchMode=yes box bash", "@'\n{}\n'@ | ssh box bash -s -- a", "'{}' | iex", "'{}' | Invoke-Expression", "echo '{}' | bash", "echo {} | bash",
    "echo \"{}\" | sh", "printf '%s' '{}' | bash -s", "'{}' | bash -", "'{}' | tr -d x | bash", "'{}' | pwsh -Command -", "'{}' | pwsh -NoProfile -", "'{}' | cmd",
    "'{}' | wsl bash", "'{}' | ssh box 'cat | sh'", "'{}' | ssh box", "bash <<'E'\n{}\nE", "bash -s <<'E'\n{}\nE", "$s = '{}'; $s | bash",
    "$s = @'\n{}\n'@; $s | ssh box 'bash -s'", "$s = @'\n{}\n'@\n$s | ssh box bash", "$s = '{}'; iex $s", "$s='{}'; ssh box $s", "$s='{}'; bash -c $s", "$s='{}'; $s | iex",
    "$s = '{}'; & ([scriptblock]::Create($s))", "& ([scriptblock]::Create('{}'))", "Invoke-Command -ScriptBlock { {} }", "Invoke-Command { {} }", "icm { {} }",
    "Start-Job { {} }", "Start-Job -ScriptBlock { {} }", "Start-ThreadJob { {} }", "Measure-Command { {} }", "1..3 | % { {} }", "1..3 | ForEach-Object { {} }",
    "1..3 | ForEach-Object -Parallel { {} }", "gci | ? { {} }", "foreach ($i in 1..3) { {} }", "try { {} } catch { }", "try { a } finally { {} }", "switch ($x) { a { {} } }",
    "do { {} } while ($x)", "do { {} } until ($x)", "while ($true) { {} }", "if ($x) { a } else { {} }", "if ($x) { a } elseif ($y) { {} }", "if (-not ({})) { a }",
    "if (({}) -eq 1) { a }", "({})", "({}).Count", "@({})", "[void]({})", "[void]$({})", "$null = {}", "$x = {}", "$x={}", "$x += {}", "[string]$x = {}", "[string]$x={}",
    "[string[]]$x = {}", "$h.y = {}", "$h['y'] = {}", "$h[0] = {}", "$a, $b = {}", "$a,$b = {}", "$env:X = {}", "$script:x = {}", "${x} = {}", "$x = @({})", "$x ??= {}",
    "$x = if ($y) { {} }", "$x = & {}", "$x = try { {} } catch { }", "return ({})", "return $({})", "exit $({})", "throw $({})", "exit {}", "throw {}", "param($a) {}", "X=1 {}",
    "X=$({})", "X=\"$({})\"", "export X=$({})", "local x=$({})", "[ -n \"$({})\" ] && echo a", "[[ $({}) == a ]]", "test -n \"$({})\"", "( {} )", "({}) | cat", "{ {}; }",
    "{ {}; } 2>&1", "{} | cat", "{} 2>&1 | tail -3", "{} && echo a", "{} || true", "{} &", "a & {}", "a\n{}", "a \\\n && {}", "# x\n{}", "set -e; {}", "> x {}",
    "2>/dev/null {}", "env {}", "env -i {}", "env A=b {}", "env -u X {}", "sudo {}", "sudo -u me {}", "doas {}", "nohup {}", "timeout 5 {}", "timeout -s KILL 5 {}", "nice {}",
    "nice -n 5 {}", "ionice -c 3 {}", "stdbuf -oL {}", "setsid {}", "exec {}", "command {}", "builtin {}", "call {}", "start {}", "start /b {}", "start \"\" {}", "xargs {}",
    "xargs -n1 {}", "parallel {} ::: 1", "watch {}", "watch -n 5 {}", "find . -exec {} ;", "find . -exec {} \\;", "docker exec x {}", "docker run --rm a {}", "podman run a {}",
    "kubectl exec x -- {}", "wsl {}", "wsl -e {}", "wsl -- {}", "wsl -d Ubuntu {}", "winpty {}", "caffeinate -i {}", "uv run {}", "uvx {}", "poetry run {}", "pipenv run {}",
    "npm exec -- {}", "npm exec {}", "npx -- {}", "npx --no {}", "npx --no-install {}", "pnpm exec {}", "yarn exec {}", "bun x {}", "chronic {}", "unbuffer {}", "strace {}",
    "corepack {}", "dotenv {}", "dotenv -- {}", "cross-env A=b {}", "npx cross-env A=b {}", "concurrently '{}'", "npx concurrently '{}'", "nodemon --exec '{}'",
    "hyperfine '{}'", "entr {}", "ls | entr {}", "time -p {}", "\\time {}", "/usr/bin/time {}", "/usr/bin/env {}", "/usr/bin/sudo {}", "gtimeout 5 {}", "ssh box {}",
    "ssh box '{}'", "ssh box \"{}\"", "ssh -o BatchMode=yes box '{}'", "ssh box 'cd x && {}'", "ssh box \"bash -lc '{}'\"", "ssh box \"cd x; if {}; then a; fi\"",
    "tailscale ssh box {}", "bash -c '{}'", "bash -lc '{}'", "bash -lc \"{}\"", "bash -c {}", "bash -o pipefail -c '{}'", "bash --norc -c '{}'", "/bin/bash -c '{}'",
    "C:\\x\\bash.exe -c '{}'", "& 'C:\\Program Files\\Git\\bin\\bash.exe' -c '{}'", "& \"C:\\Program Files\\Git\\bin\\bash.exe\" -lc '{}'", "sh -c '{}'", "zsh -c '{}'",
    "zsh -ic '{}'", "dash -c '{}'", "ksh -c '{}'", "fish -c '{}'", "busybox sh -c '{}'", "env bash -c '{}'", "timeout 5 bash -c '{}'", "sudo bash -c '{}'", "nohup bash -c '{}'",
    "if bash -c '{}'; then a; fi", "! bash -c '{}'", "xargs -I% sh -c '{}'", "find . -exec sh -c '{}' ;", "watch '{}'", "docker exec x sh -c '{}'", "pwsh -NoProfile -c \"{}\"",
    "pwsh -Command '{}'", "pwsh -Command { {} }", "pwsh -NoProfile -Command {}", "pwsh {}", "pwsh -c \"& { {} }\"", "powershell -Command {}", "powershell '{}'", "cmd /c {}",
    "cmd /c \"{}\"", "cmd.exe /c \"{}\"", "cmd /s /c \"{}\"", "cmd /k {}", "cmd /c \"cd x && {}\"", "cmd /d /c {}", "cmd /c call {}", "cmd /c start {}",
    "cmd /c \"for %i in (1 2) do {}\"", "cmd /c \"if exist a {}\"", "cmd /c \"if not exist a {}\"", "iex '{}'", "iex \"{}\"", "Invoke-Expression -Command '{}'", "eval '{}'",
    "eval {}", "eval \"$({})\"", "Start-Process pwsh -ArgumentList '-c {}'", "Start-Process cmd -ArgumentList '/c {}'", "$c = '{}'; iex $c", "c='{}'; bash -c \"$c\"",
    "c='{}'; $c", "c='{}'; eval $c", "c='{}'; eval \"$c\"", "case x in a) {};; esac", "case x in\n a) {} ;;\nesac", "case x in\n a)\n  {} ;;\nesac",
    "select x in a; do {}; done", "for ((i=0;i<3;i++)); do {}; done", "while read x; do {}; done < a", "ls | while read x; do {}; done", "until false; do {}; done",
    "if [ 1 = 1 ]; then {}; else {}; fi", "if [ 1 = 1 ]; then echo a; else {}; fi", "if [[ a ]]; then\n  {}\nfi", "coproc {}", "trap '{}' EXIT", "`{}`", "tmux new -d '{}'",
    "tmux send-keys '{}' Enter", "screen -dmS a bash -c '{}'", "script -c '{}'", "script -qc '{}' /dev/null", "su me -c '{}'", "su -c '{}'", "runuser -u me -- {}",
    "su - me -c '{}'", "retry {}", "op run -- {}", "mise exec -- {}", "direnv exec . {}", "flock a {}", "flock a -c '{}'", "arch -x86_64 {}", "pushd x; {}; popd",
    "(cd x && {})", "(cd x; {})", "cd x &&\n{}", "a;{}", "a&&{}", "a||{}", "a|{}", "a&{}", "if(1){{}}", "&{{}}", "${function:x} = { {} }", "$f = { {} }; & $f",
    "$f = { {} }; $f.Invoke()", "{ {} }.Invoke()", "& { param($x) {} }", ". { {} }", "$x = { {} }", "Register-ObjectEvent $x y -Action { {} }", "$j = Start-Job { {} }",
    "gci | % { if ($_) { {} } }", "gci | % -Process { {} }", "gci | ForEach-Object -Begin { {} }", "$r = & { {} }", "$r = (({}))", "\"$({})\"", "\"a $({}) b\"",
    "Write-Host \"$({})\"", "Write-Host ({})", "Write-Output $({})", "echo $({})", "@{ a = {} }", "@{ a = ({}) }", "@{ a = $({}) }", "[pscustomobject]@{ a = ({}) }",
    "[int]({})", "[int]$({})", "{} --x", "sleep 1 && {} ", "sleep 5; {}", "Start-Sleep 5; {}", "wait; {}", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; {}",
    "$ErrorActionPreference='Stop'; {}", "$env:X='1'; {}", "assert {}", "not {}", "-not {}", "-not ({})", "$ok -and ({})", "$ok -and $({})", "$x ? ({}) : 1", "$x ? $({}) : 1",
    "if ($x -and ({})) { a }", "while ({}) { a }", "until ({}) { a }", "for ($i=0; $i -lt 3; $i++) { {} }", "switch ({}) { a { b } }", "foreach ($x in {}) { a }",
    "foreach ($x in ({})) { a }", "foreach ($x in $({})) { a }", "for x in $({}); do a; done", "Out-Null -InputObject ({})", "{} > a.txt", "{} >> a.txt 2>&1", "({}) > a",
    "Tee-Object -InputObject ({})", "gh pr view 3 && {}", "git status; {}", "npm run x && {}", "make x; {}", "trap { {} }", "%COMSPEC% /c {}", "$SHELL -c '{}'",
    "\"$SHELL\" -c '{}'", "& $env:COMSPEC /c '{}'", "$b='bash'; & $b -c '{}'", "$b = 'C:\\Program Files\\Git\\bin\\bash.exe'; & $b -c '{}'",
    "$bash = 'C:\\x\\bash.exe'; '{}' | & $bash", "'{}' | & 'C:\\x y\\bash.exe' -s", "$bash = Get-Command bash; & $bash -c '{}'", "& $bash -c '{}'", "& $bash -lc \"{}\"",
    "env -i {}", "sudo -u me {}", "$h = @{ a = 1 }; $h.y = {}", "[void]({})", "$null = {}", "if (-not $x) { {} } else { a }", "sudo -E env A=b nice -n 5 {}",
    "ssh -o A=b -p 22 box \"cd x && {}\"", "'a', '{}' | bash",
    # behind a here-string glued to its `=`, with a quote mark in its text
    "$t=@'\nit's a note\n'@; Set-Content .work/a.md $t; {}", "$t=@'\nit's a note\n'@\n{}", "$t=@\"\nit's a \"note\"\n\"@; {}", "$s=@'\necho \"it's\"\n{}\n'@; iex $s", "f 'a',@'\nit's\n'@; {}",
    # a script changed on its way to the shell, so that nobody can read it
    "$s = @'\necho \"it's\"\n{}\n'@; ssh box $s.Replace(\"`r\",'')", "$s=@'\necho \"it's\"\n{}\n'@; ssh -o A=b box $s.Replace(\"`r\",\"\")", "$s = @'\n{}\n'@; ($s -replace \"`r\",'') | ssh box 'bash -s'",
    "$s = @'\n{}\n'@; $s = $s.Replace(\"`r\",''); ssh box $s", "$s = @'\n{}\n'@.Replace(\"`r\",''); ssh box $s", "$s = \"a; {}\"; $s.Trim() | bash", "foreach ($c in 'a b', '{}') { iex $c }", "'{}' | % { iex $_ }",
    "@('{}') | % { bash -c $_ }",
    # a heredoc to a shell that is not the first word of its call
    "ssh box bash <<'E'\n{}\nE", "ssh box 'bash -s' <<'E'\n{}\nE", "ssh box <<'E'\n{}\nE", "sudo bash <<'E'\n{}\nE", "docker exec -i x bash <<'E'\n{}\nE", "wsl bash <<'E'\n{}\nE", "wsl <<'E'\n{}\nE",
    "cat <<'E' | bash\n{}\nE", "cat <<'E' | ssh box 'bash -s'\n{}\nE", "cat <<'E' | tr -d x | sh\n{}\nE", "cat > .work/a <<'E' && {}\na\nE", "bash <<< '{}'", "bash <<<\"{}\"", "diff <({}) <(ls)", "mapfile -t a < <({})",
    "while read x; do echo a; done < <({})", "cat < <({})",
    # bash's quote inside single quotes
    "git commit -m 'it'\\''s'; {}", "echo 'don'\\''t' && {}",
]
# refused by `git_guard.mjs`, as it takes the word `git` for a call wherever it stands; `outside.mjs` lets these pass, and the README says so
KNOWN = [
    "yarn {}", "ltrace {}", "gdb --args {}", "echo `{}`", "x=`{}`", "screen -dm {}", "trap {} EXIT", "python -c \"import os; os.system('{}')\"",
    "node -e \"require('child_process').execSync('{}')\"", "'{}' | Set-Content x.sh; bash x.sh", "echo '{}' > x.sh; bash x.sh", "'{}' > a.ps1; ./a.ps1", "@'\n{}\n'@ | Set-Content a.ps1; ./a.ps1",
]
# the same words where they run nothing. `git_guard.mjs` refuses some of these: a push is rarer than a word about it is cheap to rewrite
QUIET = ["echo '{}'", "rg '{}' src", "git commit -m '{}'", "$s = '{}'", "$s = @'\n{}\n'@", "cat > .work/a.md <<'E'\n{}\nE", "'{}' | Set-Content .work/a.md", "echo '{}' | tee .work/a", "'{}' | ssh box 'cat > x.sh'",
         "'{}' | node a.mjs", "'{}' | python -", "Write-Host '{}'", "# {}\nls", "ls # {}", "rtk rg '{}'", "timeout 5 rg '{}' src", "ssh box \"rg '{}' src\"", "bash -c \"echo '{}'\"", "if (rg '{}') { a }",
         "$s = '{}'; echo $s", "$s = '{}'; $s | Set-Content .work/a", "docker build -t x . # {}", "xargs rg '{}'"]

# a text that the program only keeps or looks for: both guards let it pass, whatever it says
SAID = ["git commit -m \"{}\"", "git commit -m '{}'", "git commit -q -m \"Say why {} is refused; it was not run.\"", "git commit -m \"a: {}, b\" -m \"{}\"", "git commit -am \"{}\"", "git commit --message=\"{}\"", "git commit --message \"no {}\"",
        "git add a; git commit -m \"No {} here\"; git log -1", "git add a && git commit -m \"a\n\n{}\"", "git -C . commit -m \"{}\"", "git commit -m @'\nWhy {} went\n'@", "git commit --message=\"No {}\"", "git commit -m\"No {}\"", "git tag -a v1 -m \"No {}\"",
        "git log --grep \"{}\"", "git log --grep=\"No {}\"", "git log -S \"{}\"", "git log -G\"a {}\" -- src", "git grep -n \"{}\"", "git grep -e \"No {}\" -- docs", "rg \"{}\" docs", "echo \"{}\"", "Write-Output '{}'",
        "bash -c 'git commit -m \"{}\"'", "rtk git commit -m \"{}\"", "git commit -F - <<'E'\nNo\n{}\nE",
        # a document or another language: nothing in the call could run it as a command
        "cat > .work/a.md <<'E'\n{}\nE", "cat <<'E' > .work/a.md\nNo\n{}\nE", "ssh box 'cat > a.md' <<'E'\n{}\nE", "$s = @'\nNo\n{}\n'@; Set-Content .work/a.md $s", "$s=@'\nit's\n{}\n'@; $s | Set-Content .work/a.md", "@'\n{}\n'@ | Set-Content .work/a.py; & $py -X utf8 .work/a.py",
        "$t = @'\n{}\n'@\n[IO.File]::WriteAllText(\"$PWD/.work/a.md\", $t)"]
# beside such a text git runs these, and the shell runs what stands behind it
RUNS = ["git commit --message=@\"\n$({})\n\"@", "git commit -m \"a\"; {}", "git commit -m \"a\" && {}", "git commit -m \"$({})\"", "git log --grep \"a\" | xargs {}", "git rebase -x \"{}\" main", "git rebase --exec=\"make; {}\" main", "git rebase -x\"make; {}\" main", "git submodule foreach \"{}\"",
        "git rebase --exec=\"{}\" main", "git rebase --exec='{}' main", "git rebase -x\"{}\" main", "git difftool --extcmd=\"{}\"", "git difftool -x \"{}\"", "git grep -O\"{}\" a", "git bisect run {}", "sudo -u git -S \"{}\"",
        "git commit -m \"a `{}` b\"", "git commit --message=\"a `{}` b\"", "git commit -m\"a `{}`\"", "git log --grep \"`{}`\"", "git notes add -m \"a `{}` b\"", "git commit -F - <<E\na `{}` b\nE", "echo \"a `{}` b\"", "bash -c 'git commit -m \"a `{}` b\"'",
        "git commit -m a -m \"b\"\n{}", "bash -c 'git commit -m \"a\"; {}'"]
WORDS = ["npx a", "npx --yes vite build", "git push", "git push origin main", "git push --force origin main", "git reset --hard", "rm -rf src", "Remove-Item -Recurse src", *CALLS]


class Ways(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        test_outside.Outside.setUpClass.__func__(cls)

    fill, judge = test_outside.Outside.fill, test_outside.Outside.judge

    def push(self, forms):
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(["git", "init", "-q", "-b", "work", tmp], check=True, capture_output=True)
            roles = guard_run.table(tmp, {"builder": guard_run.ROLES["builder"]})
            return guard_run.judge(Path(tmp).as_posix(), roles, [{"agent": "builder", "command": f.replace("{}", "git push origin main")} for f in forms])

    def test_both_guards_know_the_same_ways(self):
        self.assertEqual([f for f, said in zip(WAYS + KNOWN, self.push(WAYS + KNOWN), strict=True) if not said], [], "git_guard.mjs")
        rows = [(want, f.replace("{}", call)) for f in WAYS for call, want in CALLS.items()]
        said = self.judge([{"command": c} for _, c in rows])
        wrong = [f"{c!r} wanted {want!r}, said {got!r}" for (want, c), got in zip(rows, said, strict=True) if want not in got]
        self.assertEqual(wrong, [], "outside.mjs\n" + "\n".join(wrong))
        still = [f for f, got in zip(KNOWN, self.judge([{"command": f.replace("{}", "gh pr merge 3")} for f in KNOWN]), strict=True) if got]
        self.assertEqual(still, [], "refused now: a row of WAYS")

    def test_a_message_is_no_command(self):
        rows = [f.replace("{}", words) for f in SAID for words in WORDS]
        wrong = [f"{c!r}: {x[:70]}" for c, x in zip(rows, self.push(rows), strict=True) if x]
        self.assertEqual(wrong, [], "git_guard.mjs\n" + "\n".join(wrong))
        said = self.judge([{"kit": "<tmp>/list.json", "command": c} for c in rows])
        self.assertEqual([(c, x) for c, x in zip(rows, said, strict=True) if x], [], "outside.mjs")
        rows = [f.replace("{}", words) for f in RUNS for words in ("git push origin main", "rm -rf src")]
        self.assertEqual([c for c, x in zip(rows, self.push(rows), strict=True) if not x], [], "git_guard.mjs")

    def test_a_text_that_nobody_runs_passes(self):
        rows = [f.replace("{}", call) for f in QUIET for call in CALLS]
        self.assertEqual([(c, x) for c, x in zip(rows, self.judge([{"command": c} for c in rows]), strict=True) if x], [], "outside.mjs")


if __name__ == "__main__":
    unittest.main()
