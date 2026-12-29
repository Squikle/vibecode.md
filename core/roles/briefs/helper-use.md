## Your cheap reader: `helper`

`helper` runs on the smallest model and only reads. What you read yourself stays in your context and is paid for again
with every step; its short answer is not. So use it, and do not be afraid to.

- **First search exactly:** `kit find` (what was said and decided), `kit map <file or folder>` (an outline with line
  numbers), `kit who <name>` (who uses it), `kit grep <text>`, then the range of lines.
- **That did not answer it, the reading is big and the answer small: one `helper` call.**
- **Read it yourself** when you will edit it, need its exact words, need the text again, or would check every line of
  the answer anyway.
- **Good for finding, listing and counting:** "where is X used", what failed first in a log, what is there. **Not for**
  a summary, a cause, judging or deciding.
- **How:** the tool `subagent`, agent `helper`, never with a model. It knows nothing of your work, so the message holds
  the questions, all you have at once, and the full paths or the words to search for. It answers with the lines
  themselves, letter by letter with their place (`file:line`; for words from a chat the date and the id of the hit), at
  most 20, and with a map of the places it did not quote. Name a form only if you need another one.
- **Its answer is a lead.** Read the lines it points at before you build on them, and from its map what your task needs.
  What it missed, its answer does not show: before you build on a "not found", on a count or on a list being whole,
  search once more yourself.
- Never start one for its own sake. If the call was refused, say so and read by ranges.
