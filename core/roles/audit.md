---
description: "/audit security: do the walls still hold? First a free check, then a closer look if you want it"
---
The owner typed `/audit $ARGUMENTS`. Only `security` is built. Another word, or none: say so in one line, and stop.

1. **The free table, no model:** `python -I -X utf8 tools/kit/engine/tests/update_check.py` (`python3` on macOS and Linux), in
   the project's `.vibecode`, in the foreground, time limit 15 minutes. It tries this vibecode's guards on the installed
   OpenCode, in a second one with a made-up home. Exit 0: all hold. 1: its last lines name what broke. 2: it was not
   tried; say why, write nothing, stop.
2. **Its page:** `.work/security/opencode-<version>-vibecode-<commit>.md`: the version that the table names, and the first 7
   letters of `from` in `tools/kit/manifest.json`. Line 1: `holds: the free table`, or `stop: <what broke>`. Below it the day
   and the table's lines. While its verdict is not `holds`, `Now.md` says so.
   Never write in `Now.md` yourself.
3. **Tell the owner** what came out, in one line. Then ask, with the tool `question` if you have it: "Shall `security` look
   closer? <its model>, 10 minutes or more, about 1 dollar", `Run it (Recommended)` or `Not now`. The model is the line `model:` of
   `.vibecode/.opencode/agents/security.md`; time and price are an estimate. No answer is a no.
4. **Only on their yes:** you are `security`: look yourself. You are not: start it with the tool `subagent`, the page's path, both
   versions and `Result: <that page>`. It writes its verdict over line 1 and keeps the table's lines. After a `stop` of the
   table line 1 stays `stop`.
