# The kit's source

The top's `AGENTS.md`, `.opencode/`, `docs/workflow/`, `docs/PLANNING.md`, `docs/PROMPTS.md`, `docs/AGENTS.md` and `tools/` are generated from `skills/vibecode/templates/` (`docs/ARCHITECTURE.md` "Layout"): edit the template (a test of a template tool: the root copy's `tools/<part>/tests/`, never deployed), then run `python3 -I -X utf8 skills/vibecode/scripts/deploy.py upgrade . --apply` at the top and commit both; `scripts/tests/test_self_deploy.py` is red until then.
