# Update vibecode in a project: for its coordinator

The owner sent you here and runs nothing. From kit 2.3.0 or later, on a branch, so `main` stays as it is until the end. **Do not stop half-way:** the new guards hold less until step 4 is in. No guard is switched off or gone round.

**The owner's yes.** `tools/work/roles.json` and `.opencode/` are the owner's. Step 4 needs a yes in the owner's own words, such as "yes, also add the update's new entries to the roles and guard files, without changing any of my own values". Quote it in the brief of step 4. No such words: do steps 1 to 3, show step 4's plan, ask, and wait.

## What changed
- **Guards:** no role opens or searches a known login file; none throws away uncommitted work; by hand only a few docs are committed on `main`; `npx` runs only the tools listed in `npx_tools` of `roles.json` (none at first), `uvx` and `pipx` not at all; removing a worktree waits for the owner's click.
- **Longer chats:** on Opus, Sonnet and Fable a chat is shortened at 350,000 tokens, not at about 120,000, and each role hands over a little before. Other models have their own size. The project's own numbers in `roles.json` and its own `opencode.json` stay.
- **Roles:** each has a size at which it hands over (`budget.ctx`, `budget.retire`). The agent files in `.opencode/agents/` are written from `roles.json`.
- **Memory:** no new agent starts under 5 GB of free memory (macOS and Windows).
- **How the work goes:** the coordinator has a part "How you decide"; one review per batch, the same reviewer finishes after one mend.
- **The owner's own plug-ins `rtk` and `prompt-polish`** are off in this project (`plugins` in `.opencode/opencode.json`): they rewrite commands and the owner's words. Tell the owner; to keep one, take its name out. Nothing of theirs is deleted.
- **Files:** `tools/ci/gate.py` is now many files, `tools/ci/gate_*.py`. New: `docs/LESSONS.md`, `/catchup`, `/digest`. By file: `CHANGELOG.md`, "Upgrade a project deployed with v2.3.0"; the script below does the copying it speaks of.

## Bring along
- **Open work,** committed first, and the project's own lines in each kit file it changed (step 3).
- **Own text in `.opencode/agents/*.md`:** the update writes these files new. Put a rule of the project's into `roles.json` or the role's brief in `docs/workflow/`; what fits neither goes to the owner.
- **Own scripts stay.** Only one that imports or calls a kit file needs a look: run it once in the new tree.
- **Another computer for the tests:** `hosts`, `remote` or `lts` with a value in `tools/ci/ci.json` is refused now, as a pulled file could name a stranger's computer. Move it to `.git/vibecode/machine.json` in the main checkout, where no pull writes.
- **For the owner to say, asked early, without waiting:** the `npx` tools this project uses (for `npx_tools`), and `min_free_gb` in `roles.json` when the machine has little memory. With 8 GB nearly every agent would be refused: propose 2. With 16 GB, 5 is fine while a third of it is free.

## Clean up, after step 6
- The worktree `.work/kit-tree` and the branch `kit-update`. The files as they were stay in git's history. Your clone of the kit may stay where it is: it harms nothing, and the owner gets no command for it.
- Kit files that are gone from the kit: the update removes them itself. An own script that the kit now does as well may stay; name it, delete nothing of the project's.

## Steps
**Yours are steps 1, 2 and 7 and the Markdown of step 3. The rest you hand over, never do yourself:** your own shell refuses parts of it, by design (`roles.py gen`, a merge). Such a refusal is no reason to stop or to ask the owner: give the step to its role.

| Who | What | Its brief holds |
|---|---|---|
| `builder` | the other kept files of step 3, all of step 4 | `<tree>`, `<kit>`, the owner's words, this page |
| `reviewer`, fresh | step 5 | `<tree>`, this page |
| `integrator` | step 6 | `<tree>`, this page |

Start each with the subagent tool, one after the other. A solo project has no `builder` or `integrator` agent: `build` does both parts. No subagent tool: `hop` to `builder` with this page's address and the owner's words.

