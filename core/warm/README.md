# warm: how old and how long each agent's chat is

A provider keeps what a chat has sent for an hour. A message within that hour reads it for a tenth of the price or less; one after it pays for all of it again. And the longer a chat grows, the more each step costs: a full one is normal after long work, no fault, and a fresh one goes on from the files. This part knows both numbers of each chat. The tick's rule [`chats`](../tick/rules/chats.py) and the guard [`ctx.js`](../guard/ctx.js) act on them; nothing here sends or refuses.

| Command | Does |
|---|---|
| `kit warm` | the builder of each job at its gate or in review: is it kept warm, why, and what that has cost; then each role's chat of the last hour, with its age and length |
| `kit warm --why <id>` | the same for the builder of one job, in any state |
| `kit warm --role <role>` | that role's chats of the last day, cold ones too: look before you go on with one |
| `kit warm --times` | was a chat still kept after so many minutes? Counted from the last 7 days of this project |

**A ping** ("answer only: ok") goes to a builder only when all of this holds; in doubt none goes:

- its job is at the gate or in review, so a fix may come;
- its chat has rested for 45 to 55 minutes, and nobody stopped it;
- fewer pings went out in this wait than one cold start costs (`worth`: at most 19; 10 for a chat of 250,000 tokens on Opus, 2 for one of 15,000, where the answer costs more than the reading; 3 of 74 pings paid for the whole chat, and that is in the sum). A new commit begins a new wait;
- the last ping found the chat still kept;
- the usage limit is under the owner's `stop_at`, and its number is known;
- the hour was measured with its provider, and its price is in `roles/models.json`;
- the owner's setting `warm` is not `off`.

**Over the owner's `context`** (350,000 tokens unless they set it) a role's chat is told once to write down what is open and to end; the chat of a job finishes it and hands it in. A chat that rests is not woken for it. From then on `ctx.js` refuses there what brings new work: starts, searches, web pages. Reading, editing, tests and commits stay open. It ends when

- the chat is under the line again, after a compaction, or
- the owner allows it: the agent quotes what they said since, as a line `Owner yes: "<their words>"`. The guard looks the words up in their own messages.

**The coding tool shortens chats only far above `context`:** once a chat is a fifth over it, the coordinator hears once what that costs and the way back. It stops nothing.

**On with a cold chat:** a `subagent` call with the `sessionID` of one that stood still for an hour is refused once, with the price of going on and of a new one. The same call again goes through. Not for builders: a fix goes to the chat that built it.

Where no number is known, or the coding tool has no database here, nothing is sent and nothing refused.

Tests: `kit selftest warm`, `tick/tests/test_chats.py`, `guard/tests/test_ctx.py`.
