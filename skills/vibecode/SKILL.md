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

## 3. The interview: ONE question-tool call, these five questions

Put the recommended option first with "(Recommended)". Keep each option to one line.

| Header | Question | Options |
|---|---|---|
| Scale | How big do we go? | **Team**: you + a coordinator session running 1 integrator and 2-3 executors (Recommended) · **Fleet**: up to 6 executors, lanes on a 2nd machine · **Solo**: one builder session runs the loop itself · **Lite**: one hidden card, no docs, grows later (section 8; never offered when growing one) |
| Reviewers | Review each batch before its slow tests? | **Every batch**, fresh reviewer, high effort (Recommended) · **Only risky batches** (perf, data, security, big UI) · **None** |
| Hardware | Other machines to use? | **This machine only** · **A 2nd machine over SSH** for test runs and builder lanes · **Decide later** (docs get the slot, nothing is wired) |
| Tests | How heavy will testing be? | **Unit + browser/e2e** with a shared stack and a lock (Recommended for apps with a UI) · **Unit only** (libraries, CLIs) · **e2e + a performance gate** measured on one reference machine |
| Usage | How is model use paid? | **Subscription with a usage cap** (fewer parallel sessions, cheap effort where safe) · **Pay per token** · **Local models too** (cheap reads go local) |

If they picked a second machine, ask one more question-tool call: its ssh host alias, the repo path there, its OS (options: macOS · Linux · Windows). Then probe it (below).

## 4. Probe the machines (one shell call each, short output)

- **This machine:** OS, CPU cores, RAM, GPU (`nvidia-smi --query-gpu=name,memory.total --format=csv,noheader` if present), the versions of `git`, `docker`, `node`, and Python by `python3 -c "import sys; print(sys.version_info[:2])"` (run it, never look the name up: a stub counts as missing). Note what is missing; don't install anything. **Python decides before any deploy:** under `(3, 10)`, say "needs Python 3.10 or later, found <version>: install it as `python3`"; no answer, say README's Install step for `python3`. Either way deploy nothing until it answers 3.10 or later.
- **Second machine:** `ssh -o ConnectTimeout=8 <host> "uname -a; (nproc || sysctl -n hw.ncpu); (free -g | head -2 || sysctl -n hw.memsize); git --version; docker --version; node --version; python3 -c 'import sys; print(sys.version_info[:2])'"`. Unreachable: say so, keep `remote` on, and mark it "not verified" in `docs/MACHINES.md`.
- **Executor count:** start from the scale (Team 3, Fleet 6, Solo 1). Lower it to cores/4 on the busiest machine, and to 3 under a usage cap. One line of reasoning in the answers file.

## 5. Models and effort

Look up the exact model IDs and variants available to them (opencode: the `models` tool, or `opencode models` in the shell; prefer their current provider first). Never invent an ID. Pick three tiers: **top** (largest current), **mid**, **small**. Then fill:

| Role | Model | Effort | Why |
|---|---|---|---|
| Product lead (`M_PRODUCT`) | top, or a premium model above it (see below) | high (xhigh for the first plan) | what to build and why are the expensive mistakes; takes a queue of jobs, retires at ~140k context |
| Pre-groomer (one per heavy task) | top | high | digs into one task with a small, fresh context |
| Architect, a pass's gate and sweeps (`M_ARCH`) | top, or the premium model (see below) | high (xhigh for a health sweep) | architecture, `How to build` and `Fit:` lines, refactor rows; retires at ~140k context |
| Architect, a single design call (`M_ARCH_QUICK`) | top | high | one question from a builder or reviewer; also the librarian's heavy jobs |
| Plan reviewer (`M_PLANREV`) | top, a different model than the product lead's when you can | high | fresh, read-only, once per planning pass: the plan against the owner's words; a different model catches other blind spots |
| Librarian (docs only) | mid (top for a heavy job, such as rebuilding the docs vault) | high | contradictions, compaction, doc budgets; the coordinator picks the tier per job |
| Coordinator (entry point) | mid (top over 4 lanes) | medium | routing, the backlog's order, slots, status, the merges; product calls go to the product lead, technical ones to the architect |
| Executor, well-defined batch | top | medium | spec says what; tests say done |
| Executor, design / perf / unclear / camera-like | top | high | needs thinking; set per batch |
| Reviewer (code) | top | high | must criticise; a weak reviewer waves things through; also fixes its own notes and runs the gate |
| Reviewer, delta of docs or tools only | mid | high | a small second look at a fix |
| Integrator | mid | high | the merges that stop (conflicts, reds, a failed ship); short-lived (~4 merges or 150k), hands conflicts it can't settle to the coordinator |
| Read helper (large read, small answer) | small | low | saves the caller's context |
| Builder (solo) | top | high | builds and judges alone |

