---
name: vibecode
description: Set up a project folder, new or with code already, for agent-built development; `/vibecode lite` writes one hidden card and no docs, and grows into the full kit later (coordinator as entry point and owner of the order, product lead with pre-groomers, architect, plan reviewer, librarian, executors, reviewers, integrator; a no-model knowledge map; parallel tests with locks; optional second machine). Only when the user runs /vibecode or names the skill.
metadata:
  opencode/autoinvoke: false
---

# vibecode: deploy the multi-agent build workflow into this folder

The user made an empty (or young) folder, opened opencode there and ran `/vibecode [idea]`; or ran it in a folder with code, or as `/vibecode lite [words]` in any folder (section 8: one hidden card, no docs). You interview them briefly, deploy the workflow's docs, briefs and scripts with one script, and hand them the first prompts. **You do not plan the product and you write no product code:** the product lead's session does that, started from your prompt.

Keep your own context small: never read the files under `templates/`; `scripts/deploy.py` copies and fills them. Paths below are relative to this skill's base directory (`skill://vibecode`, given when it loads; on disk `~/.config/opencode/skills/vibecode`).

## 1. The folder

- Target = the session's working directory. List it (top level only). The arguments' first word is `lite`: section 8. A card is there (`.opencode/skills/this-project/SKILL.md`): section 8, "Attached already". Empty, or only a README/notes: go on.
- It holds code or docs already: say what you see in one line and ask (question tool): **Lite**: one hidden card, no docs, grows later (Recommended) · **The full kit** around it. Lite: section 8. The full kit: `deploy.py` never overwrites a file; it lists what it skipped, and a ⚠️ line where the project's own `AGENTS.md` or `CLAUDE.md` stops a set of rules from loading: say it in your answer.

## 2. The idea

- Growing a lite card (section 8): skip this section; `deploy.py` takes the project's name and the idea from the card (leave `PROJECT` and `IDEA` out of the answers). The card's "What it is" is empty: ask as below.
- The command's arguments are the idea. If they are empty, ask in plain text: **"What are we building? 2 to 5 sentences: what it does, for whom, why it's worth it."** Then stop and wait.
- Don't refine the idea here; the product lead interviews them properly.

## 3. The interview: ONE question-tool call, two plain questions

Put the recommended option first with "(Recommended)". Keep each option to one line. Ask nothing else here: the setup comes from a table (section 5's end), not from more questions, and no question names another machine: that is the opt-in Remote feature (section 5's pick).

| Header | Question | Options |
|---|---|---|
| Paying | How is model use paid? | **Subscription with a usage cap** · **Pay per token** · **Local models too** (cheap reads go local) |
| Pace | How much do you want built in a week? | **A few small changes** · **Several features** · **A feature a day or more** |

## 4. Probe this machine (one shell call, short output)

- **This machine:** OS, CPU cores, RAM, GPU (`nvidia-smi --query-gpu=name,memory.total --format=csv,noheader` if present), the versions of `git`, `docker`, `node`, and Python by `python3 -c "import sys; print(sys.version_info[:2])"` (run it, never look the name up: a stub counts as missing). Note what is missing; don't install anything. **Python decides before any deploy:** under `(3, 10)`, say "needs Python 3.10 or later, found <version>: install it as `python3`"; no answer, say README's Install step for `python3`. Either way deploy nothing until it answers 3.10 or later.
- **Executor count** (an executor: a builder session in its own copy): start from the picked setup's. Lower it to cores/4 on the busiest machine, and to 3 under a usage cap. One line of reasoning in the answers file.
- **What steers role sessions here**, in the same call: `python3 -I -X utf8 <skill base>/templates/always/tools/work/machine_check.py check --root <target>` (it only reads): a machine-wide rules file that steers role sessions (a precedence claim, no subagents, memory first, code-index tools), a global agent named like a kit role, missing compaction settings, a PATH `opencode` of another major line than this session's server (every one on PATH named). Change nothing here: the deploy prints it again, and section 7 says what to do.

## 5. Models and effort

Look up the exact model IDs and variants available to them (opencode: the `models` tool, or `opencode models` in the shell; prefer their current provider first). Never invent an ID. Pick three tiers: **top** (largest current), **mid**, **small**. Then fill each `M_*` key by its tier and effort: `python3 -I -X utf8 <skill base>/scripts/advise.py keys` prints them with the why (from `setups.json`; the product lead and the reviewer are top in every setup: what to build and why are the expensive mistakes, and a weak reviewer waves things through).

