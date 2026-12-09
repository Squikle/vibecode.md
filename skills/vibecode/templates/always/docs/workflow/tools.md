# Tools: what each does for you, and what a project sets

One line per tool: **ready as is**, or **adapt:** the keys, paths or commands to set and the check that proves they are set. A tool missing a setting refuses with the fix; it never fails silently.

## Merging

- `tools/work/integrate.py`: merges a finished batch branch into main and does its bookkeeping (BACKLOG rows to `docs/reports/archive/backlog-merged.md`, "Built so far" rows, report parts to `docs/reports/built.md`, decision numbers, specs to `done/`) · **ready as is**: it reads the kit's own `docs/` files. It merges only a head `tools/ci/gate.py` gated GREEN or KNOWN-RED (`NO GATE ON HEAD` names the `gate.py run` command), so set the gate up first (its line). With no `tools/vault/vaultify.py` it prints `vault check: ... skipped`.
- `tools/work/merge-log.py`: writes the merge's entry in `docs/MERGES.md` (what, up, Try, cause, recall); `gate.py ship` runs it · **ready as is**: the kit's `docs/MERGES.md` holds its marker line (a file without it is refused, naming the line). With no `tools/kmap/kmap.py` the entry has no `Recall:` bullet.
- `tools/work/cause.py`: the one reader of a batch's `.work/<id>/` for the two above (the newest report, its cause, its Try, `RELATIVE TRY`) · **ready as is**: reads a spec's Try through `tools/vault/vault_parse.py`, which `deploy.py` keeps with the vault off; without that file it prints one `cause: no tools/vault/vault_parse.py` line naming the fix and reads the report's Try only.
- `tools/work/merge_text.py`: the text rules of a merge (decision tokens, DECISIONS rows, the archives) for `integrate.py` · **ready as is**.

## Finding your way

- `tools/kmap/kmap.py`: what relates to a spec, a file, a decision or a module, ranked and cut to a budget, no model (`list`, `near`, `path`, `impact`, `miss`, `candidates`, `check`, `recall`; `export` writes the vault's `mesh/`) · **adapt:** name your modules in `docs/kmap/modules.md` (each one's paths or globs) and your golden queries in `docs/kmap/golden.md`; check: `python3 -I -X utf8 tools/kmap/kmap.py check` exits 0 (a seed that matches nothing or a failed golden query is red). It reads the docs through `tools/vault/vault_parse.py` and `vault_text.py`, which `deploy.py` keeps with the vault off.
- `tools/work/map.py`: a file's outline with line numbers, a folder's exports, `--find <sym>`; run it before reading a file over ~300 lines · **ready as is** (TypeScript and JavaScript by pattern, Python by `ast`).

## Background jobs

- `tools/jobs/jobs.py`: keeps this machine's opencode automations named `<prefix><name>` equal to `tools/jobs/jobs.json` (`list`, `sync [--apply]`, `run <job>`; an alert is pinned in `.work/jobs/alerts.md`) · **adapt:** `jobs.json` `prefix`, your project's name and a colon (`deploy.py` fills `{{PROJECT}}:`; a prefix still holding `{{` is refused with that fix); check: `python3 -I -X utf8 tools/jobs/jobs.py sync` prints its plan and no refusal.

## The vault

- `tools/vault/vaultify.py`: the docs of main and the logs as an Obsidian vault in `.work/vault`: a note per batch, decision, question, merge and log line, table views, the hub `index.md`, `mesh/` from kmap; a batch note carries its cause, areas, files and related batches (`vault_props.py`); every link is checked (`dangling`, `vault_links.py`) · **ready as is** for the kit's doc shapes; **adapt** when you change a doc table's header: its line in `TABLES` (`vaultify.py`); areas come from the Path column of `docs/ARCHITECTURE.md`'s Layout table; check: `python3 -I -X utf8 tools/vault/vaultify.py` prints `"misses": 0` and `"dangling": 0`.
- `tools/vault/hook.py`: rebuilds the vault when main moves (post-merge, post-commit; only on main; never fails git; a hook that is not ours is chained) · **ready as is**: `deploy.py` installs it in a git repository, else run `python3 -I -X utf8 tools/vault/hook.py install` once per clone after `git init -b main`; check: `python3 -I -X utf8 tools/vault/hook.py print` shows both hooks as ours.
- `tools/vault/vault_now.py`: `live/Now.md` from the coordinator's checkpoint, one row per job with its last sign of life, `done` once main holds its branch (`vault_landed.py`) · **adapt:** schedule `python3 -I -X utf8 tools/vault/vault_now.py --if-changed` every 2 minutes as a no-model shell automation; check: `.work/vault-now.log` gains a line every 2 minutes.
- `tools/vault/vault_app.py`: the build's one `.obsidian` write (the width snippet, once) and the no-save reload of an Obsidian open on the vault, else the hub's Ctrl+P line · **adapt:** turn on Obsidian's Settings → General → Command line interface for the automatic reload; check: `python3 -I -X utf8 tools/vault/vault_app.py check` prints `"cli_on": true` while Obsidian has the vault open.