**A premium model above top** (priced over the top model; measured on real sessions it cost ~1.6x the top model, not its 2x list price, because cached reads cost the same): offer it only for the product lead and the architect's gate and sweeps, the two roles whose mistakes get built, reviewed and merged; every spawn on it needs the owner's word (the coordinator asks). Otherwise use top there too.

Write the IDs as `provider/model#variant` (opencode's format for agents, commands and `opencode run -m`). Under a usage cap keep it at most 3 executors and say that every machine shares one cap; after the cap's reset the owner types `continue` and the coordinator resumes each session from its progress file.

**Compaction (advise it in your answer; never edit their opencode config unasked).** Role sessions retire instead of compacting (the product lead and the architect at ~140k, before the ~150k their model alias compacts at: measured, a 250k retire line never fired and those sessions compacted 5-34 times), but a long lane compacts, and early is cheaper:
- **A lane-only alias per model** in the provider's `models`: `"<model>-lane": { "modelID": "<model>", "limit": { "context": <its window>, "input": 171500 } }`. Auto-compaction fires at `input` minus `compaction.buffer`, so with `"buffer": "30%"` that is ~120k. The coordinator spawns executors, reviewers and integrators on `<provider>/<model>-lane#<variant>`; the owner's own sessions keep the plain model.
- **`"compaction": { "auto": true, "buffer": "30%", "keep": { "tokens": 4000 } }`.** opencode counts the kept tail at chars/4, Claude's tokenizer runs ~2.4 chars/token and the cut snaps back to the last user message: `keep` 6000 kept 13-18k real tokens; 4000 keeps ~7k.
- Measured by replaying one long coordinator session: auto-compaction at ~70k with `keep` 4000 cut its lifetime cache reads by 38% against compacting by hand at ~120k. **The trade-off:** earlier compaction summarizes more often, so detail is lost sooner. Default to ~120k for long lanes and the coordinator; ~70k only where a session is cheap or short-lived (small-model chats). The vibecode repo's `OPTIMIZATIONS.md` has the numbers.

## 6. Deploy

1. Write the answers to `.work/vibecode-answers.json` in the target (create `.work/`):
   ```json
   {"PROJECT": "<folder name or their name for it>", "OWNER": "<their name if known, else 'the owner'>", "IDEA": "<their words>",
    "DATE": "<today>", "SCALE": "team|fleet|solo", "EXECUTORS": 3, "REVIEWERS": "all|risky|none",
    "TESTS": "e2e|unit|perf", "USAGE": "cap|tokens|local",
    "LOCAL_MACHINE": "<one line from the probe>", "LOCAL_OS": "windows|macos|linux",
    "REMOTE": false, "REMOTE_HOST": "", "REMOTE_PATH": "", "REMOTE_OS": "", "REMOTE_MACHINE": "",
    "M_PRODUCT": "", "M_COORD": "", "M_EXEC": "", "M_EXEC_HARD": "", "M_REVIEW": "", "M_REVIEW_DELTA": "<the mid model>", "M_INTEG": "", "M_HELPER": "", "M_BUILDER": "",
    "M_PREGROOM": "", "M_ARCH": "", "M_ARCH_QUICK": "", "M_PLANREV": "", "M_DOCS": "",
    "NOTES": "<executor count reasoning, missing tools>"}
   ```
2. Run `python3 -I -X utf8 <skill base>/scripts/deploy.py <target> <target>/.work/vibecode-answers.json`. It prints the created and skipped files, then the prompts.
3. If the folder is not a git repository: `git init -b main` (the tools want `main`; a git with no `init.defaultBranch` makes `master`), then commit everything with the message `Set up the vibecode workflow.` Never add a remote and never push: that's their call. Then `python3 -I tools/vault/hook.py install` in it (the docs vault's hooks; `deploy.py` did it already in a repository, and leaves the vault out with `--no-vault` or `"VAULT": false`: only when they say they never want it). What the vault is: `vault.md`.

## 7. Answer them

