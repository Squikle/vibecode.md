---
description: vibecode.md's numbers - spend, output, per agent-hour, tools, spawns, gates, reviews, builders, mistakes, throughput - the last busy days side by side
---
Run `python3 -I -X utf8 tools/work/digest.py` from the repository's folder. The default compares the last 4 busy days (5 or more merges; `--busy`, `--days`), a column each; when the focus below names a span or windows, pass them (`--since 12h --vs 2d`, or `--windows v1.0.0,v1.1.0` for tags, or dates `2026-12-01,2026-12-03`). Change nothing.

Answer in this shape, every number copied from the script's output (no number of your own, no estimate):
1. One bold verdict line: better, worse or mixed, and the biggest mover with its two numbers. A column is never better or worse by `merges/day` alone: read `lines merged/day` beside it. Speed (`merges/day`, `lines merged/day`) is never better on its own: more agents at once fake it and cost more, so read it beside `## Per agent-hour` (`concurrency`, `merges / agent-hour`, `lines merged / agent-hour`, `$ / agent-hour`); a column faster per day but not per agent-hour is mixed at best. When `merges / agent-hour at WAIT_S` changes direction across its values (30 / 90 / 300 / 600 s), merges / agent-hour gives no direction: say so, and never call a column better or worse by it.
2. Wins ✅: at most 4 bullets, each a row that improved, before → after.
3. Regressions ⚠️: at most 4 bullets, each a row that got worse, before → after.
4. The script's tables, as printed, with their `caveat:` lines; with a focus, the focus's sections first.
5. Last line: `Next:` one concrete step that the worst regression points at.

Focus (optional; empty means all sections): $ARGUMENTS
