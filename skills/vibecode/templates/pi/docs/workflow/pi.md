# pi as the work tool

`deploy.py --env pi` sets a project up for the Pi coding agent (`pi`, npm `@earendil-works/pi-coding-agent`): every OpenCode file as before, plus `.pi/`. Start: `pi "/coordinator"` (or `/product`) in the project's folder. pi loads `.pi/` only for a trusted project: answer its trust prompt once, or start with `--approve`.

## Where each OpenCode file is in pi

| OpenCode | pi | How |
|---|---|---|
| `AGENTS.md` | `AGENTS.md` | the same file; pi loads it from the working folder and its parents |
| `docs/AGENTS.md`, `docs/workflow/AGENTS.md`, `tools/AGENTS.md` | the same files | pi loads no nested one: `.pi/extensions/nested-rules.ts` appends each to the first `read`, `ls`, `find` or `grep` under its folder |
| `.opencode/AGENTS.md` | `.pi/AGENTS.md` | rules for `.pi/`, loaded the same way |
| `.opencode/agents/<role>.md` | its body in `.pi/prompts/<command>.md` of each command the role lists | pi has no agent files: `/<command>` puts the role's whole body into the session |
| `.opencode/commands/<name>.md` | `.pi/prompts/<name>.md` | head cut to `description`; the role's body, then the command's text; `$ARGUMENTS` is pi's too |
| an agent's or command's `model:` | `.pi/settings.json` (the startup model); `.pi/extensions/role-model.ts` | a typed `/<command>` switches to its role's `model:` (`#variant` → thinking level) |
| the `claude-agent` provider (Claude Code's login) | `.pi/extensions/claude-sub.ts`, provider `claude-agent` | below, "Claude through the subscription" |
| the `subagent` tool, background, its answer posted back | `.pi/extensions/subagent.ts` | `pi --mode json -p --session-id <id>` per child, on its role's model and `/<role>` template, `PI_ROLE` set; returns at once, the answer arrives as a `subagent-result` message; `session_id` continues a child |
| `.opencode/plugins/git-guard.js`, `spawn-gate.js`, `relpath-guard.js` | `.pi/extensions/guards.ts` | loads those same plugin files and runs their hook on pi's `tool_call` and on Claude Code's tools (claude-sub's PreToolUse hook); the owner's own `/builder` chat is OpenCode's `build` agent to them (it commits a merge's ROADMAP on `main`), a builder child the lane `builder` |
| `.opencode/plugins/ctx-guard.js` | `.pi/extensions/guards.ts` | pi's own context count past the role's `budget.retire`: every call refused with a `ctx: RETIRE:` line |
| the watchdog's children, the role budgets' spend (OpenCode's database) | `<main tree>/.work/pi-children/<id>.json` | subagent.ts writes each child (parent, role, busy, outcome); `coord-watch.py` reads it for a pi seat's quiet, stopped and owes alarms, `role_data.week_spend` prices each one's pi session file (`tools/work/pi_sessions.py`) |
| the watchdog's message into the coordinator's session | `.pi/extensions/inbox.ts` | a pi coordinator seat touches `<main tree>/.work/pi-inbox/.seat` every 30 s; `watchdog.py` then drops its message there as a file, which inbox.ts sends into the chat |
| the background jobs' automations (`tools/jobs/jobs.py sync --apply`) | `.pi/extensions/jobs.ts` | while a session is the coordinator's, each `tools/jobs/jobs.json` job runs as `jobs.py run <name>` on its `every`, one at a time, stamped in `<main tree>/.work/pi-jobs/<name>`; an ALERT reaches the chat through `.work/pi-inbox/`. On a pi seat `jobs.py sync --apply` deletes this project's automations and makes none |
| OpenCode's view of a child session | `/children [id]` (`.pi/extensions/subagent.ts`) | the newest 8 children with their last 3 steps; an id: that child's last 15, read from its pi session file |
| the owner opening a new session for another role | the `hop` tool (`.pi/extensions/role-model.ts`) | the same chat goes on as `/<role>` once the turn settles; a role the coordinator hopped to hops back to `/coordinator` when its pass ends, so the owner's chat stays the coordinator's; a reply holding its command's end line (`PLANNED ...`) with no hop back gets `/coordinator` from the extension (`passEnd`), and so does a builder's cleanly ended run, with its last line (`roundEnd`; a retire stop goes on as the builder) |
| a session past its `budget.retire` handing over to a fresh one | in the owner's chat: compaction (`role-model.ts` `compactDue`); in a child: the same `RETIRE` refusal (`guards.ts`) | a turn that hits the retire gets `ctx: COMPACT: ...` (end the turn, never "start a fresh session"); once it settles past the next role's retire, or past half of it on a hop, the chat compacts and goes on as that role (`/<role> Go on ...`, or the hop's line) |
| the owner's reply rules (`.opencode/owner-profile.md`) | `.pi/APPEND_SYSTEM.md` | `owner_profile.py sync` writes it (gitignored) unless pi's agent folder's `AGENTS.md` or `APPEND_SYSTEM.md` holds them |
| a lane's `DONE <id>` checked against the lane brief | `.pi/extensions/subagent.ts` (`doneMiss`) | a builder's `DONE <id>` with no `GATE <sha>` line or no `<main tree>/.work/<id>/report.md` comes back with a `NOT DONE by the lane brief: ...` line, its record's outcome `not done by the brief` |
| `.opencode/plugins/core-keep.js` | `.pi/extensions/core-keep.ts` | after a compaction, one message: core, checkpoint, live state |
| `.opencode/plugins/nested-rules.js` | `.pi/extensions/nested-rules.ts` | above; on claude-sub, Claude Code's own `Read`, `Grep` and `Glob` get the same files through claude-sub's PostToolUse hook |
| `.opencode/plugins/alive-alarm.js` | `.pi/extensions/alive-alarm.ts` | the same `tools/work/alive.mjs` lines, appended to the owner's typed line (not a `/command`, not in a child); a pi seat's restart line (`alive.mjs` `PI_RESTART`, `131d7f8`) names the coordinator's pi chat |
| the machine-wide pacer plugin's global hold, mode notices and `/pacer` (`<opencode config>/plugins/pacer/`) | `.pi/extensions/pacer.ts` | the same `$PACER_DATA` `toggles.json` and `state.json`: with `global` on and the mode HOLD or LIMITED, the owner's line is not sent (`now: ...` or `/now ...` sends it; `/pacer` stays open), `subagent` is refused and any other tool call ends the turn (Claude Code's too, through claude-sub's PreToolUse hook); a `pace` slot here (`/pacer on`) is never held; while pacing is on it runs `pacer.py status` when `state.json` is over 5 min old; never in a child |
| seat handover (`.work/seat-handover.md`) | `.pi/prompts/coordinator.md` | env-neutral in `templates/{team,solo}/dot-opencode/commands/coordinator.md:6`, carried into `.pi/prompts/coordinator.md` by `tools/work/roles_pi.py` (no separate `HANDOVER` there) |

`roles.py gen` writes `.pi/prompts/` and `settings.json`'s model keys (tools/work/roles_pi.py); `roles.py check` fails on a missing or stale one. pi's role in a session: `$PI_ROLE` (a subagent child), else the last `/<role>` typed (role-model.ts keeps it as a `role-seat` entry).

## Claude through the subscription

`claude-sub.ts` drives the installed `claude` CLI over its stream-json wire (the Claude Agent SDK's wire); it handles no API key or token. What makes Claude Code good on Claude stays Claude Code's:

| Part | What pi sends |
|---|---|
| System prompt | none of pi's: Claude Code's own preset and cache breakpoints; pi's `--append-system-prompt` text, plus what extensions add for it (`globalThis.__piSystemAppend`: role-model.ts's hop rule) → `--append-system-prompt`; the `AGENTS.md` files pi loaded and pi's skills list → a `<system-reminder>` in the session's first user message. An extension's `before_agent_start` `systemPrompt` alone never reaches Claude |
| Tools | Claude Code's own `Read`, `Edit`, `Write`, `Bash`, `PowerShell`, `Grep`, `Glob`, `WebFetch`, `WebSearch`, `ToolSearch` run inside the CLI (pi's `read`, `bash`, `edit`, `write`, `grep`, `find`, `ls` are not offered); pi's other tools (`subagent`, ...) as MCP server `pi` (`mcp__pi__<name>`); every other tool off (`OFF` in claude-sub.ts, `--disallowedTools`): `Task`, `Agent` (subagents are pi's), `AskUserQuestion` (no one answers in `-p`), and the ones no guard covers that act outside the project: crons, worktrees, remote triggers, pushes, other projects, workflows, skills; and plan mode, whose approval no one gives in `-p`. A tool a later `claude` adds is on until `OFF` names it: check its init's `tools` after an update |
| Thinking | pi's `medium` or `off`: Claude Code's per-model default; `minimal`/`low` → `--effort low`, `high`, `xhigh`, `max` the same |
| Session | one `claude` per pi session; its id derives from pi's, so a reopened pi session resumes it (`--resume`, `290feb0`, `claude-sub.ts:239-253`; `vibecode` reopens pi with `-c` via `scripts/vibecode_cli.py:171` `resume_cmd`); after a compaction or `/tree`, a fresh one with pi's history as text |

Models: `claude-agent/<id>`, `<id>` an OpenCode alias of `provider.claude-agent.models` in the owner's `opencode.jsonc` (`opus-lane` → `opus`), else Claude Code's own (`opus`, `sonnet`, `haiku`, `fable`, a full id). Claude Code's tool calls show in pi's chat as `⏺ Name(…)` lines.

Claude Code's own checks hold too: it reads a delete's path before the command runs and cannot expand a variable, so `Set-Location C:\; Remove-Item -Recurse $d` is refused as a delete of `C:\`, and the whole command, output and all, never runs (the owner's pi try, 2026-12-18). Delete by `-LiteralPath` with a literal or a path under the folder you are in, never after a `Set-Location` to a drive root.

## Same task, two seats

`python3 -I -X utf8 tools/work/seat_measure.py <claude-session-id> <pi-session-id>` prints, per session: prompts, model calls, tool calls, tool errors, cache-read share. A pi seat on `claude-agent` leaves a Claude Code transcript too (`~/.claude/projects/*/<id>.jsonl`): measure both.

## What pi cannot do: run those parts in OpenCode

| OpenCode piece | In pi | Why |
|---|---|---|
| `permission:` lines of an agent file | none | pi asks for no permission per tool |
| the watchdog's READY, shell, context and idle checks on pi children | none | `ready.py`, `role_ctx.py` and `idle_watch.py` read OpenCode's database |
| the tools that read sessions from OpenCode's database: `cost.py`, `digest.py`, `doubt.py`, `friction.py`, `keepwarm.py`, `reads.py`, `role-telemetry.py`, `session-audit.py`, `cold.py`, `compaction_proof.py`, `coord-audit.py`, `coord-beat.py`'s session lines, `flow.py sessions`, `mine.py` | none: they see no pi session | pi keeps no database; its sessions are `~/.pi/agent/sessions/` files, read so far only by `pi_sessions.py` (the watchdog's child alarms, the role budgets' spend) |
| the pacer's batching (`/pacer batch ...`) | none | a held wake-up is a `subagent-result` message or an inbox file sent into the chat, and pi has no hook that holds one and sends it later |

Lanes may run in pi (`subagent`), OpenCode or Claude Code: `tools/work` and `.work/` are the same files for every tool.

## Closing the window

pi has no server: each `pi` process is one session, and closing its window ends it (a turn in flight stops). The session file stays under `~/.pi/agent/sessions/`:

| To | Run in the project's folder |
|---|---|
| reopen the last session here | `pi -c` |
| pick one | `pi -r` |
| reopen one by id | `pi --session-id <id>` |
| run a lane that outlives the window | `python3 -I -X utf8 tools/work/claude_lane.py start <id> <dir> <prompt-file> --env pi`: a detached `pi -p --session-id <id>` (no child of the window), its output in `.work/lanes/<id>.log`; open it later with `pi --session-id <id>` |

Lanes started by OpenCode run in its service and outlive any window, pi's too.