- **TL;DR** (2 lines): what was set up, the next step.
- A table of the sessions: role, model#effort, when it starts.
- **The product lead's prompt** in a code block: the one thing to paste now, into a new opencode session on its model. Then the coordinator prompt (or, for solo, the builder prompt), to paste after the product lead says the first batches are ready. Both are printed by `deploy.py` and kept in `docs/PROMPTS.md`.
- The compaction advice (section 5) in 2-3 lines, with the alias names for their models.
- Missing tools from the probe, and anything not verified, as ⚠️ lines.
- One line on the opt-in kit for their own OpenCode (prompt-polish, ctxpick, the pacer, the compaction snippet): `python3 -I -X utf8 <skill base>/scripts/deploy.py --global`. Never run it for them unasked. If they have an app to keep running, one more: autodeploy is `"autodeploy": true` in `.work/ci/machine.json` (`tools/ci/README.md`).
- Nothing else: no tour of the files.

## 8. Lite: one hidden card, no docs

Lite writes one file, `.opencode/skills/this-project/SKILL.md` ("the card"): OpenCode lists its description (under 100 tokens) to every session whose agent may use skills, which loads it when it works here. Nothing at the root, no `docs/`, no `.work/`, no `.gitignore` line, no new repository, no file that was there changed. `deploy.py` writes it; never write the card's first version yourself.

1. **Python** as section 4's first bullet; nothing else of sections 3 to 5. A full deploy is here (`docs/BACKLOG.md`, or an `AGENTS.md` whose first line ends ": rules for every AI session"): say so, stop.
2. **One question-tool call, two questions** (an answer already in the arguments, such as `lite, I look myself, in git, save`, is taken and not asked):
   - How do I learn this project? **I look myself** (Recommended where it holds code) · **You describe it** · **I read the files you name**.
   - Where does its card live? **In git**: committed alone (Recommended where the repository has no remote) · **This machine only**: a line in git's exclude file, `git status` stays clean (Recommended where it has a remote). No repository: skip the question; none is made.
3. **Looking** is bounded: the top-level listing, the README, a root `AGENTS.md` or `CLAUDE.md`, the manifests (`package.json`, `pyproject.toml`, `Cargo.toml`, `go.mod` and the like) and the CI file: at most 15 files and 40 KB, no source file whole. A project's own `AGENTS.md` or `CLAUDE.md` is a source, never written: the card names it and repeats none of its lines.
4. **Show the four parts** in your reply, at most 4 KB together: What it is · Run and test · Where things are · Decisions (each a few lines; commands exact). Name what you read and what you did not. Then one question: **Save** · **Change** (they say what) · **Leave it empty**. No doc is written unasked: only "save" fills them.
5. **Write**: the answers go to the system's temporary folder (`python3 -c "import tempfile; print(tempfile.gettempdir())"`), never into the project: `{"PROJECT": "<folder or their name>", "DATE": "<today>", "SOURCE": "owner|inferred|empty", "GIT": "git|machine|", "WHAT": "...", "RUN": "...", "WHERE": "...", "DECISIONS": "..."}` (the parts only on "save"; `owner` where they wrote or dictated them). Run `python3 -I -X utf8 <skill base>/scripts/deploy.py --lite <target> <answers file>`, then delete the answers file. A foreign `this-project` skill (exit 1): say so; nothing was written.
6. **In git:** `git add -- .opencode/skills/this-project/SKILL.md`, then `git commit -m "Attach vibecode lite." -- .opencode/skills/this-project/SKILL.md`. Git refuses (a merge under way): leave it uncommitted and say so; force nothing.
7. **Answer:** the card's path and sizes (`deploy.py` prints them); its agents that will not see the card: in their OpenCode config (global and the project's `.opencode/`), the agents whose `skill` permission denies `*`. Search for `"skill"` lines; never print a config file whole, it may hold secrets.

**Attached already** (a card with `vibecode/scale` under its `metadata`): run `deploy.py --lite-check <target>` (over a cap: say which; cut nothing), then one question: **Look again and update the card** (steps 3 and 4; on "save" edit its parts yourself, then `--lite-check`) · **Grow** into the full kit (section 3 without Lite, then 4 to 7; `deploy.py` takes the name and the idea from the card, keeps it, and names it in the product lead's prompt) · **Detach** (`deploy.py --lite-detach <target>`: the card's folder and its exclude line; say what it removed).

**After growing:** the kit's roles deny the skill tool, so they read the card by its path (`docs/PROMPTS.md`). A card kept on this machine only is committed with the deploy.
