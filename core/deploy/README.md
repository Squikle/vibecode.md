# deploy: one copy of the kit in a project

| File | What |
|---|---|
| `deploy.py` | `kit deploy <project> [--from <sha or folder>] [--dry-run]` |
| `remove.py` | `kit deploy <project> --remove [--back <commit>] [--dry-run]` |
| `back.py` | its commit: the kit and the change before it undone as one merge |
| `move.py` | `kit move <project> [--dry-run] [--leave-chats] [--model <role>=<provider>/<id>#<effort>] [--with <branch>] [--off "<name>"] [--keep "<name>"] [--past-hook <hook>] [--undo]`: the look before a project leaves the older kit; the move goes by [`guide/move.md`](../guide/move.md) |
| `older.py` | what that kit left there: its own files, and what the owner made of them |
| `grown.py` | the same for a project that made its agents itself, before there was a kit to install |
| `once.py` | what such a project does by a timer, a git hook or a plug-in, and who does it after the move |
| `look.py` | `kit status [<project>]`: what stands on disk and in `HEAD`, against the kit's commits |
| `changed.py` | its lines `CORE`: what this project has changed of what vibecode ships, by the owner's yes |
| `stub.js` | what OpenCode loads as a plugin: one per guard, with the guard's name in it. The sign of `view/mark/` has its own, `SIGN` in `look.py` |

