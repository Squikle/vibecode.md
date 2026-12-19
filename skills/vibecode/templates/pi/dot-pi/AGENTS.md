# Rules for `.pi/`

Loaded with a file here by `extensions/nested-rules.ts` (pi itself loads only the root `AGENTS.md`); the root rules hold too. What pi can and cannot do here: `docs/workflow/pi.md`.

- **`prompts/` and `settings.json`'s model keys are generated:** change `tools/work/roles.json` or the `.opencode/` command, then `python3 -I -X utf8 tools/work/roles.py gen`; a hand edit there is overwritten.
- **An extension that crashes lets the call through and says so on stderr,** never stops the work; it reads no file unless a call matches.
- **`extensions/nested-rules.ts`** brings each nested `AGENTS.md` to the session that reads, lists or searches under it.
- **`extensions/core-keep.ts`** puts the coordinator's core and checkpoint back into its session after each compaction.
- **`extensions/jobs.ts`** runs `tools/jobs/jobs.json`'s jobs in the coordinator's chat; never run `jobs.py sync --apply` for a pi seat (it makes no automation here, only deletes this project's).
- **`hop` (role-model.ts), not a new session:** a role change goes on in the same chat; the owner's chat ends as `/coordinator`.
- **`/children [id]`** (subagent.ts) shows each child's last steps.
- **`extensions/pacer.ts`** is the machine pacer's global hold in this chat: a held line starts `now:` to go; `/pacer` shows and sets the toggles.
