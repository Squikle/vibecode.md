---
kind: start
kit: both
order: 1
answers: What is vibecode, and which of its two kits do I take?
---
# Start here

**You tell one chat what you want. Agents build it, test it and review it, and it lands in your project. You decide what is wanted and what gets published.**

There are two kits in this repository. **A project takes one of them, never both.**

| | The new core | The older kit |
|---|---|---|
| **Take it when** | you use OpenCode and want the short way | you need planning roles, or work in Claude Code or pi |
| **Works in** | OpenCode only | OpenCode, Claude Code, pi |
| **Who works for you** | 3 roles: coordinator, builder, reviewer | about 12 roles, more of them for planning |
| **What moves the work on** | plain code | mostly the coordinator, helped by scripts |
| **You look at** | one page, `Now.md` | the coordinator's chat, and a vault of your docs |
| **How far it is** | early, version 0.1.0 | used for longer, version 3 beta |

**My pick:** a small or new project on OpenCode takes the new core. A project that already runs well on the older kit stays there until you need something from the core: no command moves it over for you.

## Put the core into a project

Needs OpenCode running, git, Python, Node.js, and a git project with a commit on `main`. The exact versions stand in [the core's README](../../core/README.md).

`<kit>` is your copy of this repository. On macOS write `python3` for `python`.

1. **Look first.** Nothing is written:
   ```
   python -I -X utf8 <kit>/core/kit.py deploy <project> --dry-run
   ```
2. **Put it in.** The same line without `--dry-run`. It makes one commit.
3. **Name your tests** in `<project>/.kit/ci.json`, and commit that file:
   ```
   {"parts": [{"name": "tests", "cmd": "<the command that runs your tests>"}]}
   ```
4. **Switch it on.** In the project's folder:
   ```
   python -I -X utf8 tools/kit/kit.py tick mode all live
   ```
5. **Open the project and say what you want.** Type `vibecode` in its folder, pick the project under the start picture, then OpenCode. The line under the input must say `Coordinator`; if not, press Shift+Tab until it does.

   The chat there is new, the project's files and history are the same, and chats from pi or Claude Code do not go on in the core.

No `vibecode` command yet? It is put in once: [the main README](../../README.md).

The project had the older kit before? Read [deploy](parts/deploy.md) first: one git tag decides whether the way back works.

The older kit is put in another way: [the older kit](older-kit.md).

## Then read

| You want to know | Page |
|---|---|
| what happens after you typed a wish | [From a wish to main](from-wish-to-main.md) |
| what is new, and what it cannot do yet | [What changed](what-changed.md) |
| the few commands you need | [Daily use](daily-use.md) |
| what is broken today | [Known faults](known-faults.md) |
| what one part does | [The parts](the-parts.md) |
| what a word means | [Words](words.md) |

Checked against version 3.0.0-beta.35, core 0.1.0.
