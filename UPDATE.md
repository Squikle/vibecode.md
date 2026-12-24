# Update vibecode in a project: for its coordinator

The owner sent you here and runs nothing. **Do not stop half-way: after step 2 the guards hold less until step 4 is in.** No guard is switched off or gone round; a refused call goes to the role named here, never in other words.

**The owner's yes.** Step 4 changes the roles and guard files (`tools/work/roles.json`, `.opencode/`), which are the owner's. It needs a yes in the owner's own words, such as "yes, also add the update's new entries to the roles and guard files, without changing any of my own values". Quote those words in each brief of step 4. No such words: do steps 1 to 3, send the owner the lines of step 4's plan and the names of the kept `.opencode/` files, ask, and wait.

**Who:** you start each role with the subagent tool, one after the other. No `builder` agent in `.opencode/agents/` (a solo project): the agent `build` does the builder's and the integrator's part. No `integrator`: the builder does its part. No subagent tool: `hop` to `builder` with this page's address and the owner's words.

1. **Save, and start apart.** Commit the owner's open work (`git status`; never a login file). A file the guard keeps off `main`: leave it as it is and say so. Then a tree of its own, so `main` stays whole until the end: `git worktree add .work/kit-tree -b kit-update` (`<tree>` below is its full path). Run the project's checks there once, and the kit's (`python3 -X utf8 -m unittest discover -s tools/work/tests`, the same with `tools/ci/tests`; no pytest needed), and keep the names of the reds: they are "red before".
2. **The kit.** Clone `https://github.com/Squikle/vibecode.md` into a new folder outside the project (`<kit>`), then:
   - the plan: `python3 -I -X utf8 <kit>/skills/vibecode/scripts/deploy.py upgrade <tree>`, then the same with `--apply`;
   - commit in `<tree>`: "Update the vibecode kit". Each `EDITED` line is a file kept because the project had changed it; the kit's text of it is in `<tree>/.work/kit-upgrade/<version>/`, same path. `DIFFERS` is the same with an unknown origin.
3. **Merge the kept files** except those in `.opencode/` and `tools/work/roles.json`: you the Markdown, a builder the rest (with their tests, in `<tree>`). Merge inside the project's file, never inside the kit's text in `.work/kit-upgrade/`: the next upgrade writes that one anew. Every line of the project's stays; the kit's new lines come in; where both changed one line, the project's wins and you note it. Commit in `<tree>`.
4. **The roles and guard files, by a builder,** with the owner's yes quoted. In `<tree>`:
   - the plan, which writes nothing: `python3 -I -X utf8 <kit>/skills/vibecode/scripts/new_entries.py <tree>`. `NEW` lines are what the kit has and the project lacks. `SHOWN` lines are never written: a value, an allow or a deny that differs goes to the owner as it is;
   - the same with `--apply`, then `python3 -I -X utf8 tools/work/roles.py gen` and `check`;
   - the kept `.opencode/` files, as in step 3. Commit in `<tree>`;
   - a refused edit stays refused: leave that file, and tell the owner which and why.
5. **A fresh reviewer** compares `main` with `kit-update`: no value, allow or deny of the project's changed or gone in `roles.json` and `.opencode/`; the project's own lines still in each kept file; nothing in but the kit's. A finding goes back to the builder.
6. **The checks again** in `<tree>`: step 1's, and `roles.py check`. Red now and not in step 1's list: mend it when a merge caused it, else name it.
7. **Onto `main`, by the integrator,** from the main tree, by the project's own gate and merge script:
   - `.work/kit-update/report.md` holds a line ``From: `kit-update` ``, what changed, `Try it: none (tooling only)`, and `## Existing test changes`: "the kit's own tests, as the kit ships them";
   - `python3 -I -X utf8 tools/ci/gate.py run <head of kit-update>`, then `python3 -I -X utf8 tools/work/integrate.py kit-update kit-update --no-row`. A refusal names what it lacks: give it that when it is true, never a flag that skips the gate;
   - the gate says `no cmd`: the project never set its checks, and nothing can be merged there. That is the owner's to say: propose the two commands and ask;
   - no push the project does not do by itself.
8. **Tell the owner, in plain words:** what is new; each kept file with what stayed and what came in; every `SHOWN` line; what is red now and was not before. Two new limits change daily work: `npx` runs only the tools in `npx_tools` of `roles.json` (none at first: name the ones this project uses and ask), and by hand only a few docs are committed on `main`. Last line: "Quit OpenCode and start it again now." That restart is all the owner does.

**If it goes wrong:** before step 7 `main` is untouched. Say so and leave `kit-update` for a look.
