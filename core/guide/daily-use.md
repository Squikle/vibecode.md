---
kind: start
kit: core
order: 6
answers: What do I type, what do I look at, and how do I go back?
---
# Daily use

**Type wishes into the coordinator's chat, and keep `Now.md` open beside it. That is nearly all.**

This page is about new vibecode, also called the new core. The commands of the older kit: [the older kit](older-kit.md).

## Open the project

Type `vibecode` in its folder, pick the project under the start picture, and OpenCode opens with your last coordinator chat. `vibecode --new` begins a new one; so does the first start. Chats from other coding tools do not go on in the core.

## Which setup does this chat have?

**There is one OpenCode, your normal one. The folder decides:** a chat gets the setup that lies in its project's folder. So two tabs side by side can have two setups.

- **You want new vibecode, the lightweight one:** open a project that the menu calls `new vibecode`.
- **You want the older kit:** open one that it calls `old vibecode`.
- **You want plain OpenCode:** type `opencode` in a folder that has neither.
- **You want to change a project's setup:** [set it up](start-here.md#start-a-new-project), or [move it from the older kit](older-kit.md#move-a-project-to-new-vibecode).

| The folder has | The `vibecode` menu says | Under the input of the chat |
|---|---|---|
| new vibecode, the new core | `◆ new vibecode` | `◆ vibecode` before the path, in a narrow window only `◆` |
| old vibecode, the older kit | `old vibecode` | no sign |
| neither: plain OpenCode | `no vibecode yet: set it up here`, for the folder you are in. Others are not listed | no sign |

The sign follows the tab you look at. Only an OpenCode you started without `vibecode`, in a folder without new vibecode, shows it nowhere.

## Say it in the chat

| You want | You type |
|---|---|
| something built or changed | your wish, in your own words. Several at once are fine |
| to say what all the work is for | `the goal is ...`. It then stands on top of every order an agent gets and of each chat you open with vibecode, and comes back after a chat was shortened |
| to answer question 1 on the page | `1 ok`, or `1` and your own words |
| to publish finished work | `ship it` |
| the same as a plain `git push` | `push it`, and nothing else in that message. What goes out is tested, reviewed and looked through for keys |
| to stop a job | say so. The work is kept |
| to restart OpenCode | `restart OpenCode`. You hear what it cuts, and afterwards everybody goes on |
| to have the guards tried | `/audit security`: a free check, then it asks whether the security role looks closer |
| to know more | ask. The chat knows more than the page |

## Ask about vibecode itself

"Why does this job stand?", "can it do X?", "I want it to work another way": the vibecode expert looks it up and names the place.

- **In a chat of its own:** open a new chat, type `/agents`, pick `vibecode-expert`, ask. The line under the input must say `Opus 5.6`, or the model you chose for it: another name means that OpenCode does not have that model and took one of its own.
- **Or ask the coordinator.** It passes the question on, and the answer comes into its chat. None came? Ask in a chat of its own: nothing watches over the expert.
- **It builds nothing.** A plan of its lies in `.work/<job>/brief.md`: tell the coordinator to start it.

## Read `Now.md`

It lies in `.vibecode/.work/vault/live/` of your project.

| Section | Means |
|---|---|
| **Good until ...** | after this time the page is old: the clock has stopped |
| **Waits on you** | only you can answer. At most the step it asks about waits, all else goes on |
| **Went on without your answer** | the job is in, with the choice it named. For 7 days you can still say otherwise |
| **Moving** | is being built or checked |
| **Stuck** | failed twice: the coordinator decides, not you. Or you stopped it: write in its chat to go on |
| **In line** | starts by itself, and says after what |
| **Merged today: try it** | is in your project now, with one line on how to see it |

## The few commands

In the project's hidden folder, `.vibecode`: every path of the kit on these pages begins there. `kit` stands for `python -I -X utf8 tools/kit/kit.py` (on macOS `python3`).

| Command | Does |
|---|---|
| `kit view` | writes `Now.md` now, and prints where it is. With `--print` it also says what waits on you, right there |
| `kit menu` | your settings on one screen |
| `kit waits` | who waits for a used-up limit or a provider that is away, and until when. `kit waits go` asks at once |
| `kit status` | is the kit itself whole? |
| `kit settings back` | the project's settings, `.kit/kit.json`, as they were last saved. What stood there is kept. The coordinator runs it by itself when something wrote over them, and tells you |
| `kit tick once` | gives the clock a push, and says what is wrong with it |
| `kit tick mode all off` | pause. With `live` it goes on |

## Settings

`kit menu`: arrows to choose and change, Enter to save, `q` to leave.

| Setting | At the start | Means |
|---|---|---|
| **Builders at once** | 4 | how many jobs are built side by side |
| **Strongest model** | no limit | no agent starts on a stronger one |
| **Folder of the page** | `.work/vault` | where `Now.md` lies, in its folder `live` |
| **Finished work** | ships when you say so | or ships by itself once tested |

You can also say it in the chat: "up to 2 at once". Your tests are in `.kit/ci.json`, the project's other settings in `.kit/kit.json`.

## In your own terminal

- **Your own commits on `main` go through,** as before. Commit them soon: an open edit holds up a job that changes the same file.
- **Merging code into `main`, resetting it or changing its last commit is refused,** for the owner too. The guard cannot tell them from an agent there. If the owner means it, they set `VIBECODE_MAIN=1` for that one command.

## Update the kit

From your copy of the kit, `<kit>`, after you fetched the newest version:

```
python -I -X utf8 <kit>/core/kit.py deploy <project>
```

It becomes a job of its own: tested and reviewed, then merged.

## Going back

**The whole kit out.** Look first, then the same without `--dry-run`:

```
python -I -X utf8 <kit>/core/kit.py deploy <project> --remove --dry-run
```

- Your work stays, and so do the reports in `.work/`.
- It needs OpenCode running and no open job.
- It is refused while an open edit of yours is in a file it changes. Nothing has happened then.
- **Had the older kit before?** This does not bring it back. Its files left your project in one commit, which `git revert` brings back.

**Only one finished job back.** Tell the coordinator to undo it. That is a new job, tested like any other.

**An older version of the core.** `deploy <project> --from <older commit>`. A commit or a folder that is not from your own clone of vibecode needs your words, as it runs at once.

Next: [Known faults](known-faults.md), once.
