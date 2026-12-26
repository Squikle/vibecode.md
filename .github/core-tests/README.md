# The tests of `core/` on GitHub's machines

Only for this repository; no project gets it. All of `core` on Windows takes about 15 minutes there, over 2 hours on one computer. A run is public while it lasts.

## Once
1. The owner's yes, in their words. Nothing goes out without it.
2. A public repository of its own, no fork: `gh repo create <owner>/<name> --public --add-readme`. It can be deleted whole, a branch in this one cannot. Look at the mail of its first commit.
3. `.work/core-tests.json` in the main checkout: `{"yes-given": "<their words, and when>", "repository": "<owner>/<name>", "never": ["<each private project's name>"]}`. A new private project goes in there first.

## Each time
1. `python3 -I -X utf8 .github/core-tests/send.py <commit> --look`. It must end with `nothing was sent`. Read its list: each mail, address, login and folder that is not public yet. Read the new lines too: `git diff <last commit sent> <commit>`. Any doubt: do not send. No older look counts.
2. The same without `--look`, in the background: it looks again, sends, waits, prints each file, what was not run and why, and `core of <commit>: green` or `RED`. Exit 0 green, 1 red, 2 refused.
3. The result is in `.work/core-tests/<commit>.log`, GitHub's whole log beside it as `<commit>-<run>.github.log`. The branch and the run are off GitHub then, also a red one.

## When it says something else
| It says | Do |
|---|---|
| `STILL PUBLIC` | the command that it prints |
| GitHub refuses the push for a key | never press its "allow"; take the text out |
| nothing, it was cut off; or `git push -q` failed, for it may have arrived | `gh run list -R <repository>`; save the log, `gh run delete`, and delete the branch `core-tests/...` |
| `no result after 3 h` | the same |

**Not run there:** what needs a real OpenCode, Playwright or pytest, and rows for short file names; the result names each. `--macos` adds macOS, never tried yet.

**Times:** `seconds.json` holds how long each file took; a part is cut by it. A file it does not know counts as 60 s. **Parts:** `parts.py`; a file longer than a part's share is cut by its tests.
