// root: where a guard's files stand. `root()` is the checkout that holds this file (or `from`), `mainTree()` the
// repository's first tree, which holds `.work/`. No git call: `.git` and its `commondir` are read as files.
import { existsSync, readFileSync, statSync } from "node:fs"
import { dirname, join, resolve } from "node:path"
import { fileURLToPath } from "node:url"

export function root(from = dirname(fileURLToPath(import.meta.url))) {  // the nearest folder up with a `.git`, or ""
  for (let d = resolve(from); ; d = dirname(d)) {
    if (existsSync(join(d, ".git"))) return d
    if (dirname(d) === d) return ""
  }
}

function gitDir(top) {  // a worktree's `.git` is a file that names its folder in the first tree's `.git`
  const at = join(top, ".git")
  if (statSync(at).isDirectory()) return at
  return resolve(top, /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(at, "utf8"))[1])
}

export function mainTree(top = root()) {
  const dir = gitDir(top), common = join(dir, "commondir")
  return existsSync(common) ? dirname(resolve(dir, readFileSync(common, "utf8").trim())) : top  // no worktree: itself
}

export function branchOf(top) {  // the branch checked out there, or "" (detached); `Main` is `main`: one file on Windows
  const name = /^ref: refs\/heads\/(.+?)\s*$/iu.exec(readFileSync(join(gitDir(top), "HEAD"), "utf8"))?.[1] ?? ""
  return isMain(name) ? "main" : name
}

export const isMain = (ref) => /^((refs\/)?heads\/)?main$/iu.test(ref)  // every name git takes for it, in any letter case (`u`: `ſ` is an `s`)
