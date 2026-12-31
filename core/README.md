# core: the new kit, for OpenCode

You tell one chat what you want. Its agent, the coordinator, turns each wish into a batch: a builder makes it in a git worktree of its own, your project's tests run on that exact commit, a second session reviews it, and it goes into your local `main`. Plain code moves each batch on, so no model waits or polls. One page, `Now.md`, says what is done, what moves and what waits on you. Guards refuse the agents commands that lose work or show secrets, and nothing is pushed until you say so.

**It came out with 3.0.0.** `VERSION` holds the number of the release; in 3.0.0 it still had one of its own, 0.1.0. It works with OpenCode only; the older kit lies in `skills/vibecode` ([README](https://github.com/Squikle/vibecode.md/blob/main/README.md)). One project takes one of the two.

**It needs** git 2.38, Python 3.10, Node.js 20, OpenCode 2.4.1, each that or newer, and a git project with a commit on `main`. Its roles run on Claude models, named in `roles/models.json`; if your OpenCode has them under other names, tell the coordinator: they go under `models` in the project's `.kit/kit.json` ([roles](roles/README.md)).

**Try it**, with OpenCode running. `<kit>` is your clone of this repository; on Windows write `python` for `python3`.

1. Look first, nothing is written: `python3 -I -X utf8 <kit>/core/kit.py deploy <project> --dry-run`
2. Put it in: the same line without `--dry-run`. All of it lies in the hidden folder `<project>/.vibecode`; the project's git does not see it.
3. In `<project>/.vibecode`, let it work by itself: `python3 -I -X utf8 tools/kit/kit.py tick mode all live`
4. Open OpenCode there and say what you want, and which command runs your tests: the coordinator enters it in `.kit/ci.json` by a small job. The line under the input says `Coordinator`; if not, press Shift+Tab until it does.

**A project of the older kit** (`tools/work/kit.json` is there): not steps 1 to 3. Its own coordinator moves it, by a page: [move a project](guide/move.md).

**See how it stands:** `python3 -I -X utf8 <kit>/core/kit.py status <project>`; `python3 -I -X utf8 tools/kit/kit.py view` in `<project>/.vibecode` writes `Now.md` and prints its path.

**The license:** free to use, also at work, and to change for yourself; no product that competes with vibecode.md, neither out of it nor made with it. The terms: [LICENSE](LICENSE).

**Take it out again:** `python3 -I -X utf8 <kit>/core/kit.py deploy <project> --remove` ends its timer in OpenCode. Your code and all that landed stay. The plans, records and open jobs lie in `<project>/.vibecode`: save what you want to keep, then delete it.

**Your server takes no push to `main`** (a protected branch: every change is a merge request)? You push branches, the kit does the rest. **Let the server take each merge request as a merge commit or a squash, not as a rebase:** after that, later requests clash with the first ones. A server that allows nothing but a rebase is not supported.

1. **The way in, once:** `git pull --ff-only`, then steps 2 to 4 of "Try it". Tell the coordinator that your server takes merge requests only: it sets `ship` to `request`. From the older kit, the move: what it changed in your project goes out by `git push origin main:add-kit` in the project's own folder and a merge request; once that is in, `python3 -I -X utf8 tools/kit/kit.py pull`.
2. **From then on:** finished work goes into your local `main` by itself and is tested there together. `Now.md` shows the line to push. Open the merge request, and once it is in, tell the coordinator. The kit takes the server's `main` in and keeps what was finished meanwhile.
   **Or let the coordinator send it:** say so in its chat, once for each project (`send`, off until then). It pushes what is tested and reviewed to a branch of its own, `kit-work-<your name>`, and opens the merge request with `gh` or `glab` where one is signed in, else it gives you the link. One request at a time: new work joins the open one, and its text says so. Never `main`, never by force, and merging stays with people.
3. **Rather one merge request for each job?** `python3 -I -X utf8 tools/kit/kit.py tick mode merge off`. `Now.md` then shows a line for each finished job, which the owner pushes, and nothing is merged on this machine.
4. **Out again** (the push, the pull and the reset are the owner's to run): first `--remove --dry-run`. Does its line `undone with it` name a colleague's commit (it can where the tag `before-core` stands)? Then add `--back HEAD`, or that work goes too. `git push origin main:remove-kit`, a merge request, `git pull --no-rebase --no-edit`. After a squash one step more, or your next `git pull` fails: does `git diff origin/main` print nothing? Then `git reset --keep origin/main`.
   **Did you bring the older kit back by a `git revert`?** Its git hooks refuse this pull and this reset unless `VIBECODE_MAIN` is `1`. The owner runs these lines; in them it is, for that one command:
   - macOS, Linux: `VIBECODE_MAIN=1 git pull --no-rebase --no-edit`; the step after a squash: `VIBECODE_MAIN=1 git reset --keep origin/main`
   - PowerShell: `$env:VIBECODE_MAIN='1'; git pull --no-rebase --no-edit; $env:VIBECODE_MAIN=$null`; the step after a squash: `$env:VIBECODE_MAIN='1'; git reset --keep origin/main; $env:VIBECODE_MAIN=$null`

**Its tests:** `python3 -I -X utf8 <kit>/core/kit.py selftest`; its last line says how long it took; one part: `selftest find`, about 1 minute; single tests by their names: `selftest branch test_a test_b`. Three tests are one process, and as many of those run side by side as the computer has processors, less one of every 20 for you, but four at least.

| Folder | Holds |
|---|---|
| [`app/`](app/README.md) | the owner's app follows `main` |
| [`branch/`](branch/README.md) | a batch from its start to the merge |
| [`deploy/`](deploy/README.md) | the copy in a project: put in, renewed, taken out |
| [`design/`](design/README.md) | the collected rules of design |
| [`docs/`](docs/README.md) | names docs that rot, and shows each setting |
| [`engine/`](engine/README.md) | all that talks to OpenCode |
| [`find/`](find/README.md) | a search in the project's chats, docs and reports |
| [`follow/`](follow/README.md) | a second computer has the newest merged version |
| [`gate/`](gate/README.md) | the project's tests on an exact commit, and the push |
| [`guard/`](guard/README.md) | what no agent may do |
| [`guide/`](guide/start-here.md) | vibecode in plain words, for the owner and for `vibecode-expert` |
| [`owed/`](owed/README.md) | what you approved or asked for, until it is proved that you have it |
| [`pack/`](pack/README.md) | a change in one file, for its reviewer |
| [`pictures/`](pictures/README.md) | a look is measured |
| [`lesson/`](lesson/README.md) | what went wrong once, written down to be looked up |
| [`lookup/`](lookup/README.md) | finding code and running a test, with short answers |
| [`plan/`](plan/README.md) | wishes in order, specs, decisions |
| [`preview/`](preview/README.md) | work that is not merged, in the browser |
| [`prove/`](prove/README.md) | is a new test red without the change? |
| [`pulls/`](pulls/README.md) | changes that other people offer, on the owner's word alone |
| [`relate/`](relate/README.md) | what belongs to what |
| [`restart/`](restart/README.md) | OpenCode restarts, and everybody goes on where they stood |
| [`roles/`](roles/README.md) | each role: its brief, model and rights |
| [`tally/`](tally/README.md) | what the work cost, how long it takes, who is at work |
| [`habits/`](habits/README.md) | what the agents waste or do again and again |
| [`watch/`](watch/README.md) | what stands still, and what was set aside |
| `tests/` | the parts together: jobs from the wish to the merge, in a made-up project |
| [`tick/`](tick/README.md) | what is due happens by itself |
| [`view/`](view/README.md) | `Now.md`, your settings, your answers |
| [`walk/`](walk/README.md) | the steps to try are tried in a browser first |
| [`warm/`](warm/README.md) | how old and how long each agent's chat is |

**More folders come one after the other.** [What each is for](guide/the-parts.md#parts-that-help). The commands planned so far stand in `kit.py` already. Until a folder has its `cli.py`, the command ends with `not built` and exit code 2, and `kit --help` lists it so.

**A new command** is one line in `PARTS` of `kit.py`, in its place in the alphabet. The list is open: whoever builds a command adds its line in the same branch.

**The project's own docs** (backlog, decisions, specs) stand in `docs/`. Another folder: `"docs_folder": "notes/"` in `.kit/kit.json`, for instance where `docs/` is a website. No docs in git at all: `".work/docs/"`. A folder outside the project is refused. A part asks `common.docs("specs", "a.md")` for the path and never writes `docs/` itself.

**A new part** is a folder with `cli.py` (`main(argv)`; `argv[0]` is the command; the exit codes stand in `kit.py`), a `README.md`, `tests/test_<name>.py`, and, if the user meets it, a page `guide/parts/<part>.md`. It needs no `__init__.py`: `kit.py` sees to it that an installed package of the same name does not win.
