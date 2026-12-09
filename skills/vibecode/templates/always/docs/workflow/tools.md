# Tools: what each does for you, and what a project sets

One line per tool: **ready as is**, or **adapt:** the keys, paths or commands to set and the check that proves they are set. A tool missing a setting refuses with the fix; it never fails silently.

## Merging

- `tools/work/integrate.py`: merges a finished batch branch into main and does its bookkeeping (BACKLOG rows to `docs/reports/archive/backlog-merged.md`, "Built so far" rows, report parts to `docs/reports/built.md`, decision numbers, specs to `done/`) · **ready as is**: it reads the kit's own `docs/` files. It merges only a head `tools/ci/gate.py` gated GREEN or KNOWN-RED (`NO GATE ON HEAD` names the `gate.py run` command), so set the gate up first (its line). With no `tools/vault/vaultify.py` it prints `vault check: ... skipped`.
- `tools/work/merge-log.py`: writes the merge's entry in `docs/MERGES.md` (what, up, Try, cause, recall); `gate.py ship` runs it · **ready as is**: the kit's `docs/MERGES.md` holds its marker line (a file without it is refused, naming the line). With no `tools/kmap/kmap.py` the entry has no `Recall:` bullet.
- `tools/work/cause.py`: the one reader of a batch's `.work/<id>/` for the two above (the newest report, its cause, its Try, `RELATIVE TRY`) · **ready as is**: needs `tools/kmap/kmap_parse.py`, which the kit ships; keep that file with kmap off, else `integrate.py` and `merge-log.py` stop with `ModuleNotFoundError: kmap_parse`.
- `tools/work/merge_text.py`: the text rules of a merge (decision tokens, DECISIONS rows, the archives) for `integrate.py` · **ready as is**.

## Flow and docs

`(team)`: a team setup ships it, solo does not.

- `tools/work/flow.py sessions` (team): the coordinator's subagent sessions as RUNNING / WAITING / KEEP / WARM / DONE; `--clean` archives the DONE ones (reversible, logged) · **adapt:** `opencode` on PATH; `.work/watch/coordinator-id` (`coord-beat.py` writes it on its first beat) or `--parent <id>`; OpenCode's data outside `~/.local/share/opencode`: set `XDG_DATA_HOME`. Check: `flow.py sessions` prints rows, not `sessions: no coordinator id`.
- `tools/work/flow.py prune` (team, `prune.py`): each worktree as REMOVE / LIST / KEEP; `--yes` removes the merged ones (`git worktree remove`, `git branch -d`, logged in `.work/flow/prune.log`) · **adapt:** what `flow.py sessions` needs (a live lane's tree is kept by its session). Check: `flow.py prune` has no `no sessions:` line; while it has one, `--yes` exits 1.
- `tools/work/flow.py prompt <ses_id>` (team, `cold.py`): before a follow-up, RUNNING, WARM, or COLD (idle over 60 min) with the fresh prompt instead; `--warm "<why>"` sends anyway, logged · **adapt:** OpenCode's data outside `~/.local/share/opencode`: set `XDG_DATA_HOME`. Check: `flow.py prompt <a live session id>` prints RUNNING or WARM, not `no opencode database`.
- `tools/work/flow.py backlog-stale [--days N]` (team, `backlog_stale.py`): the `docs/BACKLOG.md` rows `needs grooming` now and N days ago (7 by default), oldest first · **ready as is**: it reads the kit's `docs/BACKLOG.md` table. Another backlog: set `FILE`, `HEAD` and `STATUS` in `tools/work/backlog_stale.py`; without the table it exits 2 naming them.
- `tools/work/lk.py status <branch|folder|sha>`: a branch's head, ahead/behind main, its merge with main, the gate's plan, its newest gate result and live run, each machine lock; 15 lines at most · **ready as is**: it reads `tools/ci/gate.py` and `<main tree>/.work/ci`.
- `tools/work/lk.py reds <log or .xml>...`: one row per red or flaky test: known or NEW, the first error line, the retries · **ready as is**: a red known on a machine goes in `tools/ci/known-reds.json` (the gate's file).
- `tools/work/lk.py test [paths] [--pytest]`: the tests per path with unittest (`--pytest`: one pytest run), each in its own temp folder `.bt/<pid>-<n>`, then each red with its reason · **ready as is** for unittest; **adapt** for pytest: pytest installed in `--python <exe>` (default: this python); tests outside the tree's top: `--in <folder>`. Check: `lk.py test --pytest <a test file>` prints no `no pytest in`.
- `tools/work/precommit.py`: on `main`, a commit that stages a `docs/` file or any `.md` runs the docs checks first; a red refuses it with the check's last lines · **adapt:** `CHECKS` in `tools/work/precommit.py` (default `tools/work/check-docs.py`), then `precommit.py install` once per clone. Check: `precommit.py print` exits 0 and shows `pre-commit: ours`; a missing check refuses the install with the fix.
