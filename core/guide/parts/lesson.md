# Lessons

*An agent makes a mistake. The next agent has never heard of it, and makes it again. This part tells it first.*

## What it does

Each mistake becomes one sentence: what to do next time. It is filed with the moment it matters, such as "when building" or "when planning". An agent that starts a job gets the few that fit this job, not the whole list.

A sentence alone does not hold for long. So each lesson also names its **check**: a test or a tool that catches the mistake by itself. Until that check is really there, the lesson is still open.

```mermaid
flowchart LR
    A["A mistake"] --> B["One sentence,<br>filed for its moment"]
    B --> C["The next agent<br>is told at the start"]
    C --> D{"It happens again?"}
    D -- "yes" --> E["The count goes up.<br>Why did the check miss?"]
    E --> C
    D -- "no" --> F["A check holds it"]
```

## How you use it

You do nothing. Say "that was wrong, never do that again", and your coordinator files it.

Two questions you can ask it at any time:

- "Which mistakes keep coming back?"
- "Which lessons still have no check?"

**Your own list from before** can be taken over. Every lesson keeps its number, its count and its date. Doing it twice adds nothing.

## Good to know

- The lessons are private. They are in `.work/LESSONS.md`, a file on your computer that never goes online with your project, and the last 10 states of it are kept beside it. Delete the folder `.work`, and all of them are gone.
- A second computer gets the list by an ordinary copy of that file.
- You want them in the project, for everyone who has it? Tell your agent "keep the lessons in git". If the project is public, so are they then.
- What looks like a password or a key is left out when an older list is taken over. That works by pattern and can miss one, so your agent reads the list before it puts it into git.
- Which lessons fit a job is decided by the words they share. A lesson that says the same with quite different words is missed, unless it is filed for that kind of job.

[Every command, and how it works inside](../../lesson/README.md)
