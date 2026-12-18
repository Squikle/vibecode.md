#!/bin/sh
# Claude Code's hook command (.claude/settings.json; Claude Code runs it in a POSIX shell, Git Bash on Windows):
# tools/work/claude_hook.py, run by the python .opencode/plugins/spawn-gate.js picks: SPAWN_GATE_PYTHON, else
# `python` on Windows (a python.org install has no `python3`; the Store's `python3` is a stub), else `python3`.
# No such python: one `skip (no python: <name>)` line in the main tree's .work/telemetry/spawn-gate.log, and the
# call goes through (exit 0), as spawn-gate.js does.
here=${0%[/\\]*}  # no `dirname`: Git's sh.exe outside Git Bash has no /usr/bin on PATH
here=$(cd "$here" && pwd) || exit 0
case "${OS:-}:$(uname -s 2>/dev/null)" in
  Windows_NT:* | *:MINGW* | *:MSYS* | *:CYGWIN*) py=${SPAWN_GATE_PYTHON:-python} ;;
  *) py=${SPAWN_GATE_PYTHON:-python3} ;;
esac
if command -v "$py" >/dev/null 2>&1; then
  exec "$py" -I -X utf8 "$here/claude_hook.py" "$@"
fi
root=$(cd "$here/../.." && pwd)
main=$root
common=$(git -C "$root" rev-parse --path-format=absolute --git-common-dir 2>/dev/null) && main=$(dirname "$common")
mkdir -p "$main/.work/telemetry" 2>/dev/null
echo "$(date '+%Y-%m-%d %H:%M') - claude ${1:-?} skip (no python: $py)" >>"$main/.work/telemetry/spawn-gate.log" 2>/dev/null
exit 0
