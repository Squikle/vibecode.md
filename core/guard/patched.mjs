// patched: which files a patch names, read by the rules of OpenCode's own reader (`packages/util/src/patch.ts`, as of 2.6.6): a line
// ends at `\n` alone, and a header counts with any blank around it, but for a line that begins with a space under `*** Update File`:
// that is the changed file's own text. What OpenCode would not take either is `odd`, never "no file".
const HEADER = /^\*\*\* (?:(Add|Update|Delete) File|Move to): ([^]+)$/
const FRAME = /^\*\*\* (?:Begin Patch|End Patch|End of File|Environment ID:.*)$/

export function patched(text) {  // {files, odd: the first line that begins as a header and is none, "" without one}
  const files = []
  let updates = false, odd = ""
  for (const line of String(text ?? "").split("\n")) {
    const head = line.trim()
    if (!head.startsWith("***") || (updates && line.startsWith(" "))) continue
    const [, kind, name] = HEADER.exec(head) ?? []
    if (name) files.push(name.trim())
    else if (!FRAME.test(head)) odd ||= head
    if (kind) updates = kind === "Update"
  }
  return { files, odd }
}
