# Rules for `tools/`

Loaded with a file here (root `AGENTS.md` section 3, "Nested rules"); the root rules hold too.

- **A script that touches live state** (starts or stops the app, deploys, merges, ships) **refuses an unknown argument** (exit 2), never ignores or guesses it: a stray one took the app down.
- **Its catalogue is `docs/workflow/tools.md`:** a tool you add, rename or change keeps its line there (what it does, ready as is or adapt, its check) in the same commit.
- **Its tests** sit in each folder's `tests/`: `python3 -I -X utf8 -m unittest discover -s tools/work/tests`. A deploy writes one, `test_kit_smoke.py` (the kit's wiring here); the kit's own unit tests stay in the kit.
