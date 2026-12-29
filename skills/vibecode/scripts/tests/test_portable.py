"""The kit runs alike on Windows, macOS and Linux (run: python3 -X utf8 -m unittest discover -s scripts/tests).

The scan: every tracked line that names one OS's shell, paths or process calls is a place to look, not a fault (a
README line that names Windows counts too). A file may hold such lines only as many as `ALLOWED` lists: a new one
fails, and so does a count that fell, until the table falls with it. A line that must stay OS-only is listed in the
commit that adds it: after `git add` (the scan reads tracked files),
`python3 -X utf8 scripts/tests/test_portable.py --update` sets the counts, then its comment says why."""
import ast
import json
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[4]
SHORT = (("skills/vibecode/templates/", "T/"), ("skills/vibecode/", "S/"))  # the table's names
GROUPS = {
    "ps": r"pwsh|powershell|\.ps1\b",
    "cmdlet": r"\b(Get-Content|Select-String|Start-Process|Get-ChildItem|ForEach-Object|Set-Content|Out-File|"
              r"Get-Process|Stop-Process|Get-CimInstance|Test-Path|New-Item|Remove-Item|Where-Object|Select-Object|"
              r"Start-Sleep|Write-Host|Get-Date|Join-Path|Invoke-\w+)\b",
    "env": r"\$env:|%[A-Z]+%|\b(APPDATA|USERPROFILE|LOCALAPPDATA|ProgramFiles|HOMEDRIVE)\b",
    "drive": r"\b[A-Z]:[\\/]",
    "win": r"\b(Win32|win32|Windows|windows|msvcrt|winreg|windll|taskkill|tasklist|schtasks|WSL|wsl|LogonUI)\b"
           r"|os\.name|sys\.platform|platform\.system|== ?.nt.",
    "exe": r"\.exe\b|\bcmd /c\b|Scripts[\\/]python|\.cmd\b|\.bat\b",
    "proc": r"creationflags|CREATE_NO_WINDOW|DETACHED_PROCESS|CREATE_NEW_PROCESS_GROUP|shell=True|start_new_session",
    "bslash": r"\b(tools|docs|skills|templates)\\\\?[a-z]",
    "python": r"\bpython (-[IXm]\b|tools[\\/])",  # a bare launcher: Linux has none, macOS's is 3.9
    "sh": r"\.sh\b|\.lock\.d\b",  # a shell script or the old folder lock
}
HIT = re.compile("|".join(f"(?:{g})" for g in GROUPS.values()))

