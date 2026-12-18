# Lessons

The project's own lessons, each read at the act it governs (`tools/work/lessons.py`). Filed by `lessons.py add`, never by hand; searched, never a start read, so it has no cap.

- **A lesson:** `## L<n>. [<acts>] <the rule>`, then `- Guard:` (the test, script or gate that holds it), `- From:` (who said it, when, their words) and `- Filed:`.
- **Its acts** say when it is read: `spawn` (a spawn or a follow-up: its brief, role, model), `merge`, `answer` (a reply to the owner), `plan` (an order, a row, a routed ask), `pace` (how many run at once, a wait). An act may name a role: `[spawn:designer]`.
- **Read at the act:** `lessons.py for <act>[:<role>]` prints them; `roles.py may <role>` prints the spawn's; the spawn gate refuses a coordinator's spawn whose prompt lacks the line `Lessons: <ids>`; `integrate.py` prints the merge's.
- **Settled:** a `LESSON` log line or a lane's `lesson candidate:` is filed here or declined (`lessons.py decline`); `lessons.py check` names the rest.
