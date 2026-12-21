# The alive alarm and the session tools

The coordinator's: what tells you a background job stopped, and the no-model tools that read the sessions when a question needs numbers. Read this when an alarm fires or the owner asks what a run cost.

<!-- if:ops_watch -->## 1. The alive alarm (no model)

The alive alarm (`.opencode/plugins/alive-alarm.js`, its logic `tools/work/alive.mjs`) appends `ALERT critical off: <name>` to a top-level session's prompt when `.work/watch/alive/<name>` (a beat, touched by each run) is missing or older than its limit, again every 2 h while it lasts: each job of `tools/jobs/jobs.json` this checkout runs (its interval + max(60 min, a quarter of it)), and with `tools/work/critical.json` (`{"systems": [{"name", "max_min", "restart", "os"?}]}`) each system's `max_min`. A job with no beat yet is off only once its limit has passed since the alarm's first look (`.work/watch/alive-since`).

<!-- endif -->## 2. The session tools (no model, read-only)

| Question | Tool |
|---|---|
| What did each role cost, and how did it work? | `python3 -I -X utf8 tools/work/cost.py --since 3d`: per role, sessions, steps, cached read per step, helper calls; at most 15 lines |
| What went wrong in one retired session? | `python3 -I -X utf8 tools/work/session-audit.py <name>=<id>`: its `SMELLS:` line; `--peek` for a running one |
| How do the last busy days compare? | `python3 -I -X utf8 tools/work/digest.py` (`/digest`): spend, output, tools, spawns, gates, reviews and mistakes, a column per day |

**Every finding ends as a fix at its source:** its tool or boundary, or the one brief line where it belongs.
