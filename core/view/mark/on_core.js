// Does this folder belong to a project on the kit? Up to the first folder with a `.git`: a worktree answers for itself.
import { existsSync } from "node:fs"
import { dirname, join } from "node:path"

export function onCore(folder) {
  for (let at = folder; at; at = dirname(at)) {
    if (existsSync(join(at, "tools/kit/manifest.json"))) return true
    if (existsSync(join(at, ".git")) || at === dirname(at)) return false
  }
  return false
}
