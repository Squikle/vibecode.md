# Tools: what each does for you, and what a project sets

One line per tool: **ready as is**, or **adapt:** the keys, paths or commands to set and the check that proves they are set. A tool missing a setting refuses with the fix; it never fails silently.

## Merging

- `tools/work/integrate.py`: merges a finished batch branch into main and does its bookkeeping (BACKLOG rows to `docs/reports/archive/backlog-merged.md`, "Built so far" rows, report parts to `docs/reports/built.md`, decision numbers, specs to `done/`) · **ready as is**: it reads the kit's own `docs/` files. It merges only a head `tools/ci/gate.py` gated GREEN or KNOWN-RED (`NO GATE ON HEAD` names the `gate.py run` command), so set the gate up first (its line). With no `tools/vault/vaultify.py` it prints `vault check: ... skipped`.
- `tools/work/merge-log.py`: writes the merge's entry in `docs/MERGES.md` (what, up, Try, cause, recall); `gate.py ship` runs it · **ready as is**: the kit's `docs/MERGES.md` holds its marker line (a file without it is refused, naming the line). With no `tools/kmap/kmap.py` the entry has no `Recall:` bullet.
- `tools/work/cause.py`: the one reader of a batch's `.work/<id>/` for the two above (the newest report, its cause, its Try, `RELATIVE TRY`) · **ready as is**: needs `tools/kmap/kmap_parse.py`, which the kit ships; keep that file with kmap off, else `integrate.py` and `merge-log.py` stop with `ModuleNotFoundError: kmap_parse`.
- `tools/work/merge_text.py`: the text rules of a merge (decision tokens, DECISIONS rows, the archives) for `integrate.py` · **ready as is**.
