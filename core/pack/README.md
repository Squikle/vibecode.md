# pack: a change in one file, for its reviewer

`kit pack <id> [--cap <characters>]` writes `.work/<id>/pack.md` for the commit at the tip of the batch's branch. It uses git and the kit's records only: no model, no network. It changes nothing else and stops nothing.

| File | What |
|---|---|
| `cli.py` | the command, and the order of the parts |
| `parts.py` | each part beside the diffs: skips, gate, `kit prove`, report, spec, map |
| `weak.py` | signs that a test got weaker |
| `reading.py` | reads test files: names, places, which test checks less, which old test file is changed |
| `change.py` | from which commit to which, the files and their kinds, a diff as hunks |
| `paper.py` | the limit |

**What stands in it, in this order**
1. New skips, from `tests_skipped` in `level.json`, each with the report's line about it.
2. The last gate of this commit, whole or `--only`, the newer one, with each red and its reason.
3. Tests that may have got weaker: gone, checking less than before, skipped, an assert taken out or edited, each with its line, and a table with fewer rows. Each edited test file, fixture and snapshot without a sign has its name there too.
4. What `kit prove` found.
5. The commits and the files, and what lies in the lane without a commit: that is not in the pack.
6. The diff of each test, fixture and gate list that was there before and is changed. One that is not shown has its name there.
7. The report's "What changed" and "Try", the spec's "What must be true" (the spec of the batch's name, else the one in the `Spec` cell of its row), rows of the backlog and the roadmap that name the batch, and a line for each touched file.
8. The diff of the code, then of what builds and runs it, then of new tests, data and docs.
9. What was left out, each with the command that shows it: edited tests first, then the longest.

**The limit** is 200,000 characters, about 50,000 tokens; `--cap` sets another, 20,000 at least.
- A diff that does not fit whole goes in as its changed lines alone; if that does not fit either, the file is left out and named. Smaller ones behind it still go in.
- **An edited test is never left out,** however long: at least its changed lines are there, uncut, and do not count against the limit. The page then says that it is longer. A fixture or snapshot that does not fit is named.
- Never shown: a file whose name says that it may hold a key, a lock file, a binary.
- A line is cut at 1,000 characters, but for those of such a test.

**"Not known" is not "none".** A record that is missing, torn or of another commit says so, with the command that makes it.

**Limits**
- Signs of a weaker test are read by pattern. A refactor shows signs too, and an assert that calls a weaker helper shows none, nor does a `return` behind an `if`, a longer timeout, a value in a table or a loop without `subTest` that lost a row: then the file is named as changed with no sign.
- What switches tests off in `pyproject.toml` (`addopts`), `setup.cfg`, `package.json` or `vite.config.*` (`exclude`) has no sign; its diff stands behind the code.
- `reading.weakened` counts asserts in a test's own code. Moving them into a helper reads as "checks less".
- With `core/lookup` in place the map also names what a file exports and which declarations the change touches (TypeScript, JavaScript, Python).
- A batch that is merged is shown as it was handed in, from `ready.json`.