ALLOWED = {
    ".github/core-tests/README.md": 1,  # which system the tests run on there
    ".github/core-tests/parts.py": 2,  # GitHub's machines by name: the tests run on Windows there, on macOS when asked
    ".github/core-tests/seconds.json": 1,  # the times on each system
    ".github/core-tests/send.py": 3,  # which systems a commit is sent to
    ".github/core-tests/test_parts.py": 16,  # made-up results of a Windows part, and one that runs; this user's folder as Windows writes it
    ".github/workflows/core-tests.yml": 6,  # macOS only when asked; why not from Git Bash; Windows' own folder for scratch files has a short name
    "CHANGELOG.md": 41,  # +2: pi Windows shim and taskkill tree-kill entries; +3: pi lanes' brief past `pi.cmd`, not detached; +1: round 8's moved `USERPROFILE`; +1: round 7's main hook names `git.exe`; +2: the gate tests' ssh guard names `cmd /c` and Git for Windows; +1: the delete guard skips pwsh's `-ErrorAction` value and `Env:` drive; +2: relpath-guard, a Windows-only trap; +1: /digest's time `--windows`; +3: kit-coord-fix's delete rule names the commands; +2: r3's wrapped deletes (cmd, pwsh); +2: git-guard reads `git.exe`, pwsh's escapes and `-EncodedCommand`; +2: round 2's renamed git (`Set-Alias`, `%g%`) and moved HOME, USERPROFILE; +1: Claude Code lanes per OS; +1: the start's printed line is PowerShell's on Windows, sh's elsewhere
    # +1: restart-oc's child per OS; +1: the pacer's quota windows (kit-providers)
    "UPDATE.md": 1,  # `python3` is `python` there
    "core/branch/send.py": 1,  # a batch file would read a title as commands
    "core/branch/tests/test_send.py": 2,  # a folder as a server's address
    "docs/archive/optimizations-log.md": 9,
    ".gitattributes": 2,  # the kit's own deploy added `*.cmd` and `*.bat` eol=crlf (its `.gitignore` lines: no hit)
    "docs/MACHINES.md": 1,  # the kit's own: machine A runs Windows, B macOS
    "docs/VISION.md": 1,  # the kit's own limits: Windows, macOS, Linux
    "S/scripts/tests/test_opencode_load.py": 1,  # USERPROFILE beside HOME: the temp home on every OS
    "S/scripts/tests/test_deployed_suites.py": 4,  # temp home's USERPROFILE; own session; a crash's group; its window
    "S/scripts/tests/test_first_message.py": 21,  # the delete commands the coordinator refuses or runs, both shells
    "S/scripts/tests/source-denies.json": 10,  # the source project's agents' denies: both shells' deletes, python.exe
    "README.md": 13,  # +2: Install's Windows lines (the pwsh heading, its Test-Path), beside the macOS ones; +1: /digest's time windows; +2: Start here's PATH line per OS, the Layout's bin/vibecode.cmd; +1: the install line per OS
    "bin/vibecode.cmd": 2,  # the vibecode shim for cmd and pwsh: python, as a Windows install names it; +1: no program out of the current folder
    "S/knowledge-and-roles.md": 3,
    "S/scripts/start_art.py": 19,  # the start screen per OS: escapes turned on in a Windows console and its mode put back,
    # keys read by msvcrt there and by termios elsewhere, 24-bit colour taken for granted on Windows; +5: NUL says it is a
    # terminal and is none, so the menu asks Windows for a console (windll, msvcrt); +4: keys typed before a menu are
    # dropped by msvcrt there and by termios elsewhere
    "S/scripts/tests/test_upgrade.py": 1,  # a fake home for owner_profile.py sync: USERPROFILE beside HOME
    "S/scripts/tests/test_deploy.py": 5,  # real_home() ignores HOME and USERPROFILE: a test sets both; +2: pi upgrade & setup temp home USERPROFILE
    "S/scripts/tests/test_opencode_min.py": 3,  # a fake opencode on PATH per OS (an opencode.cmd on Windows); temp home
    "S/scripts/trial.py": 3,  # a turn's tree kill (taskkill, its own session)
    "S/scripts/trial_login.py": 3,  # the trial's temp home sets USERPROFILE; npm's opencode.cmd
    "S/SKILL.md": 2,
    "T/always/AGENTS.md": 2,
    "T/always/dot-opencode/agents/architect.md": 40,
    "T/always/dot-opencode/agents/designer.md": 40,
    "T/always/dot-opencode/agents/helper.md": 208,
    "T/always/dot-opencode/agents/librarian.md": 40,
    "T/always/dot-opencode/agents/plan-review.md": 40,
    "T/always/dot-opencode/agents/pregroomer.md": 40,
    "T/always/dot-opencode/agents/product.md": 40,
    "T/always/dot-opencode/plugins/spawn-gate.js": 1,  # python on win32, python3 elsewhere
    "T/always/dot-opencode/plugins/ctx-guard.js": 1,  # the same launcher choice
    # git-guard: git as each shell spells it (`git.exe`, pwsh's `` ` `` and here-strings, cmd's `^`, a Windows path)
    "T/always/dot-opencode/plugins/git-guard.js": 8,  # +1: the main guard's `typed` reads a pwsh, cmd or bash shell that runs a push; +2: review 5, a shell's name as one word (`SHELL`) and its `.exe` stripped
    "T/always/tools/work/nested_rules.mjs": 1,  # paths compared without case on win32
    "T/always/tools/work/main_hook.mjs": 2,  # paths compare case-blind on Windows; +1: `path.relative` is too
    "T/always/tools/work/git_argv.mjs": 26,  # +1: round 8's `HOMEDRIVE`/`HOMEPATH` refusal text; +3: the delete guard reads pwsh's parameter values, `Env:`, `$x =`; +3: `$env:HOME =` read as a variable set (2), a `\` pwsh keeps as a folder;
    # +1: the delete guard's temp-folder forms; +5: round 2, git renamed (pwsh `Set-Alias`, cmd `%g%`) and HOME,
    # USERPROFILE moved; +1: main-guard reads pwsh's `$env:GIT_DIR =`
    "T/always/tools/work/tests/test_git_argv.py": 65,  # +2: product, architect, plan-review deletes; +1: round 9's junction for a linked path; +7: round 8's env-write rows (`Env:`, `cmd /c set`, `USERPROFILE`); +7: round 7's `git.exe`, `$env:` and path rows; +7: trial existing-1-c's pwsh cleanups; +2: the review's wrapped, listed and absolute deletes; +5: the builder's delete and discard forms; +10: round 2's pwsh and cmd forms, its real-git test's env; +1: round 3's `$env:GIT_DIR` +7: `$env:HOME`, `$env:VIBECODE_MAIN`, `$env:GIT_DIR` and split `Remove-Item` rows, pwsh folder moves before a push entry, a `.sh` search on main; +2: review 5, a quoted Git `bash.exe` path and a `Get-Content` search;
    "T/always/gitattributes": 2,
    "T/always/tools/work/claude_lane.py": 12,  # a lane out of the chat's tree per OS: Windows' console and job flags, POSIX's own session; +5: why no brief passes npm's `pi.cmd` and why not DETACHED_PROCESS
    "T/always/tools/work/tests/test_claude_env.py": 16,  # the chat's tree kill per OS: `taskkill /T` on Windows, killpg elsewhere; +12: a kill-on-close job (Windows), a `pi.cmd` stand-in, the hook command's sh and its Windows pick
    "T/team/tools/work/tests/test_core_keep.py": 3,  # a failing python per OS: a `.cmd` (node will not start one), a script
    "T/always/tools/ci/autodeploy.py": 7,
    "T/always/tools/ci/tests/no_ssh.py": 7,  # the ssh guard reads Windows' ssh.exe, `cmd /c` and Git for Windows too
    "T/always/tools/ci/tests/test_no_ssh.py": 1,  # its case: Windows' OpenSSH path is refused
    "T/always/docs/workflow/tools.md": 6,  # the main hook's measured cost (Windows); npx-guard's refused `npx.cmd`; restart-oc's child and gate PIDs per OS; git-guard's unread `Start-Process`; the pacer's quota windows; a push entry's `<dir>` with a drive never matches
    "T/always/tools/ci/gate.py": 7,  # +1: `if a.cmd == "wait":` (the verb `wait`), which `\.cmd\b` reads as a .cmd
    # script; +1: the same for the verb `hosts`
    "T/always/tools/ci/gate_base.py": 1,  # the base check runs ci.json's `setup` in the base's tree with shell=True,
    # as the gate's own setup does
    "T/always/tools/ci/gate_cancel.py": 3,  # `gate.py cancel` kills the gate's tree per OS: `taskkill /T` on Windows,
    # `ps` and SIGKILL elsewhere; its `ps` call with no console window (`core.NO_WINDOW`, 0 off Windows)
    "T/always/tools/ci/gate_core.py": 11,
    "T/always/tools/ci/gate_ship.py": 1,
    "T/always/tools/ci/gate_slots.py": 1,  # the precheck runs ci.json's `precheck` string with shell=True, as `cmd`
    "T/always/tools/ci/lock.py": 3,
    "T/always/tools/ci/README.md": 2,
    "T/always/tools/ci/tests/test_gate.py": 2,
    "T/always/tools/ci/tests/test_lock.py": 1,
    "T/always/tools/jobs/jobs.json": 1,
    "T/always/tools/jobs/jobs.py": 6,
    "T/always/tools/jobs/tests/test_jobs.py": 5,
    "T/always/tools/kmap/kmap_found.py": 1,
    "T/always/tools/kmap/kmap_parse.py": 1,
    "T/always/tools/kmap/kmap_store.py": 1,
    "T/always/tools/kmap/tests/kit.py": 1,
    "T/always/tools/kmap/tests/test_kmap.py": 1,
    "T/always/tools/vault/hook.py": 3,
    "T/always/tools/vault/README.md": 1,
    "T/always/tools/vault/tests/test_vault_now.py": 1,
    "T/always/tools/vault/vault_app.py": 11,   # Obsidian's config, process and CLI paths per OS
    "T/always/tools/vault/vault_git.py": 2,
    "T/always/tools/vault/vault_landed.py": 1,
    "T/always/tools/vault/vault_merge.py": 2,
    "T/always/tools/vault/vault_now.py": 4,
    "T/always/tools/vault/vault_source.py": 1,
    "T/always/tools/vault/vaultify.py": 1,
    "T/always/tools/work/digest.py": 14,  # /digest's time windows (`--windows`, the busy days'), the `python -I` path note
    "T/always/tools/work/digest_data.py": 6,  # time windows; the shell words it counts (Select-String), a git format
    "T/always/tools/work/digest_days.py": 4,  # time windows (the busy days, agent-hours split at their edges)
    "T/always/tools/work/tests/test_digest.py": 6,  # time windows
    "T/always/dot-opencode/commands/digest.md": 1,  # time windows
    "T/always/tools/work/doubt.py": 4,
    "T/always/tools/work/friction.py": 15,
    "T/always/tools/work/role_data.py": 2,  # 1 after the lessons port, +1: its git call with no console window (0 off Windows)
    "T/always/tools/work/oc_cli.py": 8,  # opencode's shim names per OS, the process list per OS (ps, Win32_Process); +3: npm's `.cmd` shim to its binary, moved from tools/jobs/jobs.py
    "T/always/tools/work/tests/test_machine_check.py": 5,  # a fake home (USERPROFILE), opencode per OS, a C:/ server
    "T/always/tools/work/roles.json": 96,  # +18: the coordinator's cmd, pwsh and powershell denies and -File allows
    "T/always/tools/work/row_ledger.py": 4,
    "T/always/tools/work/provider.py": 10,  # quota windows; the agy policy's deletes, npm and pip installs, the
    # package runners without `--no` in both shells (`pip.exe`, `npx.cmd`); a venv's python under Windows `Scripts/`
    # (Remove-Item, npm.cmd); agy's Windows installer place off PATH (LOCALAPPDATA, agy.exe); `exe` the CLI's path
    "T/always/tools/work/roles.py": 2,  # `provider.cmd`, the verb's function; npx-guard's `npx.cmd` deny
    "T/always/tools/work/tests/test_provider.py": 4,  # `provider.cmd`; `npm.cmd`, `pip.exe`, `npx.cmd`: refused
    "T/always/tools/work/telemetry_rules.py": 5,  # the shell words its rules sort calls by (pwsh, findstr.exe, Get-Content)
    "T/always/tools/work/telemetry_sessions.py": 4,  # the shell words it counts (Select-String, Set-Content), a strftime
    "T/always/tools/work/tests/test_coord_audit.py": 10,
    "T/always/tools/work/tests/test_doubt.py": 10,
    "T/always/tools/work/tests/test_friction.py": 25,
    "T/always/tools/work/tests/test_integrate_vault.py": 1,
    "T/always/tools/work/tests/test_opencode_calls.py": 3,
    "T/always/tools/work/tests/test_owner_profile.py": 3,  # a fake home: USERPROFILE (OpenCode's, pi's), a Windows path
    "T/always/tools/work/tests/test_role_npx.py": 6,  # npx-guard's rows: the `npx.cmd` shim, an `e2e.sh --cmd` string
    "T/always/tools/work/tests/test_role_registry.py": 54,  # +1: the registry by a Windows path, refused to the coordinator
    "T/always/tools/work/tests/test_role_telemetry.py": 47,  # sessions' real commands it sorts: pwsh words, C:/ paths
    "T/always/tools/work/tests/test_role_value.py": 5,
    "T/always/tools/work/tokens-since.py": 1,
    "T/opencode-global/pacer.md": 3,  # +1: the limits panel's quota windows
    "T/opencode-global/plugins/news/index.js": 1,
    "T/opencode-global/plugins/news/tui.js": 1,
    "T/opencode-global/plugins/pacer/index.js": 1,
    "T/opencode-global/plugins/pacer/oc_cli.py": 8,  # a copy of tools/work/oc_cli.py (test_opencode_min)
    "T/opencode-global/plugins/pacer/pacer.py": 15,  # +7: agy's Windows installer place (LOCALAPPDATA), the quota
    # `windows` of `limits`, its `a.cmd` verb table
    "T/opencode-global/plugins/pacer/tui-core.js": 1,  # a group's quota `windows`
    "T/opencode-global/plugins/pacer/tui.js": 1,  # python on win32, python3 elsewhere
    "T/opencode-global/tests/pacer/limits_cases.py": 7,  # quota `windows`
    "T/opencode-global/tests/pacer/tui.test.mjs": 2,  # quota `windows`
    "T/opencode-global/README.md": 3,  # + the reply-style copy line for pwsh
    "T/opencode-global/scripts/metrics/metrics.py": 1,
    "T/opencode-global/tests/news/core.test.js": 1,
    "T/opencode-global/tests/news/server.test.js": 2,
    "T/opencode-global/tests/pacer/plugin.test.mjs": 1,
    "T/opencode-global/tui-plugins/ctxpick/README.md": 1,
    "T/remote/tools/work/remote-run.py": 4,
    "T/remote/tools/work/tests/test_remote_run.py": 3,
    "T/reviewers/dot-opencode/agents/reviewer.md": 48,  # +8: npx-guard's `npx.cmd` denies
    "T/team/docs/workflow/coordinator-more.md": 1,
    "T/team/docs/workflow/lane-more.md": 1,
    "T/team/tools/work/coord-audit.py": 3,
    "T/team/dot-opencode/plugins/core-keep.js": 1,
    "T/pi/dot-pi/extensions/core-keep.ts": 1,  # as core-keep.js: `python` on win32, `python3` elsewhere
    "T/pi/dot-pi/extensions/claude-sub.ts": 3,  # an append over Windows' command-line limit goes into the reminder; +2: stop() kills tree with taskkill on win32, detached process group elsewhere
    "T/pi/dot-pi/extensions/subagent.ts": 3,  # that limit, npm's `pi.cmd` shim, and escapePaths keeping Windows paths intact in Markdown
    "T/team/dot-opencode/agents/coordinator.md": 121,
    "T/team/dot-opencode/agents/builder.md": 8,  # npx-guard's `npx.cmd` denies, as in integrator.md
    "T/team/dot-opencode/agents/integrator.md": 8,
    "T/solo/dot-opencode/agents/coordinator.md": 121,
    "T/opencode-global/agents/coordinator.md": 121,  # the project coordinator's block: both shells' deletes, python.exe
    "T/team/tools/work/coord-beat.py": 4,
    "T/team/tools/work/beat_lines.py": 1,  # `python -I` leaves the folder off sys.path
    "T/team/tools/work/beat_waits.py": 3,  # that sys.path line; os.kill(pid, 0) only off Windows (it would end one)
    "T/team/tools/work/tests/test_coord_beat.py": 3,  # npm's `opencode.cmd` shim, which a bare name cannot start
    "T/team/tools/work/lane.py": 4,
    "T/team/tools/work/ext_lane.py": 7,  # a venv's packages: Windows `Lib/`, else `lib/python3.x/`; `NO_WINDOW`
    # (0 off Windows) and its 3 calls: a lane started with no console opens no window
    "T/team/tools/work/restart_oc.py": 16,  # the child's detach per OS, tasklist for the gate PIDs, the schtasks example
    "T/team/tools/work/tests/test_flow_restart_oc.py": 11,  # both detach paths, pythonw, schtasks, tasklist, faked
    "T/team/tools/work/alive.py": 2,               # a system's `os` list, matched against sys.platform
    "T/team/tools/work/guards_owed.py": 1,         # `*.sh` among the code globs it greps
    "T/team/tools/work/python_stub.py": 3,         # the Windows store stub it watches for, by name
    "T/team/tools/work/watchdog.py": 2,            # CREATE_NO_WINDOW by getattr (0 off Windows): no console flash
    "T/team/tools/work/tests/test_guards_owed.py": 2,  # a fake `python`: a .cmd file on Windows, a script elsewhere
    "T/team/tools/work/mine.py": 1,                # a session path on a Windows drive, cut like a POSIX one
    "T/team/tools/work/tests/test_mine.py": 7,     # those Windows paths and a PowerShell command, as sessions hold them
    "T/team/dot-opencode/plugins/relpath-guard.js": 1,  # relpath-guard: a Windows-only trap (.NET reads a relative
    "T/team/tools/work/relpath.mjs": 6,                 # path against the process folder); its matcher and its
    "T/team/tools/work/tests/test_relpath_guard.py": 13,  # 25 cases are Windows paths by nature
    "T/pi/docs/workflow/pi.md": 1,  # the owner's pi try's refused Windows delete (`Set-Location C:\; Remove-Item`),
    # quoted as the case Claude Code's own check refuses
    "T/pi/dot-pi/extensions/jobs.ts": 2,  # the job's python: `python` on Windows (no python3 there), `python3` elsewhere
    "T/pi/dot-pi/extensions/pacer.ts": 1,  # pacer.py's python: `python` on win32, `python3` elsewhere
    "T/always/tools/work/tests/test_pi_extensions.py": 13,  # H1 detached grandchild on win32; H6 Windows Stop-Process and taskkill refusal cases; +4: Finding 10 Windows path backslash escaping test
    "T/pi/dot-pi/extensions/guards.ts": 4,  # H6 killRefusal matches Windows shell wrappers, taskkill, and kill.exe beside POSIX kill
    "S/scripts/tests/test_start_art.py": 2,  # stands in for both modules that drop typed keys, so either OS's branch is run
    "core/README.md": 2,  # `python` for Windows beside `python3`; one step as a line for PowerShell and one for sh
    "core/branch/README.md": 3,  # how long the tests take on each system; what a look at the processes does not see; long paths
    "core/branch/drop.py": 2,  # Windows moves no folder in use: asked first there, elsewhere it just goes
    "core/branch/merge.py": 2,  # Windows' `\` in the names of files; the `%H%n` of git's own format, which only looks like a name of Windows'
    "core/branch/shared.py": 5,  # a junction on Windows, a link elsewhere; names in any letter case; git's long paths; no window on Windows
    "core/branch/start.py": 2,  # a batch's name must be one that Windows can make a folder of
    "core/branch/tests/test_check.py": 2,  # set-up and cases for one system, beside the others'
    "core/branch/tests/test_drop.py": 9,  # set-up and cases for one system, beside the others'
    "core/branch/tests/test_merge.py": 14,  # set-up and cases for one system, beside the others'
    "core/branch/tests/test_start.py": 3,  # set-up and cases for one system, beside the others'
    "core/common.py": 16,  # the one place for the hidden console, the file lock and the retry of Windows, each beside the other systems' way
    "core/deploy/README.md": 2,  # how a timer rests on each system; the Windows store's `python` that only opens the store
    "core/deploy/back.py": 2,  # Windows' limit for a command line, kept to everywhere; a format of git log that reads like `%NAME%`
    "core/deploy/deploy.py": 1,  # the Windows store's `python` that only opens the store
    "core/deploy/remove.py": 2,  # the way out of a stopped merge, as a line for PowerShell and one for sh; only Windows keeps a file that is open
    "core/deploy/tests/test_deploy.py": 16,  # set-up and cases for one system, beside the others'; +2: a scratch home, `USERPROFILE` beside `HOME`
    "core/deploy/tests/test_move.py": 9,  # the printed commands, typed into the shell of each system; `USERPROFILE` beside `HOME`; a file held open, which only Windows refuses to remove
    "core/engine/README.md": 3,  # why the `.cmd` of OpenCode is passed by on Windows; a command to type; +1: the short names of folders there
    "core/engine/opencode.py": 10,  # Windows: the program itself instead of its `.cmd`, which breaks a message; +1: the timer's line where Python's path needs quotes, which PowerShell alone can start; +2: where each system keeps its temp folder
    "core/engine/tests/by_hand.py": 1,  # set-up and cases for one system, beside the others'
    "core/engine/tests/by_hand_own.py": 2,  # the command to type; a home folder has another name on Windows
    "core/engine/tests/scratch.py": 3,  # the names a fetched program may see, and clean-up where a folder in use stays
    "core/engine/tests/update_check.py": 1,  # the command to type, in its own words
    "core/engine/tests/test_common.py": 8,  # set-up and cases for one system, beside the others'
    "core/engine/tests/test_kit.py": 10,  # the error box that only Windows shows; a `git.exe` in the project's folder; the Store's `python`
    "core/engine/tests/test_opencode.py": 16,  # set-up and cases for one system, beside the others'; +2: the temp folder by a junction, a short name and the system's own setting
    "core/find/files.py": 1,  # a link, or a junction on Windows
    "core/find/index.py": 1,  # Windows holds an open database: the next search tries again
    "core/find/tests/test_safe.py": 4,  # set-up and cases for one system, beside the others'
    "core/gate/REFERENCE.md": 1,  # names the three systems it runs on
    "core/gate/cli.py": 3,  # no window on Windows; how each system splits a command
    "core/gate/gate.py": 7,  # names the three systems; the project's own set-up line runs in a shell; `a.cmd` is an argument, no file
    "core/gate/gate_base.py": 1,  # the project's own set-up line runs in a shell
    "core/gate/gate_cancel.py": 3,  # ends a tree of processes: taskkill on Windows, a signal elsewhere
    "core/gate/gate_core.py": 9,  # Windows' way to start, wait for and end processes, beside the other systems'
    "core/gate/gate_end.py": 1,  # Windows' way to start, wait for and end processes, beside the other systems'
    "core/gate/gate_line.py": 1,  # Windows' way to start, wait for and end processes, beside the other systems'
    "core/gate/gate_place.py": 2,  # no window on Windows; a command to say in a chat, with `python3` for the others beside it
    "core/gate/gate_queue.py": 1,  # Windows does not let go of a file in use
    "core/gate/gate_ship.py": 2,  # how each system splits a command; a batch file of Windows would read the words as commands
    "core/gate/gate_slots.py": 5,  # junctions, long paths and read-only files of Windows; the project's own check runs in a shell
    "core/gate/lock.py": 6,  # Windows renames, and asks after a process, in another way than the others
    "core/gate/tests/no_ssh.py": 7,  # the shells and paths through which a test could reach another machine
    "core/gate/tests/test_cli.py": 5,  # set-up and cases for one system, beside the others'; +1: a line that Windows can lose when two programs append to one file
    "core/gate/tests/test_gate.py": 2,  # set-up and cases for one system, beside the others'
    "core/gate/tests/test_gate_queue.py": 1,  # set-up and cases for one system, beside the others'
    "core/gate/tests/test_lock.py": 3,  # set-up and cases for one system, beside the others'
    "core/gate/tests/test_no_ssh.py": 1,  # the shells and paths through which a test could reach another machine
    "core/guard/README.md": 12,  # names what a guard cannot read, PowerShell's too
    "core/guard/git_argv.mjs": 53,  # the guards read commands of every shell: sh, PowerShell and cmd
    "core/guard/git_guard.mjs": 1,  # the guards read commands of every shell: sh, PowerShell and cmd
    "core/guard/after-cut.js": 1,  # `python` or `python3`, whichever this system has
    "core/guard/tests/test_after_cut.py": 1,  # the same choice, for the program that a made-up project names
    "core/guard/key-wall.js": 16,  # a key's ways out of a shell: PowerShell, cmd, the registry, a disk's other names
    "core/guard/tests/test_key_wall.py": 37,  # made-up keys and logins in every shell's words
    "core/guard/lane.mjs": 2,  # paths and branch names in any letter case, as Windows has them
    "core/guard/level.py": 2,  # paths and branch names in any letter case, as Windows has them
    "core/guard/main_hook.mjs": 6,  # paths and branch names in any letter case, as Windows has them; what its git's shell does to `<ref>:<path>`
    "core/guard/model-there.js": 1,  # `python` or `python3` in the command it names
    "core/guard/nested_rules.mjs": 1,  # paths and branch names in any letter case, as Windows has them
    "core/guard/outside.mjs": 26,  # the guards read commands of every shell: sh, PowerShell and cmd
    "core/guard/relpath-guard.js": 1,  # the guard is for a trap of .NET on Windows only
    "core/guard/relpath.mjs": 6,  # the guard is for a trap of .NET on Windows only
    "core/guard/root.mjs": 1,  # paths and branch names in any letter case, as Windows has them
    "core/guard/tests/test_git_argv.py": 59,  # the commands a guard refuses or lets through, in every shell's words
    "core/guard/tests/test_git_guard.py": 61,  # the commands a guard refuses or lets through, in every shell's words
    "core/guard/tests/test_level.py": 4,  # the commands a guard refuses or lets through, in every shell's words
    "core/guard/tests/test_outside.py": 171,  # the commands a guard refuses or lets through, in every shell's words
    "core/guard/tests/test_own_lane.py": 10,  # the commands a guard refuses or lets through, in every shell's words
    "core/guard/tests/test_pack_refs.py": 2,  # the commands a guard refuses or lets through, in every shell's words
    "core/guard/tests/test_relpath_guard.py": 13,  # the commands a guard refuses or lets through, in every shell's words
    "core/kit.py": 4,  # one comment on what `python -I` leaves out; the error box that only Windows shows; a `git.exe` in the project's folder
    "core/roles/briefs/reviewer.md": 2,  # how to take a linked folder away, for sh and for PowerShell
    "core/roles/briefs/shared.md": 1,  # says `python3` for macOS and Linux beside it
    "core/roles/owner.py": 3,  # is there a person at the console: Windows calls `nul` a terminal
    "core/roles/spawn.py": 1,  # Windows finds `a` for `A`
    "core/roles/tests/test_owner.py": 2,  # set-up and cases for one system, beside the others'
    "core/roles/tests/test_roles.py": 1,  # set-up and cases for one system, beside the others'
    "core/selftest.py": 14,  # the scratch home under both its names; why the Python of the tests stands first; how a stand-in for a program is made there
    "core/tests/project.py": 1,  # set-up and cases for one system, beside the others'
    "core/tick/limit.py": 1,  # a comment: why a file that a hanging program still holds is no fault there
    "core/tick/tests/test_real.py": 2,  # set-up and cases for one system, beside the others'
    "core/view/README.md": 2,  # one command as it is typed on Windows
    "core/view/menu.py": 2,  # the keys of a Windows console; other systems' come another way
    "core/view/session_note.py": 2,  # a note's file name must be one that Windows takes
    "core/view/tests/busy_day.py": 1,  # set-up and cases for one system, beside the others'
    "core/view/tests/shop.py": 1,  # set-up and cases for one system, beside the others'
    "core/view/tests/test_menu.py": 2,  # set-up and cases for one system, beside the others'
    "core/view/tests/test_now.py": 5,  # set-up and cases for one system, beside the others'
    "core/view/tests/test_view.py": 1,  # set-up and cases for one system, beside the others'
    "core/branch/tests/test_ready.py": 7,  # what the owner is told to run, with the name of a shell
    "core/branch/to_try.py": 2,  # the names of shells that a code block may carry, of each system
    "core/branch/gits.py": 5,  # who lives: PowerShell's list of processes on Windows, `ps` elsewhere
    "core/branch/half.py": 7,  # long paths and the length of a command line on Windows; there a rename fails when the place is taken
    "S/scripts/setup_new.py": 2,  # no_break(): a Windows console hands Ctrl+C to children by a switch of its own, elsewhere by the signal
    "S/scripts/tests/test_setup_new.py": 1,  # the Ctrl+C case runs where a signal goes to one process
    "core/guide/daily-use.md": 3,  # the new kit's commands with `python`; each page says `python3` for macOS
    "core/guide/parts/guard.md": 1,  # a command to type when no chat may, and `python3` for macOS beside it
    "core/guide/start-here.md": 2,  # the new kit's commands with `python`; each page says `python3` for macOS
    "core/branch/land.py": 1,  # where a git may work that no list of processes shows
    "core/guard/main_rule.mjs": 1,  # `/c/x` is a drive for a shell on Windows, a folder elsewhere
    "core/walk/tests/by_hand.py": 3,  # the run by hand works on both systems: the windowless start on Windows, where a browser has its profile on each
    "core/walk/tests/test_walk.py": 11,  # both systems are tested: paths and process lists of each, and command lines that must be refused
    "core/walk/walk.py": 4,  # `python -I` in a comment, no window on Windows, a folder name, the folder for temporary files there
    "core/walk/walk_copy.py": 14,  # each has its other system beside it: locks, process times, ending a tree, free ports; and `docker.exe` in a rule
    "core/walk/walk_turn.py": 2,  # why a ticket is deleted twice: Windows keeps a file that is read
    "core/design/rules/01-vercel-web-interface-guidelines.md": 1,  # copied word for word: a colour fix for a list that a browser on Windows draws itself
    "core/design/rules/04-jakub-better-accessibility.md": 1,  # copied word for word: the name of the high contrast mode of Windows
    "core/guard/starts.mjs": 1,  # Python's name on Windows, beside `python3` for the others
    "core/roles/briefs/builder.md": 1,  # two windows of an app, no system
    "core/roles/start.py": 1,  # a date's format, no variable
    "core/guard/bans.mjs": 1,  # the guards read commands of every shell: sh, PowerShell and cmd
    "core/guard/calls.mjs": 12,  # the guards read commands of every shell: sh, PowerShell and cmd
    "core/guard/tests/test_ways.py": 30,  # the commands a guard refuses or lets through, in every shell's words
    "core/app/README.md": 2,  # the shell of each system; `python -I` in a line on the arguments
    "core/app/commands.py": 3,  # no window and ending a whole tree on Windows, a session of its own elsewhere
    "core/app/follow.py": 3,  # Windows' file lock, beside the other systems'
    "core/app/keeper.py": 2,  # the project's own command runs in a shell; Windows keeps a file that is read
    "core/app/place.py": 2,  # no window on Windows; there a file that is read is not replaced
    "core/app/running.py": 2,  # Windows takes 2 seconds to say that nobody listens
    "core/app/tests/test_app.py": 5,  # set-up for one system, beside the others'; Windows deletes no read-only file
    "core/branch/mend.py": 1,  # PowerShell writes a patch in UTF-16
    "core/deploy/older.py": 3,  # git on Windows empties a linked folder: what to do first; the older kit's names of the systems
    "core/deploy/once.py": 5,  # the timers of Windows are read and switched off by `schtasks`, those of the others beside it
    "core/deploy/tests/test_grown.py": 10,  # bans of a grown project in every shell's words, its timers of Windows, and cases for one system beside the others'
    "core/gate/tests/test_ship.py": 3,  # a command with every sign a shell would read, and the batch file that only Windows refuses
    "core/guard/ctx.js": 1,  # Python's name on Windows, beside `python3` for the others
    "core/owed/proof.py": 1,  # no window on Windows
    "core/pictures/README.md": 1,  # the address of a file on Windows, as an example
    "core/pictures/drive.mjs": 1,  # how the browser draws with the graphics card, on Windows and on macOS
    "core/pictures/run.py": 13,  # no window and ending a tree on Windows; the others are `a.cmd`, a name in the program
    "core/pictures/second.py": 1,  # no window on Windows
    "core/preview/README.md": 1,  # how long the tests take on each system
    "core/preview/cli.py": 1,  # Windows keeps a file that is open
    "core/preview/preview.py": 4,  # `python -I` in a comment; no window on Windows, which keeps a log that is open; a date's format, no variable
    "core/preview/tests/test_preview.py": 4,  # set-up for one system, beside the others'
    "core/prove/README.md": 2,  # how each system ends what a test left running
    "core/prove/copies.py": 1,  # Windows lets go of an ended program's files a moment later
    "core/prove/ends.py": 4,  # a job on Windows, a process group elsewhere
    "core/prove/runs.py": 2,  # where a virtual environment has its Python, on each system; why each run has a file of its own
    "core/pulls/tests/made_gh.py": 4,  # the made `gh`: a script there, a small program here
    "core/pulls/tests/test_pulls.py": 3,  # the path of a test without the real `gh`; a batch file is refused
    "core/relate/past.py": 1,  # endings of code files
    "core/relate/store.py": 2,  # no window on Windows, which keeps a store that is open
    "core/relate/tests/test_relate.py": 2,  # Windows keeps a store that is open; a decorator in a sample, no system
    "core/tick/facts.py": 1,  # Windows cannot turn a year after 3000 into seconds
    "core/view/notice.py": 7,  # the notice of Windows, beside that of macOS
    "core/view/pins.py": 1,  # no window on Windows
    "bin/start.py": 6,  # the names of both shims; who has git's lock open: Windows is asked there, /proc or lsof elsewhere
    "machine/README.md": 3,  # + the reply-style copy line for pwsh; moved
    "machine/agents/coordinator.md": 121,  # the project coordinator's block: both shells' deletes, python.exe; moved
    "machine/command/addons.py": 3,  # the timer's line, for each shell of Windows, for sh elsewhere; a .cmd would lose the quotes; +1: the same line where Python's path needs quotes
    "machine/command/copies.py": 2,  # a Windows junction is a link too; a time format that reads like an OS line
    "machine/command/kit_install.py": 5,  # +4: real_home() reads the profile from the OS (Windows' shell32, else pwd), lesson 677; moved
    "machine/command/oc_cli.py": 8,  # a copy of tools/work/oc_cli.py: the opencode program behind npm's .cmd on Windows, processes per OS; moved
    "machine/command/projects.py": 2,  # shown() quotes a line to paste: for PowerShell on Windows, for sh elsewhere; moved
    "machine/command/row_ledger.py": 4,  # the file lock: msvcrt on Windows, fcntl elsewhere; a copy of tools/work/row_ledger.py
    "machine/command/setup_new.py": 2,  # no_break(): a Windows console hands Ctrl+C to children by a switch of its own, elsewhere by the signal; moved
    "machine/command/start_art.py": 19,  # the start screen per OS: escapes turned on in a Windows console and its mode put back; moved
    "machine/command/tests/test_moved.py": 3,  # the vibecode on PATH that a short file finds: a .cmd on Windows, a sh file elsewhere
    "machine/command/tests/test_setup_new.py": 1,  # the Ctrl+C case runs where a signal goes to one process; moved
    "machine/command/tests/test_start_art.py": 2,  # stands in for both modules that drop typed keys, so either OS's branch is run; moved
    "machine/command/tests/test_vibecode_cli.py": 12,  # +1: the scratch home of the clone's own `kit.py`; the shim name install() writes on this OS; +1: the fake answers either process lister; +2: RealDeploy runs the printed line in PowerShell on Windows, sh elsewhere; +5: two more scratch homes' USERPROFILE, a printed line run in this OS's shell, and what Windows does not remove (git's read-only objects, the folder a process stands in); moved
    "machine/command/vibecode_cli.py": 8,  # install(): a Windows shim is `vibecode.cmd`, a POSIX one is chmod +x; +3: processes() lists them with Get-CimInstance on Windows, else ps; moved
    "machine/pacer.md": 3,  # +1: the limits panel's quota windows; moved
    "machine/plugins/news/index.js": 1,  # Windows: a busy rename is tried again; moved
    "machine/plugins/news/tui.js": 1,  # the clipboard's program per OS; moved
    "machine/plugins/pacer/index.js": 2,  # python on win32, python3 elsewhere; why Windows refuses one of two saves; moved
    "machine/plugins/pacer/oc_cli.py": 8,  # a copy of tools/work/oc_cli.py (test_opencode_min); moved
    "machine/plugins/pacer/pacer.py": 15,  # agy's Windows installer place (LOCALAPPDATA), the macOS keychain, the quota `windows`; moved
    "machine/plugins/pacer/tui-core.js": 1,  # a group's quota `windows`; moved
    "machine/plugins/pacer/tui.js": 1,  # python on win32, python3 elsewhere; moved
    "machine/scripts/metrics/metrics.py": 1,  # names the systems it runs on; moved
    "machine/tests/news/core.test.js": 1,  # a made-up folder, `C:/p`; moved
    "machine/tests/news/server.test.js": 2,  # a made-up folder, `C:/p`; moved
    "machine/tests/pacer/limits_cases.py": 7,  # quota `windows`; moved
    "machine/tests/pacer/plugin.test.mjs": 1,  # a background result's text as OpenCode sends it, no OS in it; moved
    "machine/tests/pacer/tui.test.mjs": 2,  # quota `windows`; moved
    "machine/tui-plugins/ctxpick/README.md": 1,  # its line on paths for `cli.json`, a verbatim copy; moved
    "machine/light/tests/test_light.py": 2,  # a junction where Windows allows no symlink, and its shell for a printed line
    "core/habits/doubt.py": 2,  # file endings of every shell, and the commands of PowerShell and sh that write
    "core/habits/errors.py": 5,  # what a shell of Windows answers, and what to type there
    "core/habits/shell.py": 1,  # the searches of PowerShell, cmd and sh
    "core/habits/tests/test_habits.py": 24,  # made-up chats with the commands of both shells
    "core/habits/waste.py": 1,  # a test runner may end in .exe
    "core/lesson/guards.py": 2,  # why git is asked once, and in portions: Windows' slow start and short command line
    "core/lesson/tests/test_lesson.py": 2,  # a made-up tool named in a call with `python`
    "core/watch/machine.py": 1,  # the program that shows the order on the PATH, for each system
    "core/watch/tests/test_watch.py": 1,  # Windows has one time zone for all programs
    "core/deploy/look.py": 2,  # line ends of `.cmd` and `.bat`, in the file that git reads on each system; the two `\` that JSON writes for each there
    "core/guide/move.md": 3,  # lines that the coordinator of a project pastes; `python` as Windows has it, and `.vibecode\`
    "core/vault/app.py": 5,  # where Obsidian lies and how it is asked and opened, for each system
    "core/vault/keep.py": 2,  # the longest path that Windows takes; no window for git there
    "core/vault/source.py": 1,  # no window for git on Windows
    "core/vault/tests/test_keep.py": 3,  # a file that is open, which only Windows keeps from others
    "core/guard/tests/test_hidden.py": 6,  # shell lines of PowerShell among those that a guard judges
    "core/roles/goal.py": 1,  # how long a command line Windows takes
    "core/roles/tests/test_spawn.py": 1,  # the same length, asked for on Windows
    "core/tick/tests/world.py": 1,  # a comment: why the lanes' time is of 2001 and not of 1970
    "T/always/tools/work/login_files.json": 1,  # its doc names Windows' short file names
    "T/always/tools/work/role_memory.py": 4,  # free memory: each system's own number
    "core/roles/login_files.json": 1,  # its doc names Windows' short file names
    "core/guide/what-changed.md": 1,  # what no brake holds on macOS, for the owner
    "core/guard/program.mjs": 1,  # a comment: when a program that starts another opens a window
    "core/guard/tests/test_windows.py": 6,  # it counts the windows of consoles, which no other system has
    "core/roles/audit.md": 1,  # the command as Windows has it, and `python3` for the others beside it
    "core/restart/README.md": 1,  # a program runs on after its shell was cut: Windows only
    "core/restart/restart.py": 1,  # a file is opened on the screen in each system's way
    "core/restart/tests/second.py": 2,  # `self.exe`, the program it starts: a name of its own, no system's
    "core/restart/tests/test_restart.py": 1,  # `opencode.exe` while an update replaces it
    "core/branch/backup.py": 2,  # the form of a date, `%Y%m%d`, which looks like a variable of the Windows shell
    "core/branch/tests/test_backup.py": 2,  # a home of its own, by the name that each system has for it
    "machine/plugins/now/facts.js": 5,  # each system's own way to show a page or to select a file
    "machine/plugins/now/tui.js": 1,  # python on win32, python3 elsewhere
    "machine/tests/now/tui.test.js": 12,  # what shows a page or a file on each system, all three asked on any of them
    "machine/tests/pacer/core.test.mjs": 2,  # a state file that may not be read, tried where the system can forbid the read alone
    "core/branch/tests/test_asked.py": 1,  # a comment: an address there has other slashes
    "core/guard/push.mjs": 1,  # python on win32, python3 elsewhere
    "machine/command/tests/test_start.py": 4,  # the case of a project with its own python.exe beside it: only Windows starts that
    "core/engine/tests/test_timer.py": 3,  # the timer's line runs in the shell of the computer: PowerShell on Windows; +1: there in each other one that OpenCode's settings may name
    "core/branch/tests/test_core_change.py": 1,  # a short name of Windows, as text alone: no file is opened
    "core/prove/tests/test_prove.py": 2,  # why a held file matters, as text alone
    "core/tests/test_hidden.py": 1,  # the push line that a refusal prints, run as the owner would paste it
    "core/tests/test_selftest.py": 8,  # below normal priority: asked for and looked at on Windows alone; a name that every program needs there
    "core/watch/tests/test_strangers.py": 3,  # git is found another way there, so that the owner's own `gh` beside it is not
    "core/guard/tests/test_settings_back.py": 5,  # a linked folder is a junction on Windows, a link elsewhere; a file that another program holds, made in each system's way
}


