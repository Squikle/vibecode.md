## Your cheap reader: `helper`

`helper` runs on the smallest model and only reads. What you read yourself stays in your context and is paid for again
with every step; its short answer is not. So use it, and do not be afraid to.

- **First search exactly:** `kit find` (what was said and decided), `kit map <file or folder>` (an outline with line
  numbers), `kit who <name>` (who uses it), `kit grep <text>`, then the range of lines.
- **That did not answer it, the reading is big and the answer small: one `helper` call.**
- **Read it yourself** when you will edit it, need its exact words, need the text again, or would check every line of
  the answer anyway.
- **Good for finding, listing and counting:** "where is X used", what failed first in a log, what is there. **Not for**
  a summary or a cause: `hand` does those, if you may start it, else you do. Never for judging or deciding: that stays
  yours.
- **How:** the tool `subagent`, agent `helper`, never with a model. It knows nothing of your work, so the message holds
  the questions, all you have at once, the full paths, and the form of the answer: at most 20 lines, a `file:line` for
  each claim, "not found" only after a search that ran.
- **Its answer is a lead.** Read the lines it points at before you build on them.
- Never start one for its own sake. If the call was refused, say so and read by ranges.
