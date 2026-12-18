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
| an agent's or command's `model:` | `.pi/settings.json` `defaultProvider`, `defaultModel`, `defaultThinkingLevel` | the coordinator's model (else the product lead's), one for the whole session |
| `.opencode/plugins/core-keep.js` | `.pi/extensions/core-keep.ts` | after a compaction, one message: core, checkpoint, live state |
| `.opencode/plugins/nested-rules.js` | `.pi/extensions/nested-rules.ts` | above |

`roles.py gen` writes `.pi/prompts/` and `settings.json`'s model keys (tools/work/roles_pi.py); `roles.py check` fails on a missing or stale one.

## What pi cannot do: run those parts in OpenCode

| OpenCode piece | In pi | Why |
|---|---|---|
| the owner's reply rules: OpenCode's global `AGENTS.md`, or its fallback `.opencode/owner-profile.md` (`tools/work/owner_profile.py`) | not loaded: copy them into `~/.pi/agent/AGENTS.md` once per machine | pi loads `~/.pi/agent/AGENTS.md`, the project's `AGENTS.md` and its parents' only; `owner_profile.py` writes for OpenCode only |
| subagents: `/ask`, `/builder`, plan reviewers, lanes | none: a subagent role's command turns the pi session itself into that role | pi has no subagent tool (its README: it "skips features like sub-agents") |
| `.opencode/plugins/spawn-gate.js` | none | nothing to gate without a spawn |
| a model per role | one model per session (`settings.json`, or `pi --model <provider>/<id>`) | pi has no per-agent or per-prompt model |
| `.opencode/plugins/git-guard.js`, `relpath-guard.js`, `ctx-guard.js` | none; the coordinator's git denies hold only in OpenCode | not ported: a pi `tool_call` handler can block a `bash` call, unwritten |
| `.opencode/plugins/alive-alarm.js` | none | not ported |
| `permission:` lines of an agent file | none | pi asks for no permission per tool |
| the watchdog's delivery into a running session | not measured | the watchdog posts to OpenCode's server; pi's `--mode rpc` takes a prompt on stdin, a running TUI no outside call |

So a lane runs in OpenCode, Claude Code or a detached pi (`claude_lane.py --env pi`, "Closing the window") while the coordinator sits in pi: `tools/work` and `.work/` are the same files for every tool.

## Closing the window

pi has no server: each `pi` process is one session, and closing its window ends it (a turn in flight stops). The session file stays under `~/.pi/agent/sessions/`:

| To | Run in the project's folder |
|---|---|
| reopen the last session here | `pi -c` |
| pick one | `pi -r` |
| reopen one by id | `pi --session-id <id>` |
| run a lane that outlives the window | `python3 -I -X utf8 tools/work/claude_lane.py start <id> <dir> <prompt-file> --env pi`: a detached `pi -p --session-id <id>` (no child of the window), its output in `.work/lanes/<id>.log`; open it later with `pi --session-id <id>` |

Lanes started by OpenCode run in its service and outlive any window, pi's too.