def tracked(root: Path = REPO) -> list[str]:
    # -z: names as they are; without it git quotes a non-ASCII name ("caf\303\251.md"), which no file has
    done = subprocess.run(["git", "-C", str(root), "ls-files", "-z"], capture_output=True, text=True, encoding="utf-8")
    if done.returncode:
        raise unittest.SkipTest("not a git checkout: the scan reads the tracked files")
    return [f for f in done.stdout.split("\0") if f]


def root_copy(root: Path = REPO) -> set[str]:
    """The kit's own deploy at its top (`docs/ARCHITECTURE.md` "Layout"): the owned files its record lists, held equal
    to `templates/` by test_self_deploy.py, so the templates' counts stand for them."""
    record = root / "tools" / "work" / "kit.json"
    if not record.is_file():
        return set()
    owned = json.loads((root / "skills" / "vibecode" / "setups.json").read_text(encoding="utf-8"))["classes"]["owned"]
    files = json.loads(record.read_text(encoding="utf-8"))["files"]
    return {f for f in files if any(f == o or (o.endswith("/") and f.startswith(o)) for o in owned)}


def short(path: str) -> str:
    for long, s in SHORT:
        if path.startswith(long):
            return s + path[len(long):]
    return path


def scan() -> dict[str, list[int]]:
    """Each tracked file's hit line numbers by its table name, this file and the root copy left out."""
    me = Path(__file__).resolve().relative_to(REPO).as_posix()
    found, copy = {}, root_copy()
    for rel in tracked():
        if rel == me or rel in copy:
            continue
        try:
            text = (REPO / rel).read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        hits = [i for i, line in enumerate(text.splitlines(), 1) if HIT.search(line)]
        if hits:
            found[short(rel)] = hits
    return found


