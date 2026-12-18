// nested-rules' one core: which nested AGENTS.md files a path in another worktree of the same repository brings to a
// session started elsewhere. OpenCode's shim `.opencode/plugins/nested-rules.js` imports it in process and only puts
// what it returns into the session (pi's extension keeps its own copy until lean-kit item 6; Claude Code loads
// nested rules itself).
// Why: OpenCode loads a nested AGENTS.md when a read or a listing targets a file under it, but only below the folder the
// session started in (measured on 2.4.1: a read of `<repo>-wt/<lane>/tools/x.py` from a session started in the main
// tree loads none of that lane's nested files). So for a path that lies in another worktree of this repository, each
// AGENTS.md between that path and its worktree's top (the top excluded: the session has the root file already) comes
// once, nearest first, as OpenCode does below the start folder. A path below the session's start folder, in no
// worktree or in another repository brings none. An unreadable file is left out and said on stderr.
import { createHash } from "node:crypto"
import { existsSync, readFileSync, realpathSync, statSync } from "node:fs"
import { basename, dirname, isAbsolute, join, relative, resolve } from "node:path"

const RULES = "AGENTS.md"

// A path with its nearest existing folder's links resolved: git writes a worktree's real path, a session may name a
// linked one (macOS's /var is /private/var; a junction).
const real = (p) => {
  for (let d = resolve(p), rest = ""; ; rest = join(basename(d), rest), d = dirname(d)) {
    try {
      return join(realpathSync.native(d), rest)
    } catch {
      if (dirname(d) === d) return resolve(p)
    }
  }
}
// The form a `seen` set holds: links resolved, case folded where the file system ignores it.
export const norm = (p) => (process.platform === "win32" ? real(p).toLowerCase() : real(p))
const inside = (p, top) => {
  const r = relative(norm(top), norm(p))
  return r === "" || (!!r && !r.startsWith("..") && !isAbsolute(r))
}

// The folder holding `.git` at or above `p` (a worktree's top), or "".
export function topOf(p) {
  for (let d = p; ; d = dirname(d)) {
    if (existsSync(join(d, ".git"))) return d
    if (dirname(d) === d) return ""
  }
}

// The repository's shared git folder of a worktree's top: `.git` itself, or the parent of the parent of the folder a
// `.git` file names (`gitdir: <repo>/.git/worktrees/<name>`).
export function commonOf(top) {
  const dot = join(top, ".git")
  try {
    if (statSync(dot).isDirectory()) return norm(dot)
    const m = /^gitdir:\s*(.+?)\s*$/m.exec(readFileSync(dot, "utf8"))
    if (!m) return ""
    const gitdir = resolve(top, m[1])
    return norm(existsSync(join(gitdir, "commondir")) ? resolve(gitdir, readFileSync(join(gitdir, "commondir"), "utf8").trim()) : gitdir)
  } catch {
    return ""
  }
}

// [[absolute path, text], ...] of the nested AGENTS.md files `target` (relative: to `start`) brings to a session started
// in `start`, nearest first; a file in `seen` (`norm` paths: already put) is not read again. The caller adds what it put.
export function rulesFor(target, start, seen = new Set()) {
  if (!target || !start) return []
  const path = resolve(start, String(target))
  if (inside(path, start)) return []
  let d = existsSync(path) && statSync(path).isDirectory() ? path : dirname(path)
  const top = topOf(d)
  const common = top && commonOf(top)
  if (!common || common !== commonOf(topOf(resolve(start)) || start)) return []
  const out = []
  for (; inside(d, top) && norm(d) !== norm(top); d = dirname(d)) {
    const file = join(d, RULES)
    if (seen.has(norm(file)) || !existsSync(file)) continue
    try {
      out.push([file, readFileSync(file, "utf8")])
    } catch (x) {
      console.error(`[nested-rules] ${file}: ${x?.message ?? x}`)
    }
  }
  return out
}

// An entry's key must match ^[a-z0-9][a-z0-9._-]*$ (OpenCode 2.4.1 refuses a path): the path's sha1, 16 hex digits.
export const keyOf = (file) => `nested-rules.${createHash("sha1").update(norm(file)).digest("hex").slice(0, 16)}`

// The path a tool call's input names, under any of the keys the envs' read and listing tools use.
export const targetOf = (input) => input?.path ?? input?.filePath ?? input?.file_path ?? ""