1. **Save and start apart.** Commit the open work; never a login file. `git worktree add .work/kit-tree -b kit-update` (`<tree>`: its full path). Run the project's checks and the kit's tests (`python3 -X utf8 -m unittest discover -s tools/work/tests`, the same with `tools/ci/tests`) there once; the names of the reds are "red before". A part of `tools/ci/ci.json` with an empty `cmd`: the project never set its gate, and nothing merges without one; propose the commands and ask the owner now, and set them in `<tree>` before step 5.
2. **The kit.** Clone `https://github.com/Squikle/vibecode.md` outside the project (`<kit>`). The plan: `python3 -I -X utf8 <kit>/skills/vibecode/scripts/deploy.py upgrade <tree>`, then the same with `--apply`. Commit. `EDITED` and `DIFFERS` lines are files the project changed: they are kept, and the kit's text lies in `<tree>/.work/kit-upgrade/<version>/`.
   - **No `tools/work/kit.json` in `<tree>`** (set up by the published 2.3.0): run it first as `deploy.py upgrade <tree> <answers> --take-kit --keep-mine --apply`, then plainly with `--apply`, then commit.
   - `<answers>` is `.work/vibecode-answers.json` in the main tree, from the set-up. Not there: write it, from the project's own files: `PROJECT` (the title of `AGENTS.md`), `OWNER` (as `AGENTS.md` section 1 calls them), `SETUP` (`solo` when `AGENTS.md` section 2 has a Builder and no Executor, else `team-2`, or the name in `<kit>/skills/vibecode/setups.json` that fits its number of executors), `VAULT` (`false` without `tools/vault/`), and the models of `tools/work/roles.json`: `M_PRODUCT`, `M_ARCH`, `M_PLANREV`, `M_PREGROOM`, `M_DOCS` (librarian), `M_HELPER`, `M_COORD`, `M_EXEC` and `M_BUILDER` (builder), `M_REVIEW`, `M_INTEG`.
   - Without a record every older file counts as changed. `git log -- <file>` tells: no commit after the set-up's, then take the kit's text whole. The project's old scripts lie in `<tree>/.work/kit-upgrade/<version>/old/`; a line of its own there goes into the new file in step 3.
3. **Merge the kept files,** without `.opencode/` and `roles.json`: you the Markdown, a builder the rest. Work in the project's file, never in the kit's text beside it. The project's lines stay, the kit's new ones come in; where both changed one line, the project's wins and you note it. Commit.
4. **The roles and guard files. From here until step 6 has merged, no other batch merges:** the new guard of `main` holds in every worktree. Start a builder, the owner's yes quoted; it runs every command of this step. `python3 -I -X utf8 <kit>/skills/vibecode/scripts/new_entries.py <tree>` shows the plan, `--apply` adds the `NEW` lines; `SHOWN` ones differ from the kit's, are never written, and go to the owner. Then `python3 -I -X utf8 tools/work/roles.py gen` and `check`, the kept `.opencode/` files as in step 3. `python3 -I -X utf8 tools/work/machine_check.py`: each entry that a line `WARN machine: compaction:` names is merged into `<tree>/.opencode/opencode.json`; the owner's own OpenCode settings stay as they are, and running chats go on. Commit. A refused edit stays refused: tell the owner which and why.
5. **Check.** A fresh reviewer compares `main` with `kit-update`: no value, allow or deny of the project's changed or gone, its own lines still there, each edited test the kit's own. `.work/kit-update/review.md` names the head it read and holds the lines `Existing tests check: OK` and, last, `READY TO MERGE kit-update head=<sha>`; a commit after it is reviewed again. Then step 1's checks again: a red that was not there before is mended when a merge caused it, else named.
6. **Onto `main`, by the integrator, with the update's own scripts:** the old ones on `main` do not know the new guard of `main`, and it refuses them. The main tree's `.work/kit-update/report.md` holds the line ``From: `kit-update` ``, what changed, `Try it: none (tooling only)`, `## Existing test changes` (each edited test file, and each test the merge calls weakened, by name: "the kit's own, as the kit ships it", once the reviewer has compared it) and `## Removed tests` (each test name that is gone, and the kit's new name for it).
   - In `<tree>`: `python3 -I -X utf8 tools/ci/gate.py run <head of kit-update>`.
   - Then in the main tree: `python3 -I -X utf8 <tree>/tools/work/integrate.py kit-update kit-update --no-row --allow-test-skip "the kit's own tests skip where a tool is missing"`.

   A refusal names what is missing: give it when it is true, never a flag that skips the gate. No push the project does not do by itself.
7. **Tell the owner, in plain words:** what is new; what of the project's stayed; every `SHOWN` line; what is red now and was not before; what is still for the owner to say. No command for them to run: what a role can run, a role runs. Last line: "Quit OpenCode and start it again now."

**If it goes wrong before step 6,** `main` is untouched. Leave the branch `kit-update` for a look and tell the owner. Given up after step 4, make the project able to merge again, before anything else:
- `VIBECODE_MAIN` stands in the main tree's `tools/work/integrate.py`: nothing to do, it knows the new guard.
- It does not: the update's guard goes with the update. In the main tree you run `node .work/kit-tree/tools/work/main_hook.mjs remove`, then remove the worktree `.work/kit-tree`; no session starts in it again, each start puts the guard back.