ROW = re.compile(r'^    "(?P<f>[^"]+)": (?P<n>\d+),')
UPDATE = "python3 -X utf8 scripts/tests/test_portable.py --update"


def update(found: dict, path: Path = Path(__file__)) -> list[str]:
    """`--update`: `ALLOWED` in `path` set to `found`, so the lines and their count land in one commit. A moved count
    keeps its comment (extend it with the new lines' reason), a new file's row goes last with its line numbers, a row at
    0 goes. The moved rows, one line each."""
    text = path.read_text(encoding="utf-8")
    start = text.index("ALLOWED = {\n")
    end = text.index("\n}\n", start)
    left, rows, changed = dict(found), [], []
    for line in text[start:end].split("\n"):
        m = ROW.match(line)
        if m:
            was, now = int(m["n"]), len(left.pop(m["f"], []))
            if now == 0:
                changed.append(f"{m['f']}: {was} -> 0, row gone: check the comment lines around it")
                continue
            if now != was:
                changed.append(f"{m['f']}: {was} -> {now}")
                line = line[:m.start("n")] + str(now) + line[m.end("n"):]
        rows.append(line)
    for f, hits in sorted(left.items()):
        rows.append(f'    "{f}": {len(hits)},  # lines {", ".join(map(str, hits[:12]))}')
        changed.append(f"{f}: 0 -> {len(hits)}, new row: say in its comment why the lines stay")
    path.write_text(text[:start] + "\n".join(rows) + text[end:], encoding="utf-8", newline="")  # LF on every OS
    return changed


