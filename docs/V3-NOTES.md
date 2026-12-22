# Notes for v3 from one project's first week

Ideas from running the kit (beta.31) as a team coordinator for seven days on one project. Each says what happened, what to change, and how to tell it works. Checked against `feat/multi-repo-and-compact-fixes` (`478fe77`): none is solved in full there. Three have a start: 7 (`news_pins.py` flags some stale pins), 8 (`## Project traps`) and 9 (the dry run already marks files `SAME` or `EDITED`).

**The pattern behind most of them:** the kit is good at proving that a batch is correct and weak at noticing that the batches no longer move the goal. Every review that week was per batch. The first review of the whole project against what its stakeholders had asked for found problems that no batch review was placed to see.

| # | Idea | Size (a guess) | Why now |
|---|---|---|---|
| 1 | `git-guard` stops reading quoted text as commands | small | refuses harmless reads today |
| 2 | Every claim says `run`, `read` or `assumed` | small | code reading was logged as "solved" |
| 3 | A goal line in the heartbeat | small | about 1 session start in 8 touched the product |
| 4 | `/reality-check`: a whole-project review | medium | found what the batch reviews could not |
| 5 | A held blocker expires | small | bad news waited on nobody's decision |
| 6 | A failed login is not "no access" | small | pointed at a request nobody had shown was needed |
| 7 | Pins that close themselves | medium | at least 3 of 15 open pins were already done |
| 8 | A lighter compaction | medium | the same rules arrive twice |
| 9 | An upgrade that sorts local edits | medium | a customised project cannot see what to drop |

**Do first:** 1, 2 and 3. If v3 is nearly closed, take 1 only: it is a bug, the others are features.

## 1. `git-guard` reads quoted text as commands

- **Seen:** four read-only commands refused in one session. The word after `git` inside a quoted search text was taken for a subcommand, and once a `git log` with a date format was taken for an alias.
- **To reproduce** (all three are still refused by the guard at `478fe77`):
  - `grep -n "git given a new name" -r .opencode/plugins`
  - `git grep -n "not a git command" HEAD -- tools`
  - `git log --format="%h %ad %s" --date=format:"%m-%d %H:%M" -5; echo "--- a..b"`
- **Change:** judge only words in command position. Quoted text counts only where a shell will run it: `sh -c`, `eval`, `$(...)`, backticks.
- **Works when:** these three pass, and the same words inside `sh -c "..."` are still refused.

## 2. Every claim says how it is known

- **Seen:** three audits read an engine's code and the coordinator logged the result as "solved". Nothing had been compiled or run. A later review had to correct about 30 statements across notes, reports and the log, many of them this same step from "the code appears to" to "it does".
- **Change:** reviewer, architect and helper replies mark each main claim `run` (someone ran it, with the output's path), `read` (from code or a document) or `assumed`. `reply.py` warns when "fixed", "solved", "works" or "matches" stands in a claim marked `read` or `assumed`. The coordinator copies the mark into its log and its reply.
- **Works when:** a code-only audit cannot reach the owner as "solved".
- **Keep it a warning.** Another gate would be worked around.

## 3. A goal line in the heartbeat

- **Seen:** of 236 session starts in a week, 12% were product work, 38% the project's own tooling, 31% plans and notes, 19% messages. No single start looked wrong. Nobody saw the sum until someone counted.
- **Change:** each spawn carries one word, `Serves: product | tooling | docs | messages`. The heartbeat prints the last 7 days' split, and one more line: the goal's first open question and how many days it has gone without new evidence.
- **Works when:** the owner can see the drift in one line on day 2.
- **Limit:** starts are not hours. It is a prompt to look, not a target.

## 4. `/reality-check`: the whole project against what was asked

- **Seen:** one fresh session on the strongest model, with up to three cheap readers that summarise and do not judge, found that the main question had never been tested, that a planned test could not exercise the product, and that the dated plan lacked a needed step. It cost about $5 for the judge.
- **Change:** a command, by hand or offered before a date is promised. Its input is the stakeholders' own words, not the project's summaries. Its output is `Ask | Who | Real state | Evidence`, then what is proven, read and assumed, then what to stop doing.
- **Two rules it needs:** it may say "stop", and the coordinator checks its main findings at the source before relaying them (one finding was wrong).
- **How it differs from `/catchup`:** that one sorts the current state. This one asks whether the work answers the question.

## 5. A held blocker expires

- **Seen:** a stakeholder was asked to agree to a plan in a message that left out a blocker known for three days. After he agreed, the coordinator planned to hold every update for two more days to send one complete message; a review stopped that.
- **Change:** a hold on news that affects someone else's decision needs the owner's yes and an hour it ends, kept in one small file under `.work/` that the heartbeat reads. A draft that asks a person to agree to something lists its known problems, or says there are none.
- **Works when:** the heartbeat shows each held item with its end time.

## 6. A failed login is not "no access"

- **Seen:** a 401 from a rejected login was logged as proof of missing access to a repository, with a request to its owner as the next step. The login itself had failed, so it proved nothing.
- **Change:** an access check reports one of `works`, `login failed`, `denied`, `not found`. Only `denied`, after the same login has opened something else on that host, supports asking for access.

## 7. Pins that close themselves

- **Seen:** 15 open pins at one compaction. At least three were already done: a clone, an access request, a merge.
- **Change:** a pin may carry a read-only check, for example `closes when: git ls-remote <url> <branch>`. The heartbeat runs the checks and closes what is met. A pin with no check that is older than 3 days is offered once: keep, change or drop.

## 8. A lighter compaction

- **Seen:** the coordinator's core reached the model twice after a compaction, once in the agent's own prompt and once in the summary. The checkpoint, about 30 KB and half of it rules, came whole beside it.
- **Change:** leave the core out of the summary when the agent file already holds it. Copy only `## State` and `## Project traps`, and point to `## Rules`.
- **Check first:** that a session started without the agent file still gets the core.

## 9. An upgrade that sorts local edits

- **Seen:** a project's own changes to kit files came to a 130 KB diff. Many were early versions of what the kit now ships.
- **Change:** `deploy.py upgrade` without `--apply` sorts each edited file: now in the kit (safe to drop), still needed, or changed on both sides (merge by hand, with both hunks).
- **Works when:** the owner answers only for the third group.

## Not wanted

- **No more permanent gates from single incidents.** The lean branch removed many of those. Everything above except 1 is a line of output or a warning.
- **No new register** to replace the lessons file.
