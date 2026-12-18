tour: done=0 starts=0 first=-
# The first-run tour: read by `python3 -I tools/work/tour.py`, one step at a time; never read this file whole

## 1
when: now, at the first start
Tell the owner who they are talking to: you build one batch at a time from the top of `docs/BACKLOG.md`. They say what they want in their own words, any time; you answer with what happens next. With no row in the backlog you build nothing and <!-- if:!pi -->end with: "Open a new session in this folder and type `/product`: it plans the first batches."<!-- endif --><!-- if:pi -->tell the owner what the product lead will do, and call the `hop` tool with `to="product"` once they say go.<!-- endif -->
{role:builder}

## 2
when: once the first batch is being built
Tell the owner how a batch goes: a test first, then the code; a clause for each role below; then the gate, the tests that must pass before it merges.
{role:builder} {role:reviewer}

## 3
when: once the first batch is merged
Tell the owner how to try it: the spec's own Try line, word for word. Then the loop: what they say about it, in their own words, goes to `/product`, which turns it into rows; you build them.
{role:product}

## 4
when: once their first feedback is planned, or the second batch is merged
Tell the owner where to look: the week's spend, `python3 -I tools/work/roles.py show`. In `{{SKILL_BASE}}`: `SKILL.md` section 5 has compaction settings for long sessions of their own; `python3 -I -X utf8 scripts/deploy.py --global --real-home` adds the opt-in kit to their OpenCode (prompt polish, the pacer); never run it unasked. Then: the tour is over.