class Scan(unittest.TestCase):
    maxDiff = None

    def test_each_file_holds_only_its_listed_os_lines(self):
        found = scan()
        wrong = [f"{f}: {len(found.get(f, []))} hit lines, the table says {ALLOWED.get(f, 0)}"
                 + (f" (lines {', '.join(map(str, found[f][:12]))})" if f not in ALLOWED else "")
                 for f in sorted(set(found) | set(ALLOWED)) if len(found.get(f, [])) != ALLOWED.get(f, 0)]
        self.assertEqual(wrong, [], "a new OS-only line: make it portable, or list it in the same commit with "
                                    f"`{UPDATE}` (a new file: after `git add`); a count that fell: the same command "
                                    "lowers `ALLOWED`")

    def test_update_sets_only_the_counts_that_moved(self):
        with tempfile.TemporaryDirectory() as tmp:
            table = Path(tmp, "t.py")
            table.write_text('X = 1\nALLOWED = {\n    "a.md": 2,  # why a\n    # why b\n    "b.py": 1,\n'
                             '    "c.py": 4,\n}\n', encoding="utf-8")
            changed = update({"a.md": [3, 5, 9], "c.py": [1, 2, 3, 4], "n.py": [7, 12]}, table)
            self.assertEqual(table.read_bytes().decode("utf-8"), 'X = 1\nALLOWED = {\n    "a.md": 3,  # why a\n'
                             '    # why b\n    "c.py": 4,\n    "n.py": 2,  # lines 7, 12\n}\n')  # bytes: LF stays LF
        self.assertEqual(changed, ["a.md: 2 -> 3", "b.py: 1 -> 0, row gone: check the comment lines around it",
                                   "n.py: 0 -> 2, new row: say in its comment why the lines stay"])

    def test_no_shell_script_is_tracked(self):
        self.assertEqual([f for f in tracked() if f.startswith("skills/vibecode/") and f.endswith((".ps1", ".sh"))], [])


