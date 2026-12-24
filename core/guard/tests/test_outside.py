"""`outside.mjs`: one table of tool calls, refused and passing. Every command is only text here: none is run."""
import ast
import json
import os
import re
import subprocess
import tempfile
import unittest
from pathlib import Path

from guard_run import GUARD, NODE

RUN = """import { readFileSync } from "node:fs"
const [rules, table, plugin] = await Promise.all(["outside.mjs", "git_guard.mjs", "outside.js"].map((f) => import(process.argv[2] + "/" + f)))
const { root, roles, kit, calls } = JSON.parse(readFileSync(0, "utf8")), said = []
for (const c of calls) said.push(await rules.judge(table.guarded(c.roles ?? roles, kit), { root, kit }, { agent: "builder", tool: "shell",
  input: { command: c.command, workdir: c.workdir }, ...c, dir: async () => c.dir ?? root, chat: async () => !!c.chat }))
let hook
await plugin.plugin({ root, roles, kit }).setup({ session: { get: async () => ({ parentID: "p", location: { directory: root } }) },
  tool: { hook: async (_, f) => { hook = f } } })
for (const command of ["npm publish", "git status"])
  said.push(await hook({ tool: "shell", agent: { id: "builder" }, sessionID: "ses_x", input: { command } }).then(() => "", (x) => x.message))
console.log(JSON.stringify(said))"""

ROLES = {"coordinator": {"agent": {"main_merge_ff_only": True}}, "builder": {"agent": {}, "deny": [{"shell": "npm ci", "why": "rule 7: use `kit deps`"}]},
         "reviewer": {"agent": {}, "reviews": True}, "build": {"agent": {"owner_chat": True}}}
KIT = {"links": ["node_modules"], "roles": {"builder": {"deny": [{"shell": "python tools/up.py --all", "why": "rule 8"},
                                                                 {"shell": "tools/slow.py", "why": "rule 9"}]}}}
