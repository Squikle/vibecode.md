# restart: OpenCode restarts, and everybody goes on where they stood

One OpenCode serves every project on this machine, so a restart cuts the agents of all of them.

| Command | Does |
|---|---|
| `kit restart --dry` | names what it would cut, by project: who is at work with what, and which commands run in the background. Restarts nothing |
| `kit restart --words "<the owner's words>" [--in <min>]` | restarts in 2 minutes (or 1 to 120), then tells those who would not go on by themselves. Who was cut and how each went on comes to the chat that asked |
| `kit restart --off` | calls off one that is asked for and has not begun to cut; after that it says that it is too late. Needs no words, and the yes is used up |

Only the coordinator's chat, or the owner in a terminal. One yes of the owner is one restart, and it holds for a day. Which words count is the kit's rule, not this part's: any message of the owner that holds them. Read the one it prints: not about this restart, `kit restart --off`.

| File | What |
|---|---|
| `restart.py` | the steps, and what is said to whom |
| `tool.py` | what it asks of OpenCode: its server, who works, what runs behind a session |
| `cli.py` | arguments |

**How it goes**
1. The shell that asks hangs on OpenCode and ends with it. So a process outside waits, takes the list anew, restarts and tells.
2. Each step is in `.work/kit/restart.json` before it is done. Killed at any point, the same command finishes it: nothing is cut twice, and one message has one key, so nobody is told twice.
3. OpenCode does not answer after 2 minutes: one `opencode service start`, unless a server's process lives, for that would end a slow one; 2 more minutes, then it stops trying. `.work/kit/restart-failed.txt` opens on the screen with what OpenCode said, what to do and who was cut. Does the new one live and is only slow, the file says to wait, for a start would end it. Does the old one run on, or hang, nothing was cut: the coordinator's chat is told instead, and to ask again is a new restart.
4. When not even the chat that asked can be told, as with a guard that does not stand, that file opens too. The same command then tells those who are left.

**What OpenCode 2.6.6 does by itself, so the kit does not**
- It takes up each cut turn 2 to 7 s after the start: "The server restarted while you were working". A subagent too, and its answer then reaches who waits for it. A turn that nobody took up after 90 s is told by the kit, also one that OpenCode gave up after 10 tries.
- It does NOT wake a session that is idle and waits for a command in the background. It writes "cancelled" for it and waits for its next turn, which never comes. The kit tells that session.

**Traps**
- The end of a command's shell is not the end of its program: on Windows a `python` in it ran on after the restart. A second start then meets the first one at its port or its files. OpenCode says "interrupted" or "cancelled" and not this, so the kit tells each session whose command was cut, also one that went on by itself.
- A command may end between the list and the cut. OpenCode notes for each one which it was, and only a cut one is told of.
- `/api/session/active` alone knows who works. In the database a cut turn looks at work.
- A server is known by the `id` in OpenCode's `service.json`, new at each start; its port stays.
- An OpenCode that was started with `opencode serve` is no service. It is refused, not ended. `opencode service start` would start a second one beside it, on the same database.
- Each question of the kit starts a server when none runs. So `opencode service status` is asked first. It says "stopped" of one that is slow or hangs as well, and `opencode service start`, or an `opencode api` typed by hand, then ends that one and starts a new one: the kit does neither while its process lives.
- A closed session is not told, for a message would open it again. Nor is one that the owner stopped while a command of its ran on: they alone let it go on. The list names both.

Tests: `kit selftest restart` has a made-up OpenCode, killed at every step. `python restart/tests/by_hand.py` (4 minutes) has a second real one, with a home and a port of its own; it never asks for the owner's.