**`kit deploy`**
- It copies a commit of the kit, never open edits: by default the last one that changed `core/` on `main` (on `core` while `main` has none, else on `origin/main`: a clone that stands on a tag). Its `tests/` come along: the gate of a job on vibecode runs them.
- Before it writes anything it tries git, Python, the coding tool, each role's model and every guard, its `setup` too, and names each file in its way. A file the kit did not write is never replaced; a folder that is a link is refused.
- **All of it lies in `<project>/.vibecode`,** hidden and a repository of its own. The project gets one line in `.git/info/exclude`, nothing else.
- `.gitattributes` (LF for each file), `eslint.config.mjs` and `.npmignore` (the project's `eslint .` and `npm pack` pass over the folder) are written once, with the first deploy.
- First time: one commit on the `main` there, with only the kit's files in it, and `.kit/kit.json` as it lies there: a lane has only what is committed. Later an uncommitted change of that file stops the deploy: commit it, or if nobody meant that change, `kit settings back` in that project.
- Later: the batch `kit-<version>-<sha7>`; the gate tries it, the tick merges it. A version that comes back gets `-2`.
- **Cut off or refused half way: run it again.** It compares the disk and `HEAD`, commits what a run left, puts back from `HEAD` what is gone, and goes on with an open batch. One run at a time; a second one exits 3.
- `--from` a commit that no branch or tag of the kit's own clone holds, or from a folder that is no worktree of it, needs `--words "<theirs>"`, a dry run too: the guards of that copy run at once.
- A kit whose commit does not come after the one there is refused, and both are named: only `--from <that sha>` puts it in, as a batch.
- **`--dry-run`** makes the same checks, `kit roles gen` with the project's settings too, and writes nothing. It cannot know what only the real run meets: a commit that the project's own git hook refuses, or, at a later deploy, a refusal of `kit start` or `kit ready`.
- It names what of the owner's own OpenCode stays out of the chats here (plug-ins, skills, tool servers, rule files) and the one line that brings a thing back. It changes none of the owner's files.
- It ends with the rules of the tick that are off, and the command that turns them on. After a first deploy all are off.
- **The kit's own repository** takes a released copy only, `--from <release tag>`, such as `v3.0.0`: its `core/` is what is being changed there, and a fault on its `main` must not stop the chats that mend it. A branch, a commit, a folder, a beta or nothing is refused. `kit status` holds that copy against the newest release, not against `main`.

**`kit move <project> --dry-run`: the look at a project of the older kit (3.0.0-beta.31 and later) before it moves by the page [`guide/move.md`](../guide/move.md)**
- **`--dry-run` is the look:** what the owner loses, what is to be carried over by hand and where to, what stays. It writes nothing. It names files and roles, never what stands in them, and refuses where something is in the way.
- **Without `--dry-run` it refuses** and names the page: what it carries over would land in `.kit/` of the project, which the hidden folder never reads. A move that an earlier kit left half done goes back by `kit move <project> --undo`.
- **Whose a file is:** the older kit's when it reads as `tools/work/kit.json` says, or as that kit's own `roles.py gen` writes it. An edited one goes too, and the look names it with the git command that shows the edit: an old guard beside the new ones would stop the deploy.
- **To be carried over:** the owner's lines of `AGENTS.md` and of the briefs of coordinator, builder and reviewer; roles of the project's own, models, efforts, forbidden commands and the number of builders; the test parts and known red tests; the owner's keys in `.opencode/opencode.json`. A line that names a tool of the older kit is lost, and named by its number.
- **Models:** each of the new roles ends on one that OpenCode has here, or the move refuses while nothing is changed, and names the missing one, what is there and the `--model` lines to add. Where the kit's own model is there, by its own provider or by the one the older kit used, all roles start on it, and the look names whose model goes. Where it is not, coordinator, builder and reviewer each keep the model and effort they had. Another provider is never taken by itself: it may cost money. The look says for each role which provider its work goes to, and which one it went to before. A run that goes on after a cut looks again. No list of models from OpenCode: nothing is checked.
- **A test part is judged by its files:** where pytest or unittest ran test files and the move takes out every one, the part stays behind, with its known reds. One that names files of both kits comes along without the paths that go. That needs a command of which every word is known (`PLAIN` in `older.py`). Any other is a question to the owner: "I cannot tell", with what to do. So is a part whose tests name the older kit's tools.
- **Refused, and nothing changes:** work in a lane that is not in `main`, a chat at work, an open edit in a file that goes, a merge or revert half done, a file that another program holds open, a lock that a killed git left, a computer on which the new kit would not run, and an owner's git that takes no commit of the kit: no name or mail, a signature that fails, a hook for every repository that refuses (`core.hooksPath` in their own settings). **Not refused:** a git hook of the project or a file of the owner's under a name that the new kit has too, for the kit and its commits lie in the hidden folder. `--past-hook <hook>` goes with `--undo`, whose commit is one of the project.
- **The older kit's timers in OpenCode go,** and only those: that kit's whole command, this very folder and its own name must all fit. Any other that calls it is named and left alone. A way back does not make them again: it prints the command that does.

**`kit move --dry-run` for a project that made its agents itself** (`grown.py`): one whose table is `tools/coordinate/roles.json`, with agent files its own tool wrote, and no record of a kit
- **Only what this kit has under the same name goes:** the agent files of the kit's roles, and plug-ins that do what a guard does now. All tools, docs, commands and the other agent files stay, and the look says which of them no agent reads any more.
- **Each role's new text names the older one** and says that the new one holds where they differ. Models, efforts and forbidden commands go into `.kit/kit.json`; a ban that the guard cannot hold stands in the role's text. The project's own gate stays, by `"gate"`.
- **`--with <branch>`** takes a branch in the same step, prepared for the new kit: what `AGENTS.md` says from now on, `.kit/app.json`, `.kit/looks.json`, tests that judge the older agents. What it wrote in `.kit/` stands: the move only adds to `kit.json` and `briefs/`. One `--undo` takes back both.
- **Once, not twice** (`once.py`): each timer of OpenCode or of the computer, each git hook and each plug-in of the project has a row that says who does it from now on. A row switches a thing off only when this kit has the part that does it. What is in no row stops the move, by name, until the owner says `--off "<name>"` (nobody does it, or the kit does) or `--keep "<name>"` (it goes on). A timer that runs a job of the project's own stays, and its `tools/jobs/jobs.py` with it. In a project of the older kit that file goes: there the look names each such job under what is lost, with its times and its script, for nothing in this kit runs it. Never with its other words: a password may stand there.
- **Off means resting, not deleted:** a timer is paused, a task of Windows disabled, a switch in `.work/` set. `.work/kit/once.json` holds each old value, written before the change.
- **`--undo` works after the move too,** and after one that was cut off anywhere: files, timers, switches, git hooks and the owner's page are as they were. A thing the owner changed since stays changed. If a timer is gone, the answer says so, with its times and its script; what it ran stands whole in `.work/kit/once-gone.json`. No answer shows a timer's whole command: a password may stand there.
- **macOS:** a program of `launchd` or `cron` can only be kept, or taken out by hand.

**`kit deploy <project> --remove [--back <commit>] [--dry-run]`: the whole way back, in one command**
- Call the `kit.py` of the kit's folder. OpenCode runs, and no batch is open.
- **The kit lies in `.vibecode`, as it does since 3.0.0:** no commit of the project put it in, so none is undone. The timer and the kit's git hooks go; the folder is the owner's to delete. `--back <commit>` is refused, and the answer has the `git revert` that brings an older kit's files back and leaves every later job. The next three points, and the last one, are for a kit in the project's own git.
- **Where to:** the tag `before-core`, set before the change to this kit. What was committed between it and the first deploy is undone together with the kit, and named. `--back` names another commit; `--back HEAD` takes out the kit alone. Without a tag the kit alone goes too, and the answer says that the change stays in.
- **An older kit was here** (`tools/work/main_hook.mjs`) and would not come back, as the tag is missing or stands too late: refused, with the commit to go back to. git cannot tell a late tag from a right one where that kit went long before the change: `--back before-core` says that the tag is right. If the older kit is not back then, the answer says so and prints the whole line that brings it, its git hooks too, for the case that it did not go on purpose. A git hook of it that stays out is named. Once this kit is out by any `--back`, the plain line says `no kit in`.
- **`kit move` stopped or was cut off while the kit came in,** or between its two commits: no run goes on any more; the same line takes out what was written and brings the older kit back.
- **A change by hand before the kit is in, the kit is not** (`kit deploy` was refused): it names the commits since the tag, and the `git revert` that undoes them. The owner gives that command: some of them may be the owner's own. `--back HEAD` is the end of it.
- **One commit, or nothing changes.** git works the result out first, as a merge (`back.py`). Later work stays. No history is rewritten, nothing is pushed.
- Refused, each with its files and the next command: an open or staged edit in a file it changes, later work on the same lines, a revert, merge or rebase half done. An edit in a file that git was told not to show (`skip-worktree`, `assume-unchanged`) counts too, and a `skip-worktree` file that would be taken out is refused, as git would stop at it. Other open edits stay as they are.
- It removes the timer and its session, the stubs, the agent files, `tools/kit/`, empty `.kit/` files and the kit's git hooks.
- **Only what is byte for byte the kit's goes** (line ends aside). What someone changed stays and is named. A changed stub stops the run at once: left alone, it would refuse every command.
- **A git hook** is the kit's only when it reads as some version of the kit wrote it. The one before it, or the older kit's, takes its place in one step. Where a version of the kit's `main_hook.mjs` does not load and a hook with the kit's mark is not known, it refuses before it changes anything. With lines added below, it is kept as `<name>.kit-removed`. Any other is left alone, and so is a hooks folder in the project outside `.git`, such as `.husky/`. In a folder that other projects share (a global `core.hooksPath`, where v3.0.0 wrote its hooks) only the kit's go out.
- `.work/` stays: it holds the records and reports. So does the copy of the notes in `~/.vibecode-notes/`, which is named (`../branch/backup.py`). Where no `.gitignore` of the project hides it, it gets one of its own; `kit deploy` does the same for a first worktree that is not `main`.
- Cut off half way: run it again. If git then names an `index.lock`, a git was killed there or is still at work. First ask whether a commit message is open in the main checkout, also in a container: without its lock that commit lands with an old index. If none is: `kit drop --lock <name>`, the name from inside `.git/`, such as `index.lock`; the same line every 5 minutes until it removes the lock, at the third look, 10 minutes after the first. Where the kit is out already and has no such command: delete the file once it has stood unchanged for 10 minutes.
- **A server squashed the merge that brought the kit in:** give the commit before it, `--back "$(git log -1 --format=%p --diff-filter=A -- tools/kit/manifest.json)"`. Without it, what others merged in between goes too.

**`kit status`** (the tick runs it every 5 minutes)

| Line | Exit | Meaning |
|---|---|---|
| `KIT <v> in sync` | 0 | the copy is the newest commit of the kit's branch; in the kit's own repository: the newest release |
| `KIT <v> behind <w>` | 0 | it is an older commit of that branch; `<w>` carries a sha when the version is the same |
| `KIT <v> not proven: <why>` | 0 | it fits its own manifest, and no more is known: a second machine, or a kit commit that is not merged |
| `KIT edited: <files>` | 1 | changed, gone or added by hand, on disk or staged. An agent file after a change of `roles` in `.kit/kit.json`, `.opencode/opencode.jsonc` after one of `let_in` or `keep_out` there, or `.opencode/opencode.jsonc` after a change of the addresses, or of the plug-ins switched off, in your own settings of OpenCode: `kit roles gen`, then `kit deploy`, which commits it |
| `KIT not committed: <files>` | 1 | taken out of the index, or a deploy was cut off or failed half way: run `kit deploy` again |
| `KIT guard not loaded: <names>` | 1 | as a second line; only for the main checkout, and only while the coding tool runs. Every `kit deploy` ends with the same look and the same exit |
| `KIT the coding tool is closed: ...` | 0 | nothing else is asked of it, for a call would start it |
| `KIT clock stands still since <when>: ...`, or `never ran` | 0 | no good round for 15 minutes, though the coding tool is open. The tick asks for this look itself, so the line fails nothing |
| `KIT home-out not loaded: ...` | 0 | the same look: `core/guard/home-out.js` is no guard, so nothing is refused, but the owner's own rule files and skills come in |
| `CORE changed here: <n>`, then one line each | 0 | what this project has changed of what vibecode ships, by the owner's yes (`../branch/README.md`): the day, the job, what, their words, how it is taken back. `look again`: made under another version |
| `WEAKER <role> runs on <model>, effort <effort>, ...` | 0 | a role that judges the work of others runs weaker than vibecode ships it, by whatever way that came: with the owner's words, where `kit owner role` set it |

**Traps**
- The import in the stub must be plain text. With a path put together at run time, OpenCode loads a changed guard only at its next start.
- A plugin whose `setup` throws loses its hooks. So the stub catches that, refuses by itself and adds a command `<guard>-refusing`, the only sign `guards()` can see.
- The copy in a lane is written by the lane's own `kit roles gen`: called as `kit`, the main checkout's older one would run. `status` runs it too and catches `common.write`: a role file written in another way is not seen.
- A `python` that is the Windows store's stub exists, answers nothing and fails. So `python` is run, not looked up.