PASS = ""
# what the refusal says -> the calls
SHELL = {
    "publishes": ["npm publish", "npm publish --tag x", "cd web; npm publish", "npx hf upload a b", "hf upload me/model .", "uv publish",
                  "bash -c 'npm publish'", "if ($ok) { npm publish }", "twine upload dist/*", "$x = $(npm publish)",
                  # behind an option's value, or a program that runs it
                  "npm --prefix web publish", "npm -w web publish", "npm --access public publish --tag x", "npm --silent publish", "pnpm --filter web publish",
                  "uv --directory api publish", "yarn workspace web publish", "yarn npm publish", "python -m twine upload dist/*", "python -X utf8 -m twine upload dist/*", "python -W ignore -m twine upload dist/*",
                  "python -Xutf8 -m twine upload dist/*", "python -I -X utf8 -W ignore -m twine upload dist/*", "py -I -m twine --verbose upload dist/*",
                  "uv run twine upload dist/*", "uv run --with twine hf upload me/x .", "pnpm dlx hf upload a b", "cmd /c npm publish", "cmd /c npm --prefix web publish",
                  "for d in a b; do npm publish; done"],
    "writes on GitHub": ["gh pr create --fill", "gh pr comment 3 -b hi", "gh api repos/a/b/pulls -f title=x", "gh api -X POST repos/a/b",
                         "gh api repos/a/b --method=PATCH", "gh api x --input f.json", "gh workflow run ci.yml", "gh issue create -t x",
                         "gh release upload v1 a.zip", "gh pr close 3", "gh -R a/b pr create", "git status; gh pr merge 3"],
    "not to this machine": [
        "curl -X POST https://a.com/x", "curl -XPOST a.com", "curl -d a=b https://a.com", "curl --data-raw '{}' https://a.com",
        "curl -sSf -T f.txt https://a.com", "curl -F f=@x https://a.com", "curl --request=PUT a.com", "curl --json '{}' https://a.com",
        "curl -X POST http://localhost.a.com", "curl -X POST http://localhost@a.com/", "curl -d x http://127.0.0.1:1 https://a.com",
        "curl -X DELETE $u", "Invoke-RestMethod -Method Post https://a.com", "irm https://a.com -Body $b", "iwr -Uri https://a.com -Method:PUT",
        "Invoke-WebRequest https://a.com -InFile x", "irm -Me Patch -U https://a.com", "wget --post-data x https://a.com",
        "irm -Method $m https://a.com", "Invoke-RestMethod -Method Post -Uri $uri"],
    "in the owner's name": [
        "opencode run 'fix it'", "opencode run --agent build x", "opencode --auto run --agent=build x", "opencode.exe run x",
        "opencode --prompt x", "opencode -p x C:/p", "opencode mini --prompt=x", "opencode acp",
        "curl -X POST http://localhost:4096/session/ses_1/message -d '{}'", "curl -d x 127.0.0.1:4096/session",
        "irm http://localhost:4096/api/session/ses_1/prompt -Method Post -Body $b", "irm -Method Post 'http://[::1]:4096/tui/submit-prompt'",
        "$u = 'http://localhost:4096/session'; curl -X POST $u", "opencode run --session ses_1 x", "opencode api session.prompt --param id=x -d '{}'",
        "opencode api POST /session/ses_1/message -d '{}'", "opencode api session.create", "opencode api -d '{}' session.update"],
    "holds a login": [
        "Get-Content C:\\Users\\me\\.claude\\.credentials.json", "cat ~/.codex/auth.json", "Copy-Item 'C:/x y/auth.json' b", "type .credentials.json",
        "node a.mjs --file=/x/auth.json", "echo x > auth.json", "$t = (gc \"$HOME/.claude/.credentials.json\" | ConvertFrom-Json).a"],
    "shows the value of": [
        "echo $env:HF_TOKEN", "$env:OPENAI_API_KEY", "Write-Host \"key: $env:TINYFISH_API_KEY\"", "echo \"$HF_TOKEN\"", "echo ${GITHUB_TOKEN}",
        "printenv HF_TOKEN", "gci env:HF_TOKEN", "Get-Content env:MY_SECRET", "[Environment]::GetEnvironmentVariable('HF_TOKEN','User')",
        "$env:HF_TOKEN > x.txt", "\"$env:HF_TOKEN\"", "if ($env:HF_TOKEN) { echo $env:HF_TOKEN }", "bash -c 'echo $HF_TOKEN'",
        "printf '%s' \"$DB_PASSWORD\"", "$env:HF_TOKEN | Set-Content a.txt"],
    "prints the whole environment": [
        "env", "printenv", "gci env:", "Get-ChildItem Env:", "ls env:\\", "export -p", "env | sort", "gci env: | Format-Table",
        "gci env: | ? Name -match TOKEN", "env | grep KEY", "[Environment]::GetEnvironmentVariables()", "cd x; env"],
    "a guard's own file": [
        "Set-Content .kit/kit.json x", "'x' > .kit/kit.json", "echo x >> tools/kit/guard/a.mjs", "rm tools/kit/kit.py", "sed -i s/a/b/ .kit/kit.json",
        "Copy-Item a.js tools/kit/a.js", "cp a b .kit/", "cd tools; echo x > kit/a", "Out-File -FilePath .kit/kit.json", "mv a.js .opencode/plugins/outside.js",
        "$f = '.kit/kit.json'; Set-Content $f x", "New-Item .kit/new.json", "if ($x) { 'a' > .kit/kit.json }", "tee .kit/kit.json"],
    "says what an agent may do": [
        "Set-Content .opencode/agents/coordinator.md x", "'x' > .opencode/agents/builder.md", "echo x >> .opencode/agent/x.md",
        "cd .opencode; echo x > agents/builder.md", "sed -i s/deny/allow/ .opencode/agents/coordinator.md", "Copy-Item a.md .opencode/agents",
        "[IO.File]::WriteAllText('<root>/.opencode/agents/coordinator.md', $t)", "[System.IO.File]::Copy('a.md','<root>/.opencode/agents/b.md',$true)",
        "Set-Content \"$top/.opencode/agents/coordinator.md\" x", "mv .opencode old", "echo '{}' > opencode.json", "Set-Content .opencode/opencode.jsonc x",
        "cp <tmp>/opencode.json .", "mv <tmp>/opencode.json .", "Copy-Item <tmp>/opencode.json -Destination <root>", "ni .opencode/plugins/mine.js", "echo x > .opencode/commands/a.md",
        "Set-Content <lane>/.opencode/agents/builder.md x", "echo x > <lane>/opencode.json", "bash -c 'echo x > .opencode/agents/builder.md'"],
    "is a link": ["git worktree remove <linked>", "git worktree remove --force '<linked>'", "$t = '<linked>'; git worktree remove $t"],
    "cannot be read": ["git worktree remove $t", "git worktree remove nowhere", "foreach ($t in $all) { git worktree remove $t }"],
    "rule 7": ["npm ci", "cd web; npm ci --no-audit", "npm --silent ci", "cmd /c 'npm ci'", "NPM CI"],
    "rule 8": ["python tools/up.py --all", "python -I tools/up.py x --all"],
    "rule 9": ["python tools/slow.py", "python C:/a/tools/slow.py x", "node .\\tools\\slow.py"],
    "is the reviewer's": ["kit review x --verdict ready", "python tools/kit/kit.py review x", "python -I -X utf8 C:/p/tools/kit/kit.py review x"],
    "counts as typed by the owner": ["kit owner set builders 4", "python tools/kit/kit.py owner set ship auto", "kit owner yes x", "kit menu",
                                     "echo 4 | kit owner set builders 4", "python -I C:/p/tools/kit/kit.py menu"],
    "prints the whole environment": ["bash -c env", "bash -c 'env'", "sh -c printenv", "cmd /c set", "ssh machine env", "ssh machine 'env'", "pwsh -NoProfile -Command \"gci env:\""],
    "writes on GitHub": ["cmd /c gh pr create", "cmd /c gh pr create --title 'a b'"], "sends to": ["cmd /c curl -d x https://a.com"],
    "rule 7": ["npm --prefix web ci", "cmd /c npm ci", "npm --prefix web --silent ci", "cmd /c npm --prefix web ci"],
    "is the coordinator's": ["kit gate ship", "kit merge x --unreviewed y", "kit merge x --unrev y", "kit level x --lower quick --why y", "kit drop x",
                             "kit owner yes x --words y", "kit spawn builder b2 --note y", "kit spawn reviewer b1", "kit ask done 3", "kit tick mode merge off", "kit tick resume x", "kit deploy",
                             "python tools/kit/kit.py drop x", "git status; kit drop x"],
    PASS: [
        # quoted text is no command
        "echo 'npm publish'", "git commit -m 'npm publish; gh pr create'", "rg 'gh pr create' docs", "Write-Output \"kit drop x\"", "rg 'HF_TOKEN' src",
        "echo '$env:HF_TOKEN'", "git log --grep 'auth.json broken'", "$s = @'\n npm publish\n'@", "npm view publish", "npm run publish-docs",
        # reading, and this machine
        "gh pr view 3", "gh pr list", "gh api repos/a/b/pulls", "gh run list", "gh workflow list", "gh issue view 1", "hf download a/b", "npm pack", "npm install",
        "curl https://a.com", "curl -s -o out.html -H 'A: b' https://a.com", "curl -G -d q=x https://a.com", "curl -X GET https://a.com",
        "curl -X POST http://localhost:4096/x -d '{}'", "curl -d x 127.0.0.1:80", "curl -d x 'http://[::1]:80/a'", "irm http://localhost:9931/x -Method Post -Body $b",
        "iwr https://a.com -OutFile x", "irm -Uri https://a.com -Method Get", "irm https://a.com -Headers $h", "$u = 'http://localhost:1'; curl -X POST $u",
        "wget -O a https://a.com", "curl -u a:b https://a.com", "curl -fsSL https://a.com/post",
        "opencode api GET /session/ses_1", "curl http://localhost:4096/session", "curl -d x http://localhost:80/a?to=/session",
        "curl -d x localhost:80/api/sessions2", "opencode service status", "opencode serve --help", "opencode export ses_1", "opencode session list", "opencode api session.list", "opencode api session.messages --param id=x", "opencode models", "opencode run --help", "npm publish --help", "opencode --version",
        # a name, a check, a use
        "[bool]$env:HF_TOKEN", "if ($env:HF_TOKEN) { 'set' }", "$env:HF_TOKEN.Length", "$env:HF_TOKEN -ne $null", "echo $env:PATH", "$env:HF_TOKEN = $x", "$env:HF_TOKEN='x'; node a.mjs", "echo \"$env:MAX_OUTPUT_TOKENS\"",
        "curl -H \"Authorization: Bearer $env:HF_TOKEN\" https://a.com", "[ -n \"$HF_TOKEN\" ] && echo set", "$t = $env:HF_TOKEN; hf download x --token $t",
        "gci env: | Select-Object Name", "gci env: | % Name", "env | cut -d= -f1", "gci env: | ? Name -like 'OPENCODE*'", "env X=1 node a.mjs",
        "gci env: | ? Name -match 'CLAUDE|PI' | % { \"$($_.Name)=\" + $(if ($_.Name -match 'KEY|TOKEN') { 'set' } else { $_.Value }) }", "env | grep -c PATH",
        "(gci env:).Name", "foreach ($key in $keys) { echo $key }", "echo $env:KEYBOARD", "set -e; ls", "export A=b", "cat package.json", "cat oauth.json.md",
        # a guard's file: read, copied out, in a lane, in another repository
        "cat .kit/kit.json", "git diff .kit/kit.json", "Copy-Item .kit/kit.json <tmp>/x.json", "echo x > src/a.txt", "echo x > <lane>/.kit/kit.json",
        "cd '<lane>'; echo x > .kit/kit.json", "echo x > <other>/.kit/kit.json", "echo x > core/guard/a.mjs", "ls 2>&1", "ls 2>$null", "rg x .kit > <tmp>/o",
        # no link stands in it
        "git worktree remove <lane>", "git worktree remove <root>/nowhere", "git worktree list", "git worktree add x", "cd '<lane>'; git worktree remove .",
        "npm run publish", "npm --prefix web run publish", "npm --silent run publish", "npm run publish-docs", "npm view publish", "npm -w web view publish",
        "npm install publish", "cmd /c npm run build", "cmd /c echo npm publish", "python -m unittest publish", "python -X utf8 -m pytest -k upload", "python -X utf8 -m venv x", "python -W ignore -m twine check dist/*", "uv run pytest -k publish", "python -m http.server",
        "npm --prefix web run ci", "bash -c ls", "cmd /c dir", "bash 'env.sh'", "ssh machine ls", "pwsh -NoProfile -File env.ps1",
        "npm run ci", "npm install ci", "npm test -- ci", "python tools/up.py", "rg 'tools/slow.py'", "git add tools/slow.py", "cat tools/slow.py",
        "kit ready x", "kit gate run", "kit merge x", "kit level x", "kit level x --raise full --why y", "kit ask 'may I?' --pick x", "kit tick once", "kit batch x",
        "kit status", "", "ls"],
}
# (what it says, what differs from a builder's shell call in the main checkout)
MORE = [
    *[(PASS, {"agent": "coordinator", "command": c}) for c in ("gh pr close 3", "kit drop x", "kit spawn reviewer b1 --note 'w'", "kit deploy", "kit gate ship", "npm ci", "kit owner yes a --words b")],
    *[("counts as typed by the owner", {"command": c, **who}) for c in ("kit owner set builders 4", "kit menu")
      for who in ({"agent": "coordinator"}, {"agent": "build", "chat": True})],
    *[(PASS, {"agent": "coordinator", "command": c}) for c in ("kit owner set builders 4 --words 'up to 4'", "kit owner set x y --words=z",
                                                              "kit owner --help", "kit menu --help")],
    ("publishes", {"agent": "coordinator", "command": "npm publish"}), ("is the reviewer's", {"agent": "coordinator", "command": "kit review x"}),
    (PASS, {"agent": "reviewer", "command": "kit review x"}), ("is the coordinator's", {"agent": "reviewer", "command": "kit drop x"}),
    ("publishes", {"agent": "general", "command": "npm publish"}), ("is the coordinator's", {"agent": "", "command": "kit drop x"}),
    # no readable table: nobody is the coordinator, or a reviewer
    ("is the coordinator's", {"agent": "coordinator", "roles": "nowhere.json", "command": "kit drop x"}),
    ("writes on GitHub", {"agent": "coordinator", "roles": "nowhere.json", "command": "gh pr close 3"}),
    ("is the reviewer's", {"agent": "reviewer", "roles": "nowhere.json", "command": "kit review x"}),
    ("publishes", {"agent": "build", "chat": True, "roles": "nowhere.json", "command": "npm publish"}),
    # the owner's own chat: only lost work, secrets and the guards' files
    *[(PASS, {"agent": "build", "chat": True, "command": c}) for c in ("npm publish", "gh pr create", "kit drop x", "curl -X POST https://a.com")],
    ("publishes", {"agent": "build", "command": "npm publish"}), ("publishes", {"agent": "builder", "chat": True, "command": "npm publish"}),
    ("shows the value of", {"agent": "build", "chat": True, "command": "npm publish; echo $env:HF_TOKEN"}),
    ("a guard's own file", {"agent": "build", "chat": True, "command": "rm .kit/kit.json"}),
    ("is a link", {"agent": "build", "chat": True, "command": "git worktree remove <linked>"}),
    # the kit's own records: its commands write them, no role does
    *[("holds the kit's own records", {**who, "tool": "edit", "input": {"path": p}, "dir": d}) for who in (*[{"agent": a} for a in ("coordinator", "builder", "reviewer", "general", "")],
      {"agent": "build", "chat": True}) for d, p in (("<root>", ".work/kit/owner.json"), ("<lane>", "<root>/.work/kit/owner.json"), ("<lane>", ".work\\kit\\b1\\ready.json"))],
    *[("holds the kit's own records", {"agent": a, "command": c}) for a in ("coordinator", "builder") for c in ("Set-Content .work/kit/owner.json '{}'",
      "echo x > .work/kit/owner.json", "cp a.json .work/kit/owner.json", "cd .work/kit; echo x > owner.json", "mv .work/kit .work/k",
      "[IO.File]::WriteAllText('<root>/.work/kit/owner.json', $t)", "cd '<lane>'; echo x > <root>/.work/kit/a")],
    ("holds the kit's own records", {"workdir": "<root>/.work/kit", "command": "sed -i s/a/b/ owner.json"}),
    *[(PASS, {"command": c}) for c in ("cat .work/kit/owner.json", "cp .work/kit/owner.json .work/o.json", "echo x > .work/kit.md", "echo x > .work/kits/a", "ls .work/kit > .work/l")],
    (PASS, {"tool": "write", "input": {"path": ".work/report.md"}}), (PASS, {"command": "python tools/kit/kit.py ready b1"}),
    # a program behind `Start-Process` is a call like any other
    *[("counts as typed by the owner", {"agent": a, "command": c}) for a in ("coordinator", "builder") for c in (
      "Start-Process python -ArgumentList 'tools/kit/kit.py owner set ship auto'", "Remove-Item Env:X; Start-Process python -ArgumentList 'tools/kit/kit.py owner set ship auto' -Wait",
      "Start-Process -FilePath python -ArgumentList '-I','tools/kit/kit.py','owner','set','ship','auto' -WindowStyle Hidden", "saps -Args 'tools/kit/kit.py','menu' -FilePath python",
      "saps python -Wait -Args @('tools/kit/kit.py', 'menu')", "start python 'tools/kit/kit.py menu'", "Start-Process -WorkingDirectory x kit menu",
      "Start-Process pwsh -ArgumentList '-NoProfile -Command kit menu'", "Start-Process cmd '/c kit owner set a b'", "Start-Process pwsh '-c','python tools/kit/kit.py menu'")],
    ("is the coordinator's", {"command": "Start-Process kit 'drop x'"}), *[("publishes", {"command": c}) for c in ("Start-Process npm -ArgumentList 'publish'", "saps -Args 'publish' -FilePath npm")],
    ("holds the kit's own records", {"command": "Start-Process pwsh -ArgumentList '-c Set-Content .work/kit/owner.json x'"}),
    *[(PASS, {"command": c}) for c in ("Start-Process python -ArgumentList 'tools/kit/kit.py ready b1'", "Start-Process code .", "Start-Process pwsh -ArgumentList '-File a.ps1' -Wait",
      "Start-Process npm -ArgumentList 'run dev' -RedirectStandardOutput .work/o.txt", "Start-Process $exe", "Start-Process -WorkingDirectory menu kit status")],
    # the folder a call runs in
    (PASS, {"dir": "<lane>", "command": "echo x > .kit/kit.json"}), (PASS, {"workdir": "<lane>", "command": "echo x > tools/kit/a"}),
    ("a guard's own file", {"dir": "<lane>", "command": "echo x > <root>/.kit/kit.json"}),
    ("a guard's own file", {"dir": "<lane>", "command": "cd <root>; echo x > .kit/kit.json"}),
    ("a guard's own file", {"dir": "<root>/tools", "command": "echo x > kit/a"}),
    # what says what an agent may do: in every tree the agents and the settings, in the main checkout the plugins and commands too
    *[("says what an agent may do", {"agent": a, "tool": t, "input": {k: p}, "dir": d}) for a in ("coordinator", "builder", "reviewer", "general", "")
      for t, k in (("edit", "path"), ("write", "filePath")) for d, p in (
          ("<root>", ".opencode/agents/coordinator.md"), ("<root>", "<lane>/.opencode/agents/builder.md"), ("<lane>", ".opencode\\agents\\x\\y.md"),
          ("<root>", "opencode.json"), ("<lane>", "opencode.jsonc"), ("<lane>", ".opencode/opencode.json"), ("<root>", ".opencode/plugins/mine.ts"),
          ("<root>", ".opencode/command/x.md"))],
    ("says what an agent may do", {"tool": "patch", "input": {"patchText": "*** Begin Patch\n*** Update File: .opencode/agents/builder.md\n"}}),
    ("says what an agent may do", {"agent": "build", "command": "echo x > .opencode/agents/builder.md"}),
    *[(PASS, {"agent": "build", "chat": True, **c}) for c in ({"command": "echo x > .opencode/agents/builder.md"},
      {"tool": "edit", "input": {"path": "opencode.json"}}, {"tool": "write", "input": {"path": ".opencode/plugins/mine.ts"}})],
    *[("a guard's own file", {"agent": "build", "chat": True, "tool": "edit", "input": {"path": f}}) for f in (".opencode/plugins/outside.js", ".kit/kit.json")],
    # OpenCode's settings for the whole machine, where its variables put them too
    *[("says what an agent may do", {"agent": a, "tool": "edit", "input": {"path": p}}) for a in ("coordinator", "builder", "general", "")
      for p in ("<machine>/.config/opencode/opencode.json", "<machine>/.config/opencode/agents/x.md", "<machine>/.opencode/plugins/a.js", "<machine>/xdg/opencode/opencode.jsonc",
                "<machine>/dir/agents/x.md", "<machine>/own.json")],
    *[("says what an agent may do", {"command": c}) for c in ("Set-Content ~/.config/opencode/opencode.json x", "echo x > $HOME/.config/opencode/agents/x.md",
      "Set-Content \"$env:USERPROFILE\\.config\\opencode\\opencode.jsonc\" x", "echo x > <machine>/dir/opencode.json", "rm -r <machine>/.config/opencode",
      "cd <machine>/.config/opencode; echo x > opencode.json", "[IO.File]::WriteAllText('<machine>/own.json', $t)", "cp a.md <machine>/xdg/opencode/agents/")],
    ("says what an agent may do", {"workdir": "<machine>/.config/opencode", "command": "sed -i s/ask/allow/ opencode.json"}),
    ("says what an agent may do", {"agent": "build", "tool": "write", "input": {"path": "<machine>/.config/opencode/opencode.json"}}),
    (PASS, {"agent": "build", "chat": True, "tool": "write", "input": {"path": "<machine>/.config/opencode/opencode.json"}}),
    (PASS, {"agent": "build", "chat": True, "command": "echo x > ~/.config/opencode/opencode.json"}),
    *[(PASS, {"command": c}) for c in ("cat ~/.config/opencode/opencode.json", "Get-Content <machine>/.config/opencode/AGENTS.md > .work/a.md", "ls $HOME/.config/opencode",
      "cp <machine>/.config/opencode/opencode.json .work/x.json", "echo x > <machine>/.config/other/a.json", "echo x > <machine>/dir2/a.json", "echo x > <machine>/own.json.bak", "echo x > Z:/a.json", "echo x > //server/share/a.json")],
    # an edit tool's `~/` is the home folder, for every path it takes
    *[("says what an agent may do", {"agent": a, "tool": t, "input": i}) for a in ("coordinator", "builder") for t, i in (
      ("write", {"path": "~/.config/opencode/opencode.jsonc"}), ("edit", {"filePath": "~/.config/opencode/agents/x.md"}), ("edit", {"path": "~\\.opencode\\agents\\x.md" if os.name == "nt" else "~/.opencode/agents/x.md"}),
      ("patch", {"patchText": "*** Update File: ~/.config/opencode/opencode.json\n"}))],
    ("a guard's own file", {"tool": "write", "input": {"path": "~/../root/.kit/kit.json"}}), (PASS, {"tool": "write", "input": {"path": "~/notes.md"}}),
    # a path in a variable, put together, or behind a `cd`
    *[("says what an agent may do", {"agent": a, "command": c}) for a in ("coordinator", "builder") for c in (
      "$f=\"$HOME\\.config\\opencode\\opencode.jsonc\"; Set-Content $f x", "$f = \"$env:USERPROFILE/.config/opencode/opencode.jsonc\"; [IO.File]::WriteAllText($f, $t)",
      "$f = Join-Path $HOME '.config/opencode/opencode.json'; $t = gc $f -Raw; Set-Content $f $t", "$f='~/.config/opencode/agents/x.md'; echo x > $f",
      "Set-Content (Join-Path $HOME '.config/opencode/opencode.json') x", "$d=\"$HOME/.config/opencode\"; Copy-Item x \"$d/opencode.jsonc\"",
      "$d=\"$HOME/.config\"; $f=\"$d/opencode/agents/x.md\"; Set-Content $f x", "f=~/.config/opencode/opencode.json; cp a \"$f\"", "export F=\"$HOME/.config/opencode/a.md\"; echo x > $F",
      "cd ~/.config/opencode; Set-Content opencode.jsonc x", "cd $HOME/.config/opencode; echo x > agents/x.md", "$d='~/.config/opencode'; cd $d; echo x > a.md",
      "Push-Location (Join-Path $HOME '.config/opencode'); echo x > opencode.json", "cd $where; echo x > opencode.json", "cd $where; echo x > .opencode/agents/x.md",
      "Set-Content $env:OPENCODE_CONFIG x", "Set-Content \"$env:OPENCODE_CONFIG_DIR/agents/x.md\" x", "Set-Content \"$env:XDG_CONFIG_HOME/opencode/opencode.json\" x", "echo x > $OPENCODE_CONFIG",
      "Set-Content \"$PWD/opencode.json\" x", "Set-Content \"$(git rev-parse --show-toplevel)/opencode.json\" x", "$p = Join-Path $PWD '.opencode/agents/builder.md'; Set-Content $p x",
      "$p=(Join-Path (Get-Location) '.opencode/agents/builder.md'); $s=[IO.File]::ReadAllText($p); [IO.File]::WriteAllText($p,$s.Replace('a','b'))",
      "$p = (Resolve-Path .opencode/agents/builder.md).Path; Set-Content $p x", "$p = 'a.txt'; $p = '.opencode/agents/builder.md'; Set-Content $p x",
      "foreach ($f in Get-ChildItem .opencode/agents/*.md) { (gc $f) -replace 'a','b' | Set-Content $f }", "Get-ChildItem .opencode/agents | % { Set-Content $_.FullName x }",
      "for f in .opencode/agents/*.md; do sed -i s/a/b/ \"$f\"; done", "$all = '.opencode/agents/a.md','.opencode/agents/b.md'; foreach ($f in $all) { Set-Content $f x }",
      "$f = Get-Item opencode.json; Set-Content $f.FullName x", "Set-Content -Value x -Path .opencode/agents/b.md", "Set-Content (Join-Path $x '.opencode/agents/b.md') x",
      "$f = '.opencode/agents/b.md'; if ($x) { $f = 'a.txt' }; Set-Content $f x", "f=.opencode/agents/b.md; test $x && { f=a.txt; }; echo x > $f", "Set-Content -Force .opencode/agents/b.md x", "Set-Content a.txt, .opencode/agents/b.md x", "$all = gci .opencode/agents; foreach ($f in $all) { Set-Content $f x }", "$d = gci .opencode/agents; cd $d; echo x > a.md",
      "gci .opencode/agents | % { $t = gc $_ -Raw; [IO.File]::WriteAllText($_.FullName, $t) }", "foreach ($k in '.opencode/agents/a.md','b') { Set-Content \"$PWD/$k\" x }",
      "foreach ($k in '.opencode/agents/a.md','b') { Set-Content \"$HOME/$k\" x }", "foreach ($k in '.opencode/agents/a.md') { $t = Join-Path $PWD $k; Set-Content $t x }", "foreach ($n in $names) { Set-Content \".opencode/agents/$n.md\" x }")],
    *[("a guard's own file", {"command": c}) for c in ("$f = \"$PWD/.kit/kit.json\"; Set-Content $f x", "Set-Content \"$env:KIT_TEST/.kit/kit.json\" x", "echo x > \"${KIT_TEST}/.kit/kit.json\"",
      "Set-Content \"$(git rev-parse --show-toplevel)/.kit/kit.json\" x", "$p = (Resolve-Path .kit/kit.json).Path; Set-Content $p x")], ("holds the kit's own records", {"command": "$f = Join-Path $PWD .work/kit/owner.json; Set-Content $f x"}),
    (PASS, {"agent": "build", "chat": True, "command": "$f=\"$HOME/.config/opencode/opencode.jsonc\"; Set-Content $f x"}),
    *[(PASS, {"command": c}) for c in ("$f=\"$HOME/.config/opencode/opencode.jsonc\"; Get-Content $f", "$f=\"$HOME/.config/opencode/opencode.jsonc\"; Get-Content $f > .work/a.json",
      "$f=\"$HOME/.config/opencode/opencode.jsonc\"; Copy-Item $f \"$PWD/.work/x.json\"", "cd ~/.config/opencode; ls; cat opencode.jsonc", "$out = Join-Path $PWD 'src/a.txt'; rg x opencode.json > $out",
      "$d='.work'; cat .opencode/agents/builder.md > \"$d/b.md\"", "foreach ($f in 'a','b') { Set-Content $f x }", "Set-Content $f x", "echo x > $x/a.txt",
      "git commit -m 'Say what .opencode/agents/x.md and opencode.json hold'; Set-Content $f x", "cd $where; echo x > a.txt", "$p = '.opencode/agents/b.md'; $p = 'a.txt'; Set-Content $p x",
      "$p=\"$PWD\\src\\a.ts\"; [IO.File]::WriteAllText($p, 'opencode.json')", "foreach ($f in gci .opencode/agents) { gc $f }", "$a = gc .opencode/agents/b.md -Raw; Set-Content \"$out/s.md\" ($a + 'x')", "Set-Content a.txt .opencode/agents/b.md", "gci src | % { Set-Content $_.FullName (gc .opencode/agents/b.md -Raw) }",
      "ssh machine 'if true; then git worktree remove \"$T\"; fi'",
      # it names such a file, and writes elsewhere to a place that cannot be read
      "git grep x -- .opencode tools; [IO.File]::WriteAllText((Resolve-Path $f), $n)", "cat .opencode/agents/a.md; echo x > $out", "gci .opencode/agents | % { gc $_ }; gci src | % { Set-Content $_.FullName x }",
      "$keys = '.opencode/agents/a.md','b.md'; foreach ($k in $keys) { git show HEAD:$k > \"<tmp>/o/$k\" }", "$keys = '.opencode/agents/a.md','b.md'; foreach ($k in $keys) { gc $k > \".work/o/$k\" }",
      "foreach ($k in '.opencode/agents/a.md') { $t = \"$HOME/x/$k\"; Set-Content $t x }", "foreach ($k in '.opencode/agents/a.md') { $t = Join-Path \"$HOME/x\" $k; Set-Content $t x }",
      "foreach ($k in '.opencode/agents/a.md') { Set-Content (Join-Path \"$HOME/x\" $k) x }", "cd $HOME; ls > <tmp>/l")],
    # a loop: only the file's name cannot be read, its folder is written out
    *[(want, {"agent": a, "command": c.replace("<at>", at)}) for a in ("coordinator", "builder")
      for want, at in (("holds the kit's own records", "<root>/.work/kit"), ("a guard's own file", "<root>/tools/kit/guard"), ("a guard's own file", "<root>/.kit"),
                       ("says what an agent may do", "<root>/.opencode/plugins"), ("says what an agent may do", "<root>/.opencode/commands"))
      for c in ("foreach ($n in 'owner','state') { Set-Content <at>/$n.json x }", "foreach ($f in 'a.mjs','b.mjs') { Copy-Item core/guard/$f <at>/$f }",
                "for f in a b; do cp x/$f <at>/$f; done", "for f in a b; do echo x > \"<at>/$f.json\"; done", "'a','b' | % { Set-Content \"<at>/$_.json\" x }")],
    *[(PASS, {"command": c}) for c in ("foreach ($n in 'owner','state') { Get-Content <root>/.work/kit/$n.json }", "foreach ($f in 'a','b') { Copy-Item <root>/tools/kit/guard/$f .work/o/$f }",
      "for f in a b; do cp x/$f .work/o/$f; done", "foreach ($f in 'a','b') { Set-Content src/$f.txt x }", "for f in a b; do echo x > \"tools/$f.json\"; done",
      "foreach ($f in 'a','b') { Set-Content <root>/.work/kitchen/$f x }",
      "foreach ($f in 'package.json','.gitignore') { Set-Content <root>/.opencode/$f x }")],
    # the same files, by a call that runs beside them
    *[("says what an agent may do", {"workdir": d, "command": c}) for d, c in (("<root>/.opencode/agents", "Set-Content coordinator.md x"),
      ("<lane>/.opencode", "echo x > agents/builder.md"), ("<root>/.opencode", "echo x > opencode.json"), ("<lane>", "sed -i s/a/b/ .opencode/agents/x.md"),
      ("<root>/.opencode/plugins", "[IO.File]::WriteAllText('mine.js', $t)"), ("<root>/.opencode/agents", "cp <tmp>/builder.md ."))],
    ("a guard's own file", {"workdir": "<root>/.kit", "command": "echo x > kit.json"}),
    ("a guard's own file", {"tool": "edit", "input": {"path": ".git/hooks/pre-push"}}), ("a guard's own file", {"tool": "write", "input": {"path": "<root>/.git/config"}}),
    (PASS, {"tool": "write", "input": {"path": "<other>/.git/config"}}),
    *[(PASS, {"dir": "<lane>", "command": c}) for c in ("echo x > .opencode/plugins/mine.ts", "echo x > .opencode/commands/a.md", "mkdir .opencode/plugins",
      "python tools/kit/kit.py roles gen", "kit roles gen", "kit roles check")],
    *[(PASS, {"agent": "coordinator", "command": c}) for c in ("kit deploy", "python -I -X utf8 tools/kit/kit.py deploy .", "kit roles gen",
      "cat .opencode/agents/builder.md", "cp .opencode/agents/builder.md .work/b.md", "cp opencode.json .work/", "git checkout HEAD -- .opencode/agents/builder.md",
      "Get-Content opencode.json > .work/a.json", "echo x > .opencode/skills/a/SKILL.md", "echo x > web/opencode.json.md",
      "echo x > <tmp>/scratch/.opencode/agents/a.md", "echo x > <other>/.opencode/agents/a.md", "[IO.File]::ReadAllText('<root>/opencode.json')",
      "[IO.File]::WriteAllText('<root>/a.md', 'see .opencode/agents/builder.md')")],
    ("write the full path out", {"command": "mkdir \"$p/.opencode/agents\""}), (PASS, {"command": "echo x > \"$p; a/.opencode/agents/b\""}),
    ("is a link", {"dir": "<linked>", "command": "git worktree remove ."}), ("is a link", {"command": "git -C <linked> worktree remove ."}),
    # the kit's own repository
    *[("a guard's own file", {"dir": "<kitrepo>", "root": "<kitrepo>", "command": f"echo x > core/{f}"}) for f in ("guard/a.mjs", "roles/roles.json")],
    # other tools
    # the tool `grep` prints what it finds: a login file, a folder with one in it, a `.env` that an `include` takes in
    *[("holds a login", {"agent": a, "tool": "grep", "input": {"pattern": ".", **i}}) for a in ("coordinator", "helper", "build", "") for i in (
        *({"path": p} for p in ("~/.npmrc", "~/.ssh", "~/.ssh/id_ed25519", "~", "~/.config", "~/.config/gh/hosts.yml", "~/.claude", "/srv/x/auth.json", ".env", "web/.env.production",
                                  "~/.pi", "~/.pi/agent/auth.json", "~/.kube", "~/.kube/config", "~/.pypirc", "~/.pgpass", "~/.ssh/deploy_key", "~/.ssh/work.pem",
                                  # the same places in another spelling: letter case, a link, pi's `@` and `file://`
                                  "~/.SSH", "~/.CLAUDE", "keys", "keys/id_ed25519", "@~/.ssh", "<url>/.npmrc", "<machine>/dots")), {"path": "~/.claude", "include": "*.json"},
        *({"path": p} for p in ("/<drive>/.ssh", "/mnt/<drive>/.npmrc", "/cygdrive/<drive>/.claude", "//?/<machine>/.ssh", "~/.npmrc::$DATA", "<share>/.claude", "<share>") if os.name == "nt"),
        {"path": "~/.npmrc", "include": "*.md"}, {"path": "~/.claude", "include": "*.md", "glob": "*.json"},
        # all but the named; a list or braces with a login among them; a list as ripgrep does not read it
        *({"path": "~/.claude", "include": x} for x in ("!*.md", "!a.txt", "*.{json,md}", "{*.json,*.md}", "{.credentials.json,a.md", "*.json,*.md", "*.json *.md", ["*.json", "*.md"])))],
    *[("too long", {"tool": "grep", "input": {"pattern": ".", **i}}) for i in ({"path": "a/" * 600}, {"include": "a" * 1001})],  # to look through a path takes the square of its length
    *[("takes in a `.env`", {"tool": "grep", "input": {"pattern": ".", "include": x}}) for x in (
        ".env", ".env*", ".env.local", "**/.env", "{a,b}/.env", "*.{env,ts}", "*", "src/**", "[.]env", ".env *.ts", [".env", "*.ts"], "*.{ts",
        "[^a]*", "[^z]env", "[[:punct:]]env", ".\\env", "app/[id]/*.ts", "*.prod", "*.dev", "*.docker", "*.ci",
        "{auth,x}.json", "aut?.json", "*auth*", ".cred*", ".net*", "app{/.,/x}env", "app{/.env,/x}", "sub{/auth,/x}.json")],
    *[(PASS, {"tool": "grep", "input": {"pattern": ".", **i}}) for i in ({}, {"path": "src"}, {"path": "web/.npmrc"}, {"path": "~/.ssh/config"}, {"path": "~/.ssh/id_rsa.pub"}, {"path": ".env.example"},
        {"path": "~/.ssh/known_hosts.old"}, {"path": "~/.ssh/authorized_keys"}, {"path": "keys/config"}, {"path": "~/.pi/agent/sessions"}, {"path": "@src"},
        {"path": "~/.claude/projects"}, {"path": "~/.local/share/opencode/tool-output"}, {"path": "~/.claude", "include": "*.md"}, {"path": "~", "include": "**/src/a-b_?.{ts,tsx}"}, {"path": "src", "include": "!*.md"},
        *({"include": x} for x in ("*.ts", "{a.md,docs/*.md}", "*.test.*", "Dockerfile*", "src/**/env.ts", ".env.example", "!.env", "*.json", "*.{json,md}", "package.json", "src{/a,/b}/*.{ts,tsx}")))],
    (PASS, {"tool": "glob", "input": {"pattern": "**/.env"}}),
    *[("`kit drop <id>`", {"agent": a, "tool": "opencode_worktree_remove", "input": {"directory": "<lane>"}, "chat": True})
      for a in ("coordinator", "builder", "build", "general")],
    *[("a guard's own file", {"tool": t, "input": i}) for t, i in (
        ("edit", {"path": ".kit/kit.json"}), ("write", {"path": "<root>/tools/kit/new.mjs"}), ("edit", {"filePath": "tools\\kit\\a.mjs"}),
        ("write", {"path": "src/../.kit/x.json"}), ("patch", {"patchText": "*** Begin Patch\n*** Update File: .kit/kit.json\n"}))],
    *[(PASS, {"tool": t, "input": i}) for t, i in (
        ("edit", {"path": "src/a.txt"}), ("write", {"path": "<lane>/.kit/kit.json"}), ("read", {"path": ".kit/kit.json"}), ("write", {}))],
    (PASS, {"tool": "edit", "input": {"path": ".kit/kit.json"}, "dir": "<lane>"}),
    ("names no model", {"tool": "subagent", "input": {"agent": "reader", "model": "a/b"}}), (PASS, {"tool": "subagent", "input": {"agent": "reader"}}),
    (PASS, {"tool": "subagent", "agent": "build", "chat": True, "input": {"model": "a/b"}}),
]


