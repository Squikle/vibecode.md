# Tools: what each does for you, and what a project sets

One line per tool: **ready as is**, or **adapt:** the keys, paths or commands to set and the check that proves they are set. A tool missing a setting refuses with the fix; it never fails silently.

## Merging

- `tools/work/integrate.py`: merges a finished batch branch into main and does its bookkeeping (BACKLOG rows to `docs/reports/archive/backlog-merged.md`, "Built so far" rows, report parts to `docs/reports/built.md`, decision numbers, specs to `done/`) · **ready as is**: it reads the kit's own `docs/` files. It merges only a head `tools/ci/gate.py` gated GREEN or KNOWN-RED (`NO GATE ON HEAD` names the `gate.py run` command), so set the gate up first (its line). With no `tools/vault/vaultify.py` it prints `vault check: ... skipped`.
- `tools/work/merge-log.py`: writes the merge's entry in `docs/MERGES.md` (what, up, Try, cause, recall); `gate.py ship` runs it · **ready as is**: the kit's `docs/MERGES.md` holds its marker line (a file without it is refused, naming the line). With no `tools/kmap/kmap.py` the entry has no `Recall:` bullet.
- `tools/work/cause.py`: the one reader of a batch's `.work/<id>/` for the two above (the newest report, its cause, its Try, `RELATIVE TRY`) · **ready as is**: needs `tools/kmap/kmap_parse.py`, which the kit ships; keep that file with kmap off, else `integrate.py` and `merge-log.py` stop with `ModuleNotFoundError: kmap_parse`.
- `tools/work/merge_text.py`: the text rules of a merge (decision tokens, DECISIONS rows, the archives) for `integrate.py` · **ready as is**.

## The gate

- `tools/ci/gate.py`: gates a sha on a clean checkout (one status line, a verdict a merge trusts), queues gates in `gate_slots`, stops a branch's older gate, prechecks in seconds, waits for a gate started elsewhere in one call (`wait <sha>`), and ships (`ship`: merge log, push, deploy) · **adapt:** each part's `cmd` in `tools/ci/ci.json` (the bootstrap batch sets it; also `paths`, `junit`, `timeout`); for `ship`, a git remote `origin` (without one `ship` refuses `NO REMOTE`, naming `git remote add origin <url>`); optional: `ship.deploy` and `ship.health` (a redeploy and its URL), `precheck` (a check of seconds), `tools/ci/floor.txt`, this machine's `.work/ci/machine.json`. Check: `python3 -I tools/ci/gate.py run HEAD` ends `GREEN`; a part with no `cmd` is `ERROR` with `no cmd in tools/ci/ci.json (the bootstrap batch sets it)`.
- `gate.py`'s red history: each NEW line says `[NEW in 5 gates since 3c5a6ad0]` or `[red in 2 gates, never NEW]`, read from the gates' own `.work/ci/<sha8>.json`, so a red found again at every retry reads apart from a fresh one · **ready as is**.
- `tools/ci/lock.py`: one run at a time of a shared test stack for a hand run (`lock.py <name> <who> -- <command>`), the same `.work/<name>.lock` the gate's `lock` parts take · **ready as is**.
- `tools/ci/autodeploy.py`: redeploys the owner's app each time `main` moves, so an unshipped merge still runs a minute later · **adapt** (opt-in per machine): `"autodeploy": true` in `.work/ci/machine.json` and `ship.deploy` in `tools/ci/ci.json`. Check: `python3 -I tools/ci/autodeploy.py status`; on with no `ship.deploy` it says `deploy: off (no ship.deploy in tools/ci/ci.json)`.
- `tools/ci/known-reds.json`: the reds a merge may carry, each with its `docs/QUESTIONS.md` row · **ready as is** (empty; whoever ships a new flake lists it).
