# core: a new, smaller kit, for OpenCode

You tell one chat what you want. Its agent, the coordinator, turns each wish into a batch: a builder makes it in a git worktree of its own, your project's tests run on that exact commit, a second session reviews it, and it goes into your local `main`. Plain code moves each batch on, so no model waits or polls. One page, `Now.md`, says what is done, what moves and what waits on you. Guards refuse the agents commands that lose work or show secrets, and nothing is pushed until you say so.

**It is early: version 0.1.0** (`VERSION`), with a number of its own, and it works with OpenCode only. For everything else, and for a kit that has been used for longer, install the one in `skills/vibecode` ([README](../README.md)). One project takes one of the two.

**It needs** git 2.38, Python 3.10, Node.js 20, OpenCode 2.4.1, each that or newer, and a git project with a commit on `main`. Its roles run on Claude models, named in `roles/models.json`; if your OpenCode has them under other names, put those under `models` in the project's `.kit/kit.json` ([roles](roles/README.md)).

**Try it**, with OpenCode running. `<kit>` is your clone of this repository; on Windows write `python` for `python3`.

1. Look first, nothing is written: `python3 -I -X utf8 <kit>/core/kit.py deploy <project> --dry-run`
2. Put it in, as one commit on the project's `main`: the same line without `--dry-run`.
3. Name your tests in `<project>/.kit/ci.json` and commit it: `{"parts": [{"name": "tests", "cmd": "<the command that runs them>"}]}`
4. In the project's folder, let it work by itself: `python3 -I -X utf8 tools/kit/kit.py tick mode all live`
5. Open OpenCode there and say what you want. The line under the input says `Coordinator`; if not, press Shift+Tab until it does.

**A project of the older kit** (`tools/work/kit.json` is there): not steps 1 to 4, but one command that does it all. Look first: `python3 -I -X utf8 <kit>/core/kit.py move <project> --dry-run`, then the same without `--dry-run`. [What it does](deploy/README.md).

**The server refuses a push to `main`:** after step 2 or the move, `git push origin main:new-kit` and a merge request. Once it is merged with a merge commit: `git pull --ff-only`. After a squash local `main` has to be set to the server's, which throws away open edits and commits that are only there: sh `git fetch && VIBECODE_MAIN=1 git reset --hard origin/main`; PowerShell `git fetch; $env:VIBECODE_MAIN='1'; git reset --hard origin/main; $env:VIBECODE_MAIN=$null`. Finished work goes the same way, as `main:work-1`; do not say "ship it".

**See how it stands:** `python3 -I -X utf8 <kit>/core/kit.py status <project>`; `python3 -I -X utf8 tools/kit/kit.py view` in the project writes `Now.md` and prints its path.

**Take it out again:** `python3 -I -X utf8 <kit>/core/kit.py deploy <project> --remove` (`--dry-run` shows what would go). One new commit; your work stays, and so do its records in `.work/`. A project that came by `kit move` gets its older kit back; one moved by hand: read [deploy](deploy/README.md) first, on the tag `before-core`.

**Its tests:** `python3 -I -X utf8 <kit>/core/kit.py selftest`, 10 minutes or more; one part: `selftest find`, about 1 minute.

| Folder | Holds |
|---|---|
| [`branch/`](branch/README.md) | a batch from its start to the merge |
| [`deploy/`](deploy/README.md) | the copy in a project: put in, renewed, taken out |
| [`engine/`](engine/README.md) | all that talks to OpenCode |
| [`find/`](find/README.md) | a search in the project's chats, docs and reports |
| [`gate/`](gate/README.md) | the project's tests on an exact commit, and the push |
| [`guard/`](guard/README.md) | what no agent may do |
| [`roles/`](roles/README.md) | coordinator, builder, reviewer: their briefs, models and rights |
| `tests/` | the parts together: jobs from the wish to the merge, in a made-up project |
| [`tick/`](tick/README.md) | what is due happens by itself |
| [`view/`](view/README.md) | `Now.md`, your settings, your answers |
