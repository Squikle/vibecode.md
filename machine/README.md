# machine: what works for your whole computer

`command/` is the `vibecode` command itself, with its start picture and its updater. The rest are extras for your own
OpenCode, never copied into a project:

    vibecode addons                    each one: installed or not, which version, what it does
    vibecode addons install <name>     puts it there, or renews it; your changes are never overwritten
    vibecode addons remove <name>      moves it aside

An installed extra is renewed by `vibecode update`: all of it, or nothing when you changed a file of it, which is then
named. `tests/` and `command/tests/` stay here.

All at once, as before: `python3 -I -X utf8 deploy.py --global [--force] --real-home` (without `--real-home` it refuses your account's own config folder)
installs them into your OpenCode config folder (`$XDG_CONFIG_HOME/opencode`, else `~/.config/opencode`; the same path
on Windows and macOS, from your home folder). It copies only what is missing (`--force`: overwrites the kit's own
files, a copy of yours is kept in `.vibecode-before/`), prints what to add to your configs, and **never edits `opencode.jsonc` or `cli.json`**.

| Part | Goes to | Kind | What it saves |
|---|---|---|---|
| `agents/coordinator.md` | `agents/coordinator.md` | a primary agent, in the agent list (Tab) in every folder; no model line (your default model) | a coordinator in any folder: on the first message it finds where it is (a project of new vibecode, where it hands over to that project's own coordinator; one of the older kit; the top of a repository with `.vibecode/<part>/` folders, where OpenCode loads none of a part's files, so it gives the restart line into the part; nothing), sets the older kit up itself by the skill `vibecode` when nothing is there and they want something built, reads the project's `AGENTS.md` and coordinator brief unasked, then acts on that message (no brief: a plain coordinator); a project's own `.opencode/agents/coordinator.md` replaces it; `default_agent` is never set |
| `plugins/prompt-polish/` | `plugins/prompt-polish/` | server plugin + TUI part (`/polish` pop-up), one folder, no `cli.json` line | misread prompts: a cheap model fixes typos and translates before the main model reads it |
| `tui-plugins/ctxpick/` | `tui-plugins/ctxpick/` (outside `plugins/`) | TUI plugin, listed in `cli.json` | context re-read every turn after a compaction |
| `opencode.snippet.jsonc` | printed, you merge it | config | compaction at ~70% of a per-model `limit.input`, a small kept tail, lane aliases |
| `plugins/pacer/` | `plugins/pacer/` | server plugin + TUI part (`/pacer`), one folder, no `cli.json` line | model calls: wake-ups in a busy session wait and go out as one call; usage paced against the plan's limits |
| `plugins/news/` | `plugins/news/` | server plugin + TUI part (`/todo`), one folder, no `cli.json` line | your attention: what waits on you is a list with a footer count, not something to dig out of a long chat; 0 model tokens |
| `plugins/now/` | `plugins/now/` | TUI plugin (a pop-up; its command is `NAME` at the top of `tui.js`), no `cli.json` line | your question "what is going on": a pop-up shows what waits on you (a question with its link and its answers as one block, then this project's open `/todo` pins), the newest links you were given (pages from before your last 5 messages are only counted; a web address stands there when it is on this computer or with an owner that the project's git remotes name, any other is a source and only counted), which chats work, wait for a run of their own or are quiet, and jobs that wait with their reason; read from OpenCode while it is open and from the kit's `now.json`, which it has written anew in a project made on this computer; Enter opens the chat, page or link; its last rows show what `kit tally cost --since 7d`, `kit words` and `kit status` say; 0 model tokens |
| `reply-style.md` | never copied: you copy it as `AGENTS.md` (below) | your global rules for every session but those of new vibecode | replies you must dig through: the answer on line 1, `Next:` last, plain words, `Off your words:`, `UNVERIFIED`, 📌 pins |
| `scripts/metrics/` | `scripts/metrics/` | a script for a no-model shell automation | usage questions answered from a chart page, not by an agent's reads; 0 model tokens |

## prompt-polish

- Runs once per prompt (`session.hook("prompt")`): fixes typos and grammar, translates to English, flags a real
  self-contradiction as a question for the main model. Short English prompts, slash commands, command templates,
  structured text and subagent prompts are left alone; any error or timeout lets your text through untouched.
- **Set it up first:** `POLISH_MODEL` (your cheapest cloud model) and `ONLY_PROVIDERS` (the providers whose sessions
  it may polish) at the top of `index.js`. A session on any other provider, local models included, is never sent.
- One message as typed: start it with `!!`. Off for good: `ENABLED = false`, or `"-prompt-polish"` in `"plugins"`.
- **`/polish`** opens a pop-up with two toggles, **both on by default** (Enter flips the row, Esc closes):
  - **polish**: the hook runs at all. Off = every prompt reaches the model exactly as typed, 0 polish calls.
  - **show**: after a polished prompt, a toast shows your message as corrected, removed words struck through
    (no edit count). The transcript already shows the corrected text: the TUI swaps your typed copy for the
    stored message. **0 tokens:** it only reads `metadata.promptPolish.original` from the message the TUI holds.
  - **show my last prompt**: the full colour diff (removed red and struck, added green) plus any
    `[prompt-check, auto]` note.
- Also `/polish on|off`, `/polish show on|off`, `/polish status`; `/polish-show` is an alias. The state lives in
  `~/.local/share/prompt-polish/settings.json` (`$PROMPT_POLISH_DATA` overrides; no file = both on), and `index.js`
  reads it per prompt. Colours inside the transcript message itself are not possible: the TUI draws a user
  message as one plain text with no plugin hook. Errors go to `tui.log` there and never stop the polisher.
- One folder: `tui.js`, `polish-core.js`, `diff.jsx` load from beside `index.js`, so no `cli.json` line.
  Restart the TUI after deploying. Tests stay in the kit (`tests/prompt-polish/`); `deploy.py --global` never copies them.

## ctxpick

upstream: https://github.com/Squikle/ctxpick (994c991); update by recopying

- Vendored as is (MIT, its `LICENSE` and author line unchanged): `tui.ts`, `src/`, `bin/`, `package.json`,
  `README.md`. Its own README has the keys and the CLI.
- After a compaction, `/ctxpick` lists the summary's sections, the kept tail and big outputs with token estimates;
  you tick what stays and it writes a trimmed **new** session (the original is never changed).
- A TUI plugin: add its folder to `"plugins"` in `cli.json` (deploy prints the line), then **restart the TUI**.
  The CLI in `bin/` needs **node >= 23.6** (it runs `.ts` directly).

## pacer

- How it works: [pacer.md](pacer.md).
- Every toggle is off until `/pacer` (a pop-up). Batching holds wake-ups for one `period` (from the first arrival by
  default, or from the last reply) and flushes them as one turn; `/now <prompt>` skips the wait. Pacing advises a lane cap.
  The plan's usage is read every 5 min, also while all of it is off, with your own Claude login and no model.
- One folder: the server part (`index.js`, `pacer.py`) and the TUI part (`tui.js`, `tui-core.js`, `footer.jsx`,
  `limits.jsx`, `rpc.js`) load from beside each other, so no `cli.json` line. Restart OpenCode, then the TUI. Needs python3.
- macOS, measured once (2026-11-30, macOS 26.0.1): with no `~/.claude/.credentials.json`, `pacer.py` `token()` reads
  the login keychain from the GUI session; over ssh the keychain refuses (`security` rc 36), so no token there.
- Off Windows, UNVERIFIED (no test runs it): a wake-up's detached `opencode run` (`send()`).
- Tests stay in the kit (`tests/pacer/`, with a test-only `node_modules` stub); `deploy.py --global` never copies them.

## todo (news)

- **The marker.** The coordinator (any top-level session) writes one line per item in its reply text, no tool call:
  `📌 [<tag>] <kind>: <short text>`, kind = `blocks`, `waits on you` (alias `waits`), `bug` or `news`; tag =
  `[a-z0-9][a-z0-9._-]{0,39}`. The same tag again updates the item, never duplicates it. A marker inside a code
  fence or inline code is not an item. `📌 [<tag>] done` closes it: a walked wait is checked by "walk", an FYI
  from its own session by "ai". Child sessions are ignored.
- **Open** = blocks + waits on you (the counts, the footer, the walk). Bugs and news are FYI rows grouped under them.
- **`/todo`** opens the pop-up: the pins only, by urgency (🔴 blocks, 🟠 waits on you, 🟡 bug, 🟢 news; red first,
  newest first inside a colour), then one collapsed **▸ Archive (N)** row (pins closed in the last 14 days; Enter
  expands it). Click or Enter closes a pin (in the Archive: reopens it) and moves to the next one; **ctrl+o** opens the item's session; **← / →** slide a long row's text, Home goes back.
- **The walk:** ctrl+s puts one prompt into the session you are in: "walk me through"
  the open waits. That press is the plugin's only send; everything else just reads and writes its files.
- Sidebar: the top 5 waits and one `FYI: N bugs, M news (/todo)` line. Footer: ` N /todo` (`📌 FYI` when
  only FYI is left), a left click opens `/todo`. A toast per new item.
- **Data, one store for every CLI:** `~/.local/share/news` (`$NEWS_DATA` overrides): `items.json` and `dones.json`
  (written by the server part, or `pins.js capture`), `checks.json` (written through `pins.js`), `walk.json` (the TUI
  part), `tui.log`. A pin closed in one CLI is closed in all.
- **`pins.js`** = the store + its CLI for the CLIs with no OpenCode plugin: `node pins.js [--json] [--archive]` (the
  same view: `news-core.js` `pinsView`), `close <tag> [--by <cli>]`, `reopen <tag>`, `capture --session <id> [--dir
  <path>] [--by <cli>]` (one reply on stdin: its 📌 lines become pins, its done lines close its bugs + news). Read-only toward
  OpenCode; fails open (errors are logged, never thrown).
- One folder: `index.js`, `news-core.js`, `pins.js`, `tui.js`, `panel.jsx`. Restart OpenCode, then the TUI. Tests stay in the
  kit (`node --test "tests/news/*.test.*"`: a quoted pattern, as Node 22 takes no folder).

## metrics

- `metrics.py` is stdlib-only Python that never calls a model and always
  exits 0 (one line per run in its data folder's `metrics.log`).
- **What it keeps** (append-only JSONL, one file per host, so several machines' files merge when read; in
  `$METRICS_DATA`, else `$XDG_DATA_HOME/metrics`, else `~/.local/share/metrics`):
  - each new pacer usage sample (5h, week, per-model weekly %, the mode);
  - per hour, model and role (top-level or child) token sums from OpenCode's database, read-only;
  - active child sessions per hour;
  - with `--work <project>/.work`, one row per gate verdict.
- **The page:** `--page <file.md>` rewrites a chart page each run: the limits, the week against an even line, tokens by
  role, model and cost mix, the week % per 100 M weighted units, merges (`--repo <checkout>`) and gates per day. It
  also shows what the week has left per day to its reset. With `--window-pct <N>` (what one 5-hour window costs of
  the week, measured on your plan), it flags a week left under one window a day. The charts are Obsidian "Charts"
  code blocks, so a vault note (`.work/vault/Metrics.md`) is the natural place.
- `--provider <id>` (repeatable) counts only those providers, such as your paid one and not a local model.
- **Run it from a no-model shell automation every 10 minutes**, never from an agent: `vibecode addons install metrics`
  makes that one, for the whole computer (its page: `metrics.md` in the data folder), and `vibecode addons` says when it
  last ran. With a project's gates and merges in it, make your own:

  ```
  python3 -I -X utf8 <config folder>/scripts/metrics/metrics.py --work <project>/.work --repo <project> --page <project>/.work/vault/Metrics.md
  ```

- **Never have an agent read the metrics data or the page.** They are for your eyes; an agent reading them pays
  tokens for numbers the pacer's one-line status already gives it.
- Tests stay in the kit: `python3 -I -X utf8 -m unittest discover -s tests/metrics`.

## reply-style

`reply-style.md` is a global `AGENTS.md`: how every session replies to you, in any project but one of new vibecode, whose chats do not read it. It is a deployed project's
`docs/workflow/owner-profile.md` without its 2 fallback lines (`test_owner_profile.py` holds them equal). A project
loads that profile by itself on a machine whose global rules lack it (`tools/work/owner_profile.py sync`, run by
`deploy.py`, `deploy.py upgrade --apply` and the coordinator's start). `--global` never copies
it, and nothing writes over an `AGENTS.md` you have. With none in your OpenCode config folder, copy it there (from
the kit's folder):

**Windows** (pwsh): `$d = "$HOME/.config/opencode/AGENTS.md"; if (-not (Test-Path $d)) { Copy-Item machine/reply-style.md $d }`

**macOS** (zsh): `d=~/.config/opencode/AGENTS.md; [ -e "$d" ] || cp machine/reply-style.md "$d"`

With one there already: paste the sections you want into it. It speaks as "me" (you); edit it to your taste. A
project's `AGENTS.md` adds to it: its writing rules (`docs/workflow/writing.md`) and each brief's reply shape.

## The snippet

`opencode.snippet.jsonc`: `compaction {auto, buffer "30%", keep.tokens 4000}` and `limit.input` per model alias, the
`M_*` names as placeholders for your models. The numbers and why are in its comments.
