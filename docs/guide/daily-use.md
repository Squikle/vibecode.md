---
kind: start
kit: core
order: 6
answers: What do I type, what do I look at, and how do I go back?
---
# Daily use

**Type wishes into the coordinator's chat, and keep `Now.md` open beside it. That is nearly all.**

This page is about the new core. The commands of the older kit: [the older kit](older-kit.md).

## Open the project

Type `vibecode` in its folder, pick the project under the start picture, then OpenCode. The chat there is new, the project's files and history are the same, and chats from pi or Claude Code do not go on in the core.

## Say it in the chat

| You want | You type |
|---|---|
| something built or changed | your wish, in your own words. Several at once are fine |
| to answer question 1 on the page | `1 ok`, or `1` and your own words |
| to publish finished work | `ship it` |
| to allow that old tests go | `yes, delete them` |
| to stop a job | say so. The work is kept |
| to know more | ask. The chat knows more than the page |

## Read `Now.md`

It lies in `.work/vault/live/` of your project.

| Section | Means |
|---|---|
| **Good until ...** | after this time the page is old: the clock has stopped |
| **Waits on you** | only you can answer. A question that has a choice does not hold anything up |
| **Moving** | is being built or checked |
| **Stuck** | failed twice. The coordinator decides, not you |
| **In line** | starts by itself, and says after what |
| **Merged today: try it** | is in your project now, with one line on how to see it |

## The few commands

In the project's folder. `kit` stands for `python -I -X utf8 tools/kit/kit.py` (on macOS `python3`).

| Command | Does |
|---|---|
| `kit view` | writes `Now.md` now, and prints where it is |
| `kit menu` | your settings on one screen |
| `kit status` | is the kit itself whole? |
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
- **Merging code into `main`, resetting it or changing its last commit is refused,** for you too. The guard cannot tell you from an agent there. If you mean it, set `VIBECODE_MAIN=1` for that one command.

## Update the kit

From your copy of the kit, `<kit>`, after you fetched the newest version:

```
python -I -X utf8 <kit>/core/kit.py deploy <project>
```

It becomes a job of its own: tested, then merged.

## Going back

**The whole kit out.** Look first, then the same without `--dry-run`:

```
python -I -X utf8 <kit>/core/kit.py deploy <project> --remove --dry-run
```

- Your work stays, and so do the reports in `.work/`.
- It needs OpenCode running and no open job.
- It is refused while an open edit of yours is in a file it changes. Nothing has happened then.
- **Had the older kit before?** It comes back too, if the tag `before-core` was set in time: [deploy](parts/deploy.md).

**Only one finished job back.** Tell the coordinator to undo it. That is a new job, tested like any other.

**An older version of the core.** `deploy <project> --from <older commit>`.

Next: [Known faults](known-faults.md), once.
