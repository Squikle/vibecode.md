# vibecode.md: the vision

Owned by the product lead; changed only with the owner's words. Quote them where their words decide something.

## The idea

The kit (`README.md` line 1): an OpenCode skill that deploys a team of AI roles (product lead, architect, coordinator, builders, reviewers, integrator, librarian, helpers), their docs and their tools into a project, and upgrades a deployed project by its record (`tools/work/kit.json`).

## Who it is for, and the moment they reach for it

An owner who builds a project with AI sessions and wants several of them to work side by side without losing facts between sessions: they type `/vibecode` in a project folder.

## What it must do (the core)

1. Deploy: `skills/vibecode/scripts/deploy.py` writes the roles, docs and tools a setup picks (`skills/vibecode/setups.json`).
2. Upgrade: `deploy.py upgrade <folder>` brings a deployed project to the kit; `deploy.py status <folder>` says how far behind it is.
3. Plan, build, review and merge by the roles' files (`docs/workflow/`), with no model call the owner did not start.
4. Run its own roles on itself: this repository is deployed by its own templates (`skills/vibecode/scripts/tests/test_self_deploy.py` holds the copy to them).

## What makes it worth it (the selling points and the quality bar)

- Cheap sessions: a role starts on its own short files, not on one big doc. The owner (2026-12-17): "they don't need to know [the source project] to make that. They can be much cheaper since don't read the docs".
- Their words (2026-12-17): "So like make it right. I hope the roles are flexible enough".

## Direction: after the first version

Rows in `docs/BACKLOG.md`.

## Not this (non-goals)

None set by the owner as of 2026-12-17.

## Limits

| Limit | Value | Why |
|---|---|---|
| Python | 3.10 or later, started as `python3` | `README.md` "Install" |
| Systems | Windows, macOS, Linux | `README.md` "Install" |
| Public | no tracked file names the source project, its owner or the owner's machines | `skills/vibecode/scripts/tests/test_no_source_names.py` |

## Open questions

None open (small ones: `docs/QUESTIONS.md`).