def entry_tools() -> list[str]:
    """The kit's tools a person or a session runs: a `__main__` line, or a module no other tool imports."""
    files = [f for f in tracked() if f.startswith("skills/vibecode/") and f.endswith(".py") and "/tests/" not in f]
    trees = {f: ast.parse((REPO / f).read_text(encoding="utf-8")) for f in files}
    imported = set()
    for tree in trees.values():
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
    return [f for f in files if "__main__" in (REPO / f).read_text(encoding="utf-8") or Path(f).stem not in imported]


class Floor(unittest.TestCase):
    """Python 3.10 is the floor: an older python3 (macOS's own is 3.9) gets one line and exit 2, not a traceback."""

    def test_each_entry_tool_checks_the_version_before_any_other_import(self):
        late = []
        for rel in entry_tools():
            text = (REPO / rel).read_text(encoding="utf-8")
            try:
                ast.parse(text, feature_version=(3, 9))  # the guard runs only if 3.9 can parse the file
            except SyntaxError as e:
                late.append(f"{short(rel)}:{e.lineno}: 3.9 cannot parse it")
                continue
            imports = [n for n in ast.parse(text).body if isinstance(n, (ast.Import, ast.ImportFrom))
                       and not (isinstance(n, ast.ImportFrom) and n.module == "__future__")]
            guard = text.find("if sys.version_info < (3, 10):")
            first = imports[1].lineno if len(imports) > 1 else 10 ** 6
            if guard < 0 or text[:guard].count("\n") + 1 > first:
                late.append(f"{short(rel)}: no version guard before its imports")
        self.assertEqual(late, [])


if __name__ == "__main__":
    if sys.argv[1:] == ["--update"]:
        print("\n".join(update(scan())) or "ALLOWED already matches the scan")
    else:
        unittest.main()
