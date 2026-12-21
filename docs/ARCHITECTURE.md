# Architecture: the code map and its rules

The product lead writes the first cut, the architect owns it from then on; every batch keeps the map true in the same commit as its change.

## Stack

| Part | Choice | Why (decision #) |
|---|---|---|
| Scripts and tools | Python 3.10 or later, standard library only | runs on any machine with `python3` (`README.md` "Install") |
| Plugins, git argv parser | JavaScript run by OpenCode (`.js`), Node (`.mjs`) | OpenCode loads `.opencode/plugins/` |
| Host | OpenCode, version in `README.md` "Install" | |

## Layout

| Path | What lives there |
|---|---|
| `skills/vibecode/SKILL.md` | the skill `/vibecode` loads |
| `skills/vibecode/scripts/` | `deploy.py` (deploy, `upgrade`, `status`, `--install`, `--global`, `--lite`), `kit_upgrade.py` (render, plan, record), the trial scripts |
| `skills/vibecode/scripts/tests/` | the kit's own tests of its scripts |
| `tools/<part>/tests/` | the kit's own tests of its template tools, run on the root copy; never deployed but `tools/work/tests/test_kit_smoke.py` |
| `skills/vibecode/templates/<group>/` | what a deploy writes: `always`, `team`, `solo`, `reviewers`, `e2e`, `remote`; `opencode-global` (opt-in), `lite` (the lite card); `dot-opencode/` lands as `.opencode/` |
| `skills/vibecode/setups.json` | the setups, and the classes: `owned` files (the kit's) and `state` files (the project's) |
| `commands/vibecode.md` | the `/vibecode` command |
| `AGENTS.md`, `.opencode/`, `docs/workflow/`, `docs/PLANNING.md`, `docs/PROMPTS.md`, `docs/AGENTS.md`, `tools/` | **the root copy:** this repository deployed by its own templates (record `tools/work/kit.json`; answers: scale `team`, reviewers `all`, vault off). Generated: never edit here, but the tests in `tools/<part>/tests/` (the record lists none of them but the smoke) |
| `docs/` (the rest) | the kit's own planning state: `BACKLOG.md`, `VISION.md`, this map, `DECISIONS.md`, `QUESTIONS.md` |
| `docs/archive/` | old reports, kept for history |

## Layers

- `scripts/` reads `templates/`; nothing in `templates/` imports from `scripts/`.
- A template tool finds its project by its own path (`Path(__file__).resolve().parents[2]`): run in the root copy, it serves this repository; its tests run there (`tools/work/tests/kit_tree.py`).

## Where a new thing goes

| A new ... | Goes in | Example |
|---|---|---|
| role, rule, doc or tool for every deployed project | `skills/vibecode/templates/<group>/`, then `python3 -I -X utf8 skills/vibecode/scripts/deploy.py upgrade . --apply` and commit both | a line in `templates/always/docs/workflow/product.md` |
| step of a deploy or upgrade | `skills/vibecode/scripts/` | `kit_upgrade.py` |
| test of a script | `skills/vibecode/scripts/tests/` | `test_self_deploy.py` |
| test of a template tool | the root copy's `tools/<x>/tests/` (the vault's and `remote`'s: beside their template, the root copy has neither) | `tools/work/tests/test_flow_ready.py` |
| planning row or spec of the kit itself | `docs/BACKLOG.md`, `docs/specs/` | |

A hand edit in the root copy fails `test_self_deploy.py` (it names the file and the command above).

## Components to reuse

| Component | What it does | Where |
|---|---|---|
| `kit_upgrade.render` | the templates filled by a project's answers | `skills/vibecode/scripts/kit_upgrade.py` |
| `kit_upgrade.plan` | each deployed file against the kit: `SAME`, `UPDATED`, `EDITED`, `ADDED`, `REMOVED`, `DIFFERS` | `skills/vibecode/scripts/kit_upgrade.py` |
| `kit_tree.WORK` | the tools folder a `tools/work` test loads | `tools/work/tests/kit_tree.py` |
| `kit_upgrade.SMOKE` | the one test a deploy writes | `skills/vibecode/templates/always/tools/work/tests/test_kit_smoke.py` |

## Size rules

Doc budgets: `python3 -I -X utf8 tools/work/check-docs.py` (each role's start reads at most 60 KB). No code size test in the kit.

## Tests

| Kind | Where | Runs | Rule |
|---|---|---|---|
| Unit | `skills/vibecode/scripts/tests/`, `tools/*/tests/`, `skills/vibecode/templates/{always/tools/vault,remote/tools/work}/tests/` | `python3 -I -X utf8 -m unittest discover -s <folder>`, on Python 3.14 and 3.10 | logic first, seen red; parameterized tables |
| Root copy | `skills/vibecode/scripts/tests/test_self_deploy.py` | with the unit tests | the root copy equals the templates; every start read exists |
| Deployed | `skills/vibecode/scripts/tests/test_deployed_suites.py` | `VIBECODE_FULL=1` for all parts | a deploy writes only the smoke; the kit's suites pass copied into a fleet tree |
