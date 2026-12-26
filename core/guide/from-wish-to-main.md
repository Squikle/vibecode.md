---
kind: start
kit: core
order: 2
answers: What happens between my message and the finished change?
---
# From a wish to main

**You type a wish, and a few minutes later the chat says what works now. In between you are asked only when a decision is really yours.**

This is the new core. In the older kit the coordinator does more of these steps itself: [the older kit](older-kit.md).

```mermaid
flowchart TD
  A["You type a wish"] --> B["Coordinator answers you<br/>and starts a job"]
  B --> C["Code makes a separate copy<br/>and starts a builder"]
  C --> D["Builder builds it<br/>and writes a report"]
  D --> E["Code runs your tests"]
  D --> F["Reviewer reads the change"]
  E --> G{"Both good?"}
  F --> G
  G -- "no" --> D
  G -- "failed twice" --> S["Coordinator decides"]
  G -- "yes" --> J["Code puts it into main"]
  J --> K["Code tests main again.<br/>The chat tells you what works"]
  K --> L["You say: ship it"]
  classDef you fill:#ffd966,stroke:#7f6000,color:#000
  classDef agent fill:#9fc5e8,stroke:#0b5394,color:#000
  classDef code fill:#d9ead3,stroke:#38761d,color:#000
  class A,L you
  class B,D,F,S agent
  class C,E,J,K code
```

**Yellow is you, blue is an agent, green is code.** Code never forgets a step, and it costs nothing while it waits.

## What you see

| When | Where |
|---|---|
| at once | an answer in the chat: what you will get, or one question |
| while it is built | the job under **Moving** in `Now.md`, with its last sign of life |
| when it is in | one line in the chat, also which old tests went and why, and the job under **Merged today: try it** |
| when it hangs | the job under **Stuck**, with the reason |

Two wishes that touch the same files wait for each other. `Now.md` says behind which one.

## When you are asked

- **A question about your wish.** The builder takes a safe choice, tells you which, and goes on. No answer means the choice stays.
- **Something you will notice, or that takes over half a day.** You are asked, and an hour later it goes on with the choice that was named.
- **Something nobody can undo, that costs money, leaves your machine, or touches a key, something live or somebody else's.** It is not done until you say so.
- **Something you have would go, or what you wait for would come later.** The same: it waits for your yes.
- **A rule, a role or the goal would change.** The same.
- **Publishing.** Finished work stays on your machine until you say `ship it`. You can set this to go by itself.
- **Your own open edit is in the way.** Commit it or move it; the finished job waits.

Only that one step waits, the rest goes on. Do you want to be asked more or less in this project? Tell the coordinator.

You are **not** asked about red tests, old tests that go, review findings, conflicts or the order of work.

## How long it takes

In one trial on a small web project, two small wishes took **about 5 and 12 minutes** from the message to `main`. The second one waited 5 minutes in line behind the first. Both together cost about $3 at list prices.

That is one trial, not a promise. A bigger wish, or slow tests, takes longer.

Next: [Daily use](daily-use.md).