**A premium model above top** (priced over the top model; measured on real sessions it cost ~1.6x the top model, not its 2x list price, because cached reads cost the same): offer it only for the product lead and the architect's gate and sweeps, the two roles whose mistakes get built, reviewed and merged; every spawn on it needs the owner's word (the coordinator asks). Otherwise use top there too.

Write the IDs as `provider/model#variant` (opencode's format for agents, commands and `opencode run -m`). Under a usage cap keep it at most 3 executors and say that every machine shares one cap; after the cap's reset the owner types `continue` and the coordinator resumes each session from its progress file.

**The pick: one table, one question-tool call.** Choose the size class from the idea and the Pace answer (`setups.json` "sizes": small, medium, large). Run `python3 -I -X utf8 <skill base>/scripts/advise.py <size> <cap|tokens|local> --top <id> --mid <id> --small <id>`. Show its three setups in one table: Setup · What you get · What it risks · Rough $ a week · Speed (last). Copy every $ and `price unknown` from its lines, never a figure of your own; under a subscription add its "list-price equivalent" line. Reword `gets` and `risks` plainly; a kit word (executor, lane, gate, reviewer) gets at most 6 words of explanation. Then ask: the recommended setup (Recommended) · the cheaper one · the one with more checks or hands · **Lite** (section 8; never offered when growing one). Every reason names what is checked and what it costs before how fast. Invent no setup: one they want changed (another executor count, tests) goes into the answers as section 6 says.

**Optional features: a second question in that same call** (multiple picks), the flags of README's "Template flags" table that are off unless picked: **None** (Recommended) · **Remote**: a second machine over SSH for test runs and builder lanes · **Vault**: the docs and logs as an Obsidian vault · **Knowledge map**: what relates to a spec or file, ranked, no model · **CI farm**: gate parts on other hosts, nightly runs, autodeploy · **Ops watch** (team and fleet): background jobs and the alive alarm. Each pack picked sets its answer true (`VAULT`, `KMAP`, `CI_FARM`, `OPS_WATCH`); `WIN_COMPAT` is on by itself on Windows (README, Template flags). Lite picked: drop this answer. An answers file that holds `"REMOTE": true` already (a run of `/vibecode` again): Remote stays on, ask nothing about it; one that answered "Not now" before reads as off. An unattended set-up (scripted answers): Remote off, no answer needed.

**Remote picked (only then):**
- One more question-tool call: its ssh host alias, the repo path there, its OS (options: macOS · Linux · Windows).
- Probe it: `ssh -o ConnectTimeout=8 <host> "uname -a; (nproc || sysctl -n hw.ncpu); (free -g | head -2 || sysctl -n hw.memsize); git --version; docker --version; node --version; python3 -c 'import sys; print(sys.version_info[:2])'"`. Unreachable: say so, keep `remote` on, and mark it "not verified" in `docs/MACHINES.md`.
- Its answers: `"REMOTE": true` and `REMOTE_HOST`, `REMOTE_PATH`, `REMOTE_OS`, `REMOTE_MACHINE` (one line from the probe); the executor count of section 4 counts its cores too.

**Compaction (not in the first reply: the first-run tour's last step names it; say it when they ask about long sessions or cost; never edit their opencode config unasked).** Role sessions retire instead of compacting (the product lead and the architect at ~140k, before the ~150k their model alias compacts at: measured, a 250k retire line never fired and those sessions compacted 5-34 times), but a long lane compacts, and early is cheaper:
- **A lane-only alias per model** in the provider's `models`: `"<model>-lane": { "modelID": "<model>", "limit": { "context": <its window>, "input": 171500 } }`. Auto-compaction fires at `input` minus `compaction.buffer`, so with `"buffer": "30%"` that is ~120k. The coordinator spawns executors, reviewers and integrators on `<provider>/<model>-lane#<variant>`; the owner's own sessions keep the plain model.
- **`"compaction": { "auto": true, "buffer": "30%", "keep": { "tokens": 4000 } }`.** opencode counts the kept tail at chars/4, Claude's tokenizer runs ~2.4 chars/token and the cut snaps back to the last user message: `keep` 6000 kept 13-18k real tokens; 4000 keeps ~7k.
- Measured by replaying one long coordinator session: auto-compaction at ~70k with `keep` 4000 cut its lifetime cache reads by 38% against compacting by hand at ~120k. **The trade-off:** earlier compaction summarizes more often, so detail is lost sooner. Default to ~120k for long lanes and the coordinator; ~70k only where a session is cheap or short-lived (small-model chats). The vibecode repo's `OPTIMIZATIONS.md` has the numbers.

## 6. Deploy

1. Write the answers to `.work/vibecode-answers.json` in the target (create `.work/`):
   ```json
   {"PROJECT": "<folder name or their name for it>", "OWNER": "<their name if known, else 'the owner'>", "IDEA": "<their words>",
    "DATE": "<today>", "SETUP": "<the picked setup>", "USAGE": "cap|tokens|local",
    "LOCAL_MACHINE": "<one line from the probe>", "LOCAL_OS": "windows|macos|linux",
    "REMOTE": false, "REMOTE_HOST": "", "REMOTE_PATH": "", "REMOTE_OS": "", "REMOTE_MACHINE": "",
    "VAULT": false, "KMAP": false, "CI_FARM": false, "OPS_WATCH": false,
    "M_PRODUCT": "", "M_COORD": "", "M_EXEC": "", "M_EXEC_HARD": "", "M_REVIEW": "", "M_REVIEW_DELTA": "<the mid model>", "M_INTEG": "", "M_HELPER": "", "M_BUILDER": "",
    "M_PREGROOM": "", "M_ARCH": "", "M_ARCH_QUICK": "", "M_PLANREV": "", "M_DOCS": "",
    "EXISTING": false, "GATE_TYPES": "", "GATE_UNIT": "",
    "NOTES": "<executor count reasoning, missing tools>"}
   ```
   **A folder with code already in it** (a source folder, a manifest such as `package.json`, `pyproject.toml`, `go.mod`,
   `Cargo.toml` or a `Makefile`; a README, a LICENSE or documents alone are a new project): set `"EXISTING": true`.
   `GATE_UNIT` is the command its tests run with and `GATE_TYPES` its lint, type or build check, from its README, CI
   file or manifest: a `Makefile`'s `test` and `check` targets; node the `test` script and `npx tsc --noEmit`; go
   `go test ./...` and `go vet ./...`; rust `cargo test` and `cargo check`; Python `pytest` or `python3 -m unittest`, and
   `python3 -m compileall -q .` when it has no check. Then the gate runs them from the first batch, and the backlog
   starts with no `bootstrap`; one left empty makes batch 1 `gate`. No `EXISTING` key: `deploy.py` guesses the same way.
   **A new project whose idea names its language** (a Python CLI, a node app): set `GATE_UNIT` and `GATE_TYPES` by
   the same list, so no gate of the first batch ends ERROR on an empty part (the owner's pi try 2026-12-18); none named:
   leave both empty, and `bootstrap` sets them.
   `SETUP` fills `SCALE`, `EXECUTORS`, `REVIEWERS` and `TESTS` and writes its roles' modes and weekly caps into `tools/work/roles.json`; write one of the four keys only to change it (`EXECUTORS` lowered by section 4).
2. Run `python3 -I -X utf8 <skill base>/scripts/deploy.py <target> <target>/.work/vibecode-answers.json`. It prints the created and skipped files, this machine's check (`machine:` lines, section 7), then the prompts.
3. `deploy.py` ran `git init -b main` in a folder that was in no repository (its `git:` line; the tools want `main`, and a git with no `init.defaultBranch` makes `master`). If that line says it failed, run it by hand. It also commits the kit setup (its `first commit:` line: everything in a repository it made, or only the kit files in an existing repository without touching dirty owner files, nor a kit file such as `.gitignore` that held their uncommitted edits, which the line names; none in a subfolder of a repository, which the line says); if that line says it failed, commit the kit files with the message `Set up the vibecode workflow.` by hand. Never add a remote and never push: that's their call. With the vault pack only (`--with vault` or `"VAULT": true`; off by default, and then there is no `tools/vault/`: skip this): `deploy.py`'s `vault hook:` line says it installed the docs vault's hooks in a repository; where it did not, run `python3 -I tools/vault/hook.py install` in it. What the vault is: `vault.md`.
4. Team and fleet with the ops-watch pack (`deploy.py`'s `background jobs:` line), after step 3, in a repository `deploy.py` made or one that was there: run `python3 -I -X utf8 tools/jobs/jobs.py sync --apply` in the target, with OpenCode's service running. It makes the background jobs' automations and runs each once; without it every session's prompt gets `ALERT critical off: <job>, no beat yet`. If it refuses, say so in your answer: the coordinator's first-run tour runs it at its first start.

## 7. Answer them: at most 12 lines

- What was set up: the setup, its sessions in one line, the folder.
- What a week should cost: `advise.py`'s cap line for the pick (and its typical line); the spend so far is `python3 -I tools/work/roles.py show`, a hard stop at the caps `roles.py budget block`.
- Missing tools from the probe, and anything not verified, as ⚠️ lines; each `WARN machine:` line of the deploy too.
- A rules file to scope (the deploy's `ask the owner first` line): one question-tool call, scope it (Recommended) · leave it. Only on their yes run that line's `scope --yes` command: it copies each file beside it, then appends a block under which a role session follows the project and a direct chat keeps every rule; it never writes a work tool's file and narrows no security, credential or policy rule. Left as is, each role agent's body still says this project's rules win.
- Last, the hand-off sentence, the same at every hop. Team or fleet: "Open a new session in `<target>` and type `/coordinator`: it routes you to the product lead first, who plans the first work." Solo: "Open a new session in `<target>` and type `/product`: it interviews you and plans the first work."
- Then stop: this session builds nothing, offers no build and answers any "go on" with the same sentence (`deploy.py`'s last line, `HAND-OFF`): the work starts in the new session.
- Nothing else: the sessions, their models and the prompts are in `docs/PROMPTS.md`; the rest comes one step at a time from the first-run tour (`.work/first-run.md`, read by `tools/work/tour.py`) at the end of the sessions' own replies.

## 8. Lite: one hidden card, no docs

Lite writes one file, `.opencode/skills/this-project/SKILL.md` ("the card"): OpenCode lists its description (under 100 tokens) to every session whose agent may use skills, which loads it when it works here. Nothing at the root, no `docs/`, no `.work/`, no `.gitignore` line, no new repository, no file that was there changed. `deploy.py` writes it; never write the card's first version yourself.

1. **Python** as section 4's first bullet; nothing else of sections 3 to 5. A full deploy is here (`docs/BACKLOG.md`, or an `AGENTS.md` whose first line ends ": rules for every AI session"): say so, stop.
2. **One question-tool call, two questions** (an answer already in the arguments, such as `lite, I look myself, in git, save`, is taken and not asked):
   - How do I learn this project? **I look myself** (Recommended where it holds code) · **You describe it** · **I read the files you name**.
   - Where does its card live? **In git**: committed alone (Recommended where the repository has no remote) · **This machine only**: a line in git's exclude file, `git status` stays clean (Recommended where it has a remote). No repository: skip the question; none is made.
3. **Looking** is bounded: the top-level listing, the README, a root `AGENTS.md` or `CLAUDE.md`, the manifests (`package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod` and the like) and the CI file: at most 15 files and 40 KB, no source file whole. A project's own `AGENTS.md` or `CLAUDE.md` is a source, never written: the card names it and repeats none of its lines.
4. **Show the four parts** in your reply, at most 4 KB together: What it is · Run and test · Where things are · Decisions (each a few lines; commands exact). Name what you read and what you did not. Then one question: **Save** · **Change** (they say what) · **Leave it empty**. No doc is written unasked: only "save" fills them.
5. **Write**: the answers go to `vibecode-answers.json` in the system's temporary folder (`python3 -c "import tempfile; print(tempfile.gettempdir())"`; the coordinator agent may write only that name outside docs and `.work/`), never into the project: `{"PROJECT": "<folder or their name>", "DATE": "<today>", "SOURCE": "owner|inferred|empty", "GIT": "git|machine|", "WHAT": "...", "RUN": "...", "WHERE": "...", "DECISIONS": "..."}` (the parts only on "save"; `owner` where they wrote or dictated them). Run `python3 -I -X utf8 <skill base>/scripts/deploy.py --lite <target> <answers file>`, then delete the answers file. A foreign `this-project` skill (exit 1): say so; nothing was written.
6. **In git:** `git add -- .opencode/skills/this-project/SKILL.md`, then `git commit -m "Attach vibecode lite." -- .opencode/skills/this-project/SKILL.md`. Git refuses (a merge under way): leave it uncommitted and say so; force nothing.
7. **Answer:** the card's path and sizes (`deploy.py` prints them); its agents that will not see the card: in their OpenCode config (global and the project's `.opencode/`), the agents whose `skill` permission denies `*`. Search for `"skill"` lines; never print a config file whole, it may hold secrets.

**Attached already** (a card with `vibecode/scale` under its `metadata`): run `deploy.py --lite-check <target>` (over a cap: say which; cut nothing), then one question: **Look again and update the card** (steps 3 and 4; on "save" edit its parts yourself, then `--lite-check`) · **Grow** into the full kit (section 3 without Lite, then 4 to 7; `deploy.py` takes the name and the idea from the card, keeps it, and names it in the product lead's prompt) · **Detach** (`deploy.py --lite-detach <target>`: the card's folder and its exclude line; say what it removed).

**After growing:** the kit's roles deny the skill tool, so they read the card by its path (`docs/PROMPTS.md`). A card kept on this machine only is committed with the deploy.
