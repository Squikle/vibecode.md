tour: done=0 starts=0 first=-
# The first-run tour: read by `python3 -I tools/work/tour.py`, one step at a time; never read this file whole

## 1
when: now, at the first start
<!-- if:ops_watch -->First run `python3 -I -X utf8 tools/jobs/jobs.py sync --apply` (the background jobs). <!-- endif -->Tell the owner who they are talking to: you, their one entry point. They say what they want in their own words, any time; you route it to the session that does it and answer with what happens next. With no row in `docs/BACKLOG.md` you start no executor and <!-- if:!pi -->end with: "Open a new session in this folder and type `/product`: it plans the first batches."<!-- endif --><!-- if:pi -->tell the owner what the product lead will do, and call the `hop` tool with `to="product"` once they say go.<!-- endif -->
{role:coordinator}

## 2
when: once the first plan is in `docs/BACKLOG.md`
Tell the owner who made the plan, a clause for each role below, and what starts now: you start executors from the top of the backlog, each in its own worktree.
{role:product} {role:architect} {role:plan-review}

## 3
when: once the first batch is running
Tell the owner who works on a batch, a clause for each role below as each one starts, and what the gate is: the tests that must pass before anything merges.
{role:builder} {role:reviewer} {role:integrator}

## 4
when: once the first batch is merged
Tell the owner how to try it: the spec's own Try line, word for word. Then the loop: what they say about it, in their own words, comes to you; you route it, it becomes rows, executors build them.
{role:product}

## 5
when: once their first feedback is routed, or the second batch is merged
Tell the owner where to look: the diagrams, `docs/workflow/workflow.html`; the week's spend, `python3 -I tools/work/roles.py show`. In `{{SKILL_BASE}}`: `SKILL.md` section 5 has compaction settings for long sessions of their own; `python3 -I -X utf8 scripts/deploy.py --global --real-home` adds the opt-in kit to their OpenCode (prompt polish, the pacer); never run it unasked. Then: the tour is over.
