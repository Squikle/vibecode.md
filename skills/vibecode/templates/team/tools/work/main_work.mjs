// `<main tree>/.work` for a checkout, the folder the plugins share (core-keep's state, the alive alarm's beats, the
// relative-path guard's coordinator id): a worktree's `.git` file names its gitdir, whose `commondir` leads to the main
// tree's `.git`. Core: the packs' modules import it from here, never the other way.
import { readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"

export function mainWork(root) {
  const dotgit = join(root, ".git")
  let common = dotgit
  try {
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(dotgit, "utf8"))
    if (m) {
      const gitdir = resolve(root, m[1])
      common = resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim())
    }
  } catch {
    // a folder `.git` (the main tree itself) or no git: this checkout's own `.work`
  }
  return join(dirname(common), ".work")
}
