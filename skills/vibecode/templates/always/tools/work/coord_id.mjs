// coord_id: the coordinator's session id, `<main tree>/.work/watch/coordinator-id`, for the checkout `ROOT` a plugin
// sits in; `git-guard.js` and `roles-keep.js` treat that session as the coordinator whatever agent it runs as (as
// `core-keep.js` reads it).
import { readFileSync } from "node:fs"
import { dirname, join, resolve } from "node:path"

export function coordinatorId(ROOT) {  // "" when none; a worktree's `.git` file names its gitdir, whose `commondir`
  // is the main tree's `.git`
  try {
    let common = join(ROOT, ".git")
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(common, "utf8"))
    if (m) common = resolve(resolve(ROOT, m[1]), readFileSync(join(resolve(ROOT, m[1]), "commondir"), "utf8").trim())
    return readFileSync(join(dirname(common), ".work", "watch", "coordinator-id"), "utf8").trim()
  } catch {
    try {  // a folder `.git`: the main tree itself
      return readFileSync(join(ROOT, ".work", "watch", "coordinator-id"), "utf8").trim()
    } catch {
      return ""
    }
  }
}
