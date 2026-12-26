---
kind: start
kit: both
order: 1
answers: What is vibecode, and which of its two kits do I take?
---
# Start here

**You tell one chat what you want. Agents build it, test it and review it, and it lands in your project. You decide what is wanted and what gets published.**

There are two kits in this repository. **A project takes one of them, never both.**

| | New vibecode (the new core) | Old vibecode (the older kit) |
|---|---|---|
| **The `vibecode` menu says** | `◆ new vibecode` | `old vibecode` |
| **Take it when** | you want the short way | you want tests at night, which run once a timer is set up for them |
| **Works in** | OpenCode | OpenCode |
| **Who works for you** | coordinator, builder and reviewer; for bigger wishes also roles that plan, design, research and check. One explains vibecode | about 12 roles |
| **What moves the work on** | plain code | mostly the coordinator, helped by scripts |
| **You look at** | one page, `Now.md` | the coordinator's chat, and a vault of your docs |
| **How far it is** | new since 3.0.0; `kit status` shows its version | used for longer |

**My pick:** take new vibecode. A project on the older kit is moved by its own coordinator: [how to move](move.md).

OpenCode itself is the same for both. Which one a chat has: [Daily use](daily-use.md#which-setup-does-this-chat-have).

## Start a new project

1. Make a folder for it, open a terminal there and type `vibecode`.
2. Pick `no vibecode yet: set it up here`. It takes about a minute. All of it lies in one hidden folder, `.vibecode`, which your git passes over.
3. OpenCode opens. The line under the input must say `Coordinator`; if not, press Shift+Tab until it does. Say what you want, and **in the same first message which command runs your tests,** `npm test` for example, or that there are none yet: until the coordinator knows that, no job lands.

| The folder | What happens |
|---|---|
| is empty | it is set up at once, git too |
| has files and a commit on `main` | it says what it will add, and asks once. Your files stay as they are |
| has files and no commit | nothing is written. It prints the four lines to type first: new vibecode works on what is committed |
| is on a branch without a commit, while other branches have some | nothing is written. It prints how to go back to the branch with your work: `git switch main` |
| is empty, but its git still holds staged files | nothing is written. It prints how to bring them back, `git restore .`, or how to forget them |

**Your project is an app you keep open?** Ask the coordinator: "restart my app after each merge, and let it tell its version". Then you always know what you look at: [app](parts/app.md).

It is stopped half way? Type `vibecode` there again, and it goes on. For old vibecode: `vibecode --env opencode` in that folder.

## The same by hand

Needs OpenCode running, git, Python, Node.js, and a git project with a commit on `main`. The exact versions stand in [the core's README](../README.md).

`<kit>` is your copy of this repository. On macOS write `python3` for `python`.

1. **Look first.** Nothing is written:
   ```
   python -I -X utf8 <kit>/core/kit.py deploy <project> --dry-run
   ```
2. **Put it in.** The same line without `--dry-run`. It makes the hidden folder `.vibecode`, with a git of its own.
3. **Switch it on.** In `<project>/.vibecode`:
   ```
   python -I -X utf8 tools/kit/kit.py tick mode all live
   ```
4. **Open the project and say what you want.** Type `vibecode` in its folder, pick the project under the start picture, and OpenCode opens. The line under the input must say `Coordinator`; if not, press Shift+Tab until it does.

   **Say in your first message which command runs your tests,** or that there are none yet. The coordinator enters it in `.kit/ci.json` by a small job. By hand you cannot commit that file: in `.vibecode` the guard lets only docs onto `main` that way.

   The first time the chat is new. After that your last coordinator chat opens again; `vibecode --new` begins a new one. The project's files and history are the same.

No `vibecode` command yet? It is put in once: [the main README](https://github.com/Squikle/vibecode.md/blob/main/README.md).

The project has the older kit? Not these steps, but [the move](older-kit.md#move-a-project-to-new-vibecode).

The older kit is put in another way: [the older kit](older-kit.md).

## Then read

| You want to know | Page |
|---|---|
| what happens after you typed a wish | [From a wish to main](from-wish-to-main.md) |
| what is new, and what it cannot do yet | [What changed](what-changed.md) |
| the few commands you need | [Daily use](daily-use.md) |
| what is broken today | [Known faults](known-faults.md) |
| what may be deleted, and how | [Clean up](clean-up.md) |
| what one part does | [The parts](the-parts.md) |
| what a word means | [Words](words.md) |

Checked against version 3.1.0.
