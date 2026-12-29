---
kind: part
kit: core
order: 21
answers: What does lesson do, and how do I ask which mistakes keep coming back?
does: Keeps what went wrong, to be looked up
trouble: A mistake keeps coming back, or a lesson is not found
---
# Lessons

*What went wrong once is written down, so that it can be looked up. It is a record and no rule.*

## What it does

A mistake becomes one sentence: what to do next time. It is filed with the moment it matters, such as "when building" or "when planning". **No agent gets it as a rule.** What keeps coming back is proposed to you as one line for one role, and only your yes puts it there.

A sentence alone does not hold for long. Where a program can tell the mistake for certain, and that is worth its upkeep, the lesson also names its **check**: a test or a tool that catches it by itself. A mistake that comes from how the parts fit together goes to an architect and then to you. A lesson with no check is no fault, and how many have none is no target.

```mermaid
flowchart LR
    A["A mistake"] --> B["One sentence,<br>filed for its moment"]
    B --> D{"It happens again?"}
    D -- "yes" --> E["The count goes up"]
    E --> F["One line for one role<br>is proposed to you"]
    F -- "your yes" --> G["That role is told"]
```

## How you use it

You do nothing. Say "write that down as a lesson", and your coordinator files it.

A question you can ask it at any time:

- "Which mistakes keep coming back?"

**Your own list from before** can be taken over. Every lesson keeps its number, its count and its date. Doing it twice adds nothing.

## Good to know

- The lessons are private. They are in `.work/LESSONS.md`, a file on your computer that never goes online with your project (it is in the copy of your notes), and the last 10 states of it are kept beside it. If the folder `.work` is lost, only the copy of your notes still has them; with that copy switched off, they are gone.
- A second computer gets the list by an ordinary copy of that file.
- You want them in the project, for everyone who has it? Tell your agent "keep the lessons in git". If the project is public, so are they then.
- What looks like a password or a key is left out when an older list is taken over. That works by pattern and can miss one, so your agent reads the list before it puts it into git.
- An agent can ask for the lessons that fit one job. Which ones do is decided by the words they share. A lesson that says the same with quite different words is missed, unless it is filed for that kind of job.

[Every command, and how it works inside](../../lesson/README.md)
