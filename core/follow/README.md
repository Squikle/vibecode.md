# follow: a second computer has the newest merged version

What is merged here goes to the branch `lts` of the second computer's repository by itself. Off until this machine names a place. `lts` is written by this part alone: nobody works on it.

| Command | Does |
|---|---|
| `kit follow kick` | sends in the background what a place has not been offered yet, and returns at once. The tick does the same after a merge, and each hour while a place has not got it |
| `kit follow run` | sends now, and says for each place whether it has the newest; exit 1 when one has not |
| `kit follow run --dry` | the setting and the exact pushes; sends nothing |
| `kit follow status` | the same lines as `run`, from the last try |

**Switch it on.** Only the owner does it, or their own `build` chat when they ask there: from then on the project's code leaves this machine at each merge. A place is one of this project's git remotes and nothing else: no pull brings a remote, nor this setting.

1. Here: `git remote add <name> <path or URL of the repository there>`, and in `.git/vibecode/machine.json`, git's own folder, where no pull writes: `"lts": {"to": ["<name>"]}`. An older `.work/ci/machine.json` is not read: `kit gate take-over` shows it, and with `--yes`, which no agent runs but the owner's `build` chat, when they ask there, moves it, once. An entry in it with a path or a URL needs the `git remote add` first.
2. `kit follow run`: the branch `lts` is there from now on.
3. On the second computer, when its folder is to change by itself, once, by the owner, in a terminal: `git switch lts` and `git config receive.denyCurrentBranch updateInstead`. Without this git refuses a push to the branch that is open there. Git then leaves a folder with uncommitted work alone, with one exception, the same as in `git pull`: a file there that `.gitignore` names is replaced when `main` brings one of that name.

**What it never does:** push by force, push to another branch than `lts`, fetch, merge, or change anything on the second computer that git itself would not take. It sends `main` as it is, also while the tests of everything together still run.

| It says | Do |
|---|---|
| commits that main lacks | somebody committed on `lts` there: bring that into `main` as a batch, then `kit follow run` |
| changed and not committed | the owner commits or undoes those files there, then `kit follow run` |
| open there and takes no push | step 3 above |
| git says ... | it is off, asleep or refuses, or wants a login or does not know the host's key. `kit follow` never asks for a login or a key, unless you set an ssh command of your own that does: `git ls-remote <place>` by hand shows it. It is tried again each hour and at the next merge; at once: `kit follow run` |

A place that fails for 15 minutes is told to the coordinator once and stands in `Now.md` until it is good. The other places get theirs all the same. What was sent last: `.work/kit/follow.json`; if it is lost, that costs one more push.

Tests: `kit selftest follow`, with repositories in one scratch folder.