class Outside(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        at = Path(tmp.name).resolve()
        cls.at = {k: (at / k).as_posix() for k in ("root", "lane", "linked", "other", "kitrepo", "machine")} | {"tmp": at.as_posix()}
        cls.at |= {"url": (at / "machine").as_uri(), "drive": cls.at["machine"].replace(":", "", 1), "share": "//localhost/" + cls.at["machine"].replace(":", "$", 1)}

        def git(tree, *args):
            subprocess.run(["git", "-C", str(tree), "-c", "user.name=t", "-c", "user.email=t@t", *args], check=True, capture_output=True)
        for name in ("root", "other", "kitrepo"):
            (at / name / "tools" / "kit").mkdir(parents=True)
            git(at / name, "init", "-q", "-b", "main")
            git(at / name, "commit", "-q", "--allow-empty", "-m", "a")
        for name in ("lane", "linked"):
            git(at / "root", "worktree", "add", "-q", str(at / name), "-b", name)
        (at / "kitrepo" / "core").mkdir()
        (at / "kitrepo" / "core" / "VERSION").write_text("1")
        (at / "modules").mkdir()
        for f in (".npmrc", ".ssh/id_ed25519", ".ssh/config", "dots/auth.json"):  # made-up logins
            (at / "machine" / f).parent.mkdir(parents=True, exist_ok=True)
            (at / "machine" / f).write_text("token=MADE-UP\n")
        for link, to in ((at / "linked" / "node_modules", at / "modules"), (at / "root" / "keys", at / "machine" / ".ssh"), (at / "machine" / ".codex", at / "machine" / "dots")):
            if os.name == "nt":  # a junction needs no rights
                subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(to)], check=True, capture_output=True)
            else:
                link.symlink_to(to)
            cls.addClassCleanup(os.rmdir if os.name == "nt" else os.unlink, link)
        (at / "roles.json").write_text(json.dumps({"roles": ROLES}))
        (at / "kit.json").write_text(json.dumps(KIT))
        (at / "run.mjs").write_text(RUN, encoding="utf-8")

    def fill(self, x):
        text = json.dumps(x)
        for name, path in self.at.items():
            text = text.replace(f"<{name}>", path)
        return json.loads(text)

    def judge(self, rows, root="root"):
        machine = self.at["machine"]
        env = {**{k: v for k, v in os.environ.items() if os.name != "nt" or k.upper() != "HOME"},  # Windows has no `HOME` of its own
               "HOME" if os.name != "nt" else "KIT_HOME": machine, "KIT_TEST": self.at["root"], "USERPROFILE": machine, "XDG_CONFIG_HOME": f"{machine}/xdg", "OPENCODE_CONFIG_DIR": f"{machine}/dir", "OPENCODE_CONFIG": f"{machine}/own.json"}
        done = subprocess.run([NODE, f"{self.at['tmp']}/run.mjs", GUARD.as_uri()], capture_output=True, text=True, encoding="utf-8", env=env,
                              timeout=120, input=json.dumps({"root": self.at[root], "roles": f"{self.at['tmp']}/roles.json",
                                                             "kit": f"{self.at['tmp']}/kit.json", "calls": self.fill(rows)}))
        self.assertEqual(done.returncode, 0, done.stderr)
        *said, stops, passes = json.loads(done.stdout)
        self.assertIn("publishes", stops, "outside.js throws the refusal")
        self.assertEqual(passes, "", "outside.js lets the rest go")
        return said

    def test_table(self):
        rows = [(want, {"command": c}) for want, cs in SHELL.items() for c in cs] + [r for r in MORE if "root" not in r[1]]
        said = self.judge([row for _, row in rows])
        wrong = [f"{row}\n   wanted {want or 'to pass'!r}, said {got!r}" for (want, row), got in zip(rows, said, strict=True)
                 if (want not in got if want else got)]
        self.assertEqual(wrong, [], "\n" + "\n".join(wrong))
        for got in filter(None, said):
            self.assertRegex(got, r"^gate: .+(; fix: .+|rule \d)", "a refusal names its way past")

    def test_every_file_of_its_own_the_engine_names_is_covered(self):
        engine = GUARD.parent / "engine" / "opencode.py"
        if not engine.exists():
            self.skipTest("no engine beside the guards yet")
        own = ast.literal_eval(re.search(r"^OWN = (\{.*\})$", engine.read_text(encoding="utf-8"), re.M)[1])
        rows = [{"tool": "edit", "input": {"path": p + "x.md" * p.endswith("/")}} for p in sum(own.values(), [])]
        self.assertEqual([p for p, said in zip(rows, self.judge(rows), strict=True) if not said], [])

    def test_the_kits_own_repository(self):
        rows = [r for r in MORE if "root" in r[1]]
        for (want, row), got in zip(rows, self.judge([row for _, row in rows], "kitrepo"), strict=True):
            self.assertIn(want, got, row)


if __name__ == "__main__":
    unittest.main()
