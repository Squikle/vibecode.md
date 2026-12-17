// git-guard: a role whose roles.json `agent.git_argv` names rule sets (the coordinator: discard, delete; the reviewer:
// discard, hooks, history) has every `shell` (or `bash`) call read by `tools/work/git_argv.mjs` before it runs. The
// glob denies in its agent file stay the first line; this reads git's own words, which a glob cannot (`git.exe`,
// `git -c k=v`, `-nm`, `--no-verif`, `checkout <path>`). A session whose id is in `<main tree>/.work/watch/coordinator-id`
// is the coordinator whatever agent it runs as (as `core-keep.js` reads it). In process, no file read unless a call
// names git. A crash while reading a call that names git refuses it with the error: the check fails closed.
// A role with `agent.delete_guard` (the builders) also has each delete read: only paths under `.work/` or the temp
// folder (`deleteRefusal`; kit-trial-final split-2-b).
// A role with `agent.main_commit` (paths; `x/` is a folder) has each `git commit` it types on `main` read: only those
// files pass (`build`: `docs/`, HANDOVER step 7; `builder`: none; the coordinator: ROADMAP marks, `order.py`'s two).
// `integrate.py` commits in its own process, unseen; a typed commit while `MERGE_HEAD` stands ends a merge and passes
// (kit trial existing-1-c: a builder committed its ask on main, the coordinator `docs/ARCHITECTURE.md`).
import { execFileSync } from "node:child_process"
import { readFileSync } from "node:fs"
import { dirname, isAbsolute, join, posix, relative, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { commits, deleteRefusal, refusal } from "../../tools/work/git_argv.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

function guarded() {  // {agent: {sets, deletes, main, ffOnly}} from roles.json; unreadable: {} and a stderr line
  try {
    const reg = JSON.parse(readFileSync(join(ROOT, "tools", "work", "roles.json"), "utf8"))
    return Object.fromEntries(Object.entries(reg.roles ?? {})
      .filter(([, r]) => r.agent?.git_argv || r.agent?.delete_guard || r.agent?.main_commit)
      .map(([name, r]) => [name, { sets: r.agent.git_argv ?? [], deletes: !!r.agent.delete_guard,
        main: r.agent.main_commit ?? null, ffOnly: !!r.agent.main_merge_ff_only }]))
  } catch (x) {
    console.error(`[git-guard] roles.json not read, no role guarded: ${x?.message ?? x}`)
    return {}
  }
}

const UNREAD = "main-guard: a `git commit` or `git merge` after a `cd` this check cannot read (a variable, `~`, " +
  "`popd`, or inside `( )` or a quoted script): give the shell call `workdir` set to that tree instead"

function ungated(dir, rev, git) {  // "" when `rev` names a commit whose own gate passed; else what it brings
  let sha
  try { sha = git(dir, "rev-parse", "-q", "--verify", `${rev}^{commit}`).trim() } catch {
    return `\`${rev}\`, which names no commit here`
  }
  let found
  try {
    const common = resolve(dir, git(dir, "rev-parse", "--git-common-dir").trim())
    found = JSON.parse(readFileSync(join(dirname(common), ".work", "ci", `${sha.slice(0, 8)}.json`), "utf8"))
  } catch {
    return `${sha.slice(0, 8)}, which has no gate result in .work/ci`
  }
  if (found?.sha !== sha) return `${sha.slice(0, 8)}, whose gate file names ${String(found?.sha).slice(0, 8)}`
  if (!["GREEN", "KNOWN-RED"].includes(found.verdict)) return `${sha.slice(0, 8)}, whose gate is ${found.verdict}`
  if (!["auto", "all"].includes(found.mode)) return `${sha.slice(0, 8)}, whose gate is an --${found.mode} run`
  return ""
}

function mainRefusal(command, main, workdir, ffOnly) {
  // "" or `main-guard: <why>` for the first `git commit` or `git merge` on `main`, read in the tree it runs in
  const git = (dir, ...a) => execFileSync("git", ["-C", dir, ...a],
    { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 })
  const ok = (p) => main.some((m) => (m.endsWith("/") ? (p + "/").startsWith(m) : p === m))  // `docs` is `docs/`
  const onMain = (dir) => {  // false: detached, or no repository
    try { return git(dir, "symbolic-ref", "-q", "--short", "HEAD").trim() === "main" } catch { return false }
  }
  const cs = commits(command)
  // `main_merge_ff_only`: a hand merge into `main` skips integrate.py's checks (TEST GONE, NO GATE ON HEAD); a
  // fast-forward passes only to a head whose own gate passed (`<main tree>/.work/ci/<sha8>.json`, as merge_gate.py
  // counts it: GREEN or KNOWN-RED, mode auto or all; kit-trial-fixes-3 review m5)
  for (const m of ffOnly ? cs.merges : []) {
    if (!m.dirs) return UNREAD
    const dir = resolve(workdir, ...m.dirs)
    if (!onMain(dir)) continue
    if (!m.ok)
      return `main-guard: \`${dir}\` is on \`main\`, where a branch merges by \`integrate.py\` only; by hand, ` +
        "`git merge --ff-only <gated head>`, `git pull --ff-only`, `--abort` and `--continue` pass"
    for (const rev of m.revs) {
      const why = ungated(dir, rev, git)
      if (why)
        return `main-guard: \`${dir}\` is on \`main\`, and \`git merge --ff-only ${rev}\` brings ${why}; gate that head ` +
          "(`python3 tools/ci/gate.py run <sha8> --base <main's sha8>`) or merge it by `integrate.py`"
    }
  }
  for (const c of cs) {
    if (!c.dirs) return UNREAD
    const dir = resolve(workdir, ...c.dirs)
    if (!onMain(dir)) continue
    try { git(dir, "rev-parse", "-q", "--verify", "MERGE_HEAD"); continue } catch { /* no merge under way */ }
    try { git(dir, "rev-parse", "-q", "--verify", "HEAD") } catch { continue }  // the first commit: setup's
    const lines = (...a) => git(dir, ...a).split("\n").map((l) => l.trim()).filter(Boolean)
    const top = git(dir, "rev-parse", "--show-toplevel").trim()
    const path = (at, p) => (isAbsolute(p) ? relative(top, p).replace(/\\/g, "/")  // an absolute path: from the top
      : posix.normalize((git(at, "rev-parse", "--show-prefix").trim() + p).replace(/\\/g, "/")))
    // no pathspec: the staged files and each `git add <path>` of this command; every changed one when `-a` or
    // another call in it can stage them
    const more = c.all || (!cs.adds && (cs.length > 1 || /[;&|\n]/.test(command)))
    const files = c.paths.length ? c.paths.map((p) => path(dir, p))
      : [...lines("diff", "--cached", "--name-only"), ...(more ? lines("diff", "--name-only") : []),
        ...(more ? lines("ls-files", "-o", "--exclude-standard", "--full-name") : []),
        ...(more ? [] : (cs.adds ?? []).flatMap((a) => a.paths.map((p) => path(resolve(workdir, ...a.dirs), p))))]
    const bad = [...new Set(files.filter((p) => !ok(p)))]
    if (bad.length)  // the advice moves no tree: a main tree other sessions share stays on `main`
      return `main-guard: \`${dir}\` is on \`main\`, where this role commits by hand only ` +
        `${main.join(" ") || "nothing"}, not ${bad.slice(0, 3).join(" ")}. A lane commits in its own tree (the ` +
        "shell call's `workdir` set to it); a batch's work goes on its branch (HANDOVER step 1) and merges by " +
        "`integrate.py`; an allowed file is committed alone, by path"
  }
  return ""
}

async function sessionDir(ctx, sessionID) {  // where a call with no `workdir` runs
  try {
    const s = await ctx.session.get({ sessionID })
    const info = s?.data ?? s
    return info?.location?.directory ?? info?.directory ?? ctx.location?.directory ?? ROOT
  } catch {
    return ctx.location?.directory ?? ROOT
  }
}

function coordinatorId() {  // a worktree's `.git` file names its gitdir, whose `commondir` is the main tree's `.git`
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

export default {
  id: "git-guard",
  async setup(ctx) {
    const roles = guarded()
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      const command = String(e.input?.command ?? "")
      let g = roles[agentName(e.agent)]
      if (g?.deletes) {
        let gone
        try {
          gone = deleteRefusal(command)
        } catch (x) {
          gone = `delete-guard: this call could not be read (${x?.message ?? x}): split it into plain commands`
        }
        if (gone) throw new Error(gone)
      }
      if (!/git/i.test(command.replace(/[`^\\'"]/g, ""))) return
      if (!g && roles.coordinator && e.sessionID && e.sessionID === coordinatorId()) g = roles.coordinator
      if (g?.main) {
        let why
        try {
          const cs = commits(command)
          if (cs.length || cs.merges.length) {
            const dir = resolve(await sessionDir(ctx, e.sessionID), String(e.input?.workdir ?? "."))
            why = mainRefusal(command, g.main, dir, g.ffOnly)
          }
        } catch (x) {
          why = `main-guard: this commit could not be read (${x?.message ?? x}): split it into plain commands`
        }
        if (why) throw new Error(why)
      }
      if (!g?.sets.length) return
      let why
      try {
        why = refusal(command, g.sets)
      } catch (x) {
        why = `git-guard: this call names git and could not be read (${x?.message ?? x}): split it into plain commands`
      }
      if (why) throw new Error(why)
    })
  },
}
