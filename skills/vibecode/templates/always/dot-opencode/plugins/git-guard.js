// git-guard: a role whose roles.json `agent.git_argv` names rule sets (the coordinator: discard, delete, and `push`
// from the kit's code, `git_argv.mjs` kitSets; the reviewer: discard, hooks, history) has every `shell` (or `bash`)
// call read by `tools/work/git_argv.mjs` before it runs. The glob denies in its agent file stay the first line; this
// reads git's own words, which a glob cannot (`git.exe`, `git -c k=v`, `-nm`, `--no-verif`, `checkout <path>`). A
// session whose id is in `<main tree>/.work/watch/coordinator-id` is the coordinator whatever agent it runs as (as
// `tools/work/core_keep.py` reads it). In process, no file read unless a call names git. A crash while reading a call
// that names git refuses it with the error: the check fails closed.
// A role with `agent.delete_guard` (the builders; product, architect, plan-review) also has each delete read: only
// paths under `.work/` or the temp folder (`deleteRefusal`; kit-trial-final split-2-b, existing-1-c).
// A role with `agent.main_commit` (paths; `x/` is a folder) has each `git commit` it types on `main` read: only those
// files pass (`build`: `docs/`, HANDOVER step 7; `builder`: none; the coordinator: ROADMAP marks, `order.py`'s two).
// `integrate.py` commits in its own process, unseen; a typed commit while `MERGE_HEAD` stands ends a merge and passes
// (kit trial existing-1-c: a builder committed its ask on main, the coordinator `docs/ARCHITECTURE.md`).
// Every agent's `grep` is read too (`searched`): it prints what it finds, past the agent files' `read` denies.
import { execFileSync } from "node:child_process"
import { readFileSync, realpathSync, statSync } from "node:fs"
import { homedir } from "node:os"
import { basename, dirname, isAbsolute, join, posix, relative, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { commits, deleteRefusal, hooksOff, kitSets, mainPushAllowed, refusal, words } from "../../tools/work/git_argv.mjs"
import { install, PERMIT } from "../../tools/work/main_hook.mjs"

const ROOT = fileURLToPath(new URL("../../", import.meta.url))
const REGISTRY = join(ROOT, "tools", "work", "roles.json")

const agentName = (a) => (typeof a === "string" ? a : String(a?.id ?? a?.name ?? ""))

function guarded() {  // {agent: {sets, pushAllow, deletes, main, ffOnly}} from roles.json and the kit; unreadable: the kit's alone, a stderr line
  // (`main`: null with no `main_commit`; before: a role with only `main_merge_ff_only` was skipped whole)
  try {
    const reg = JSON.parse(readFileSync(REGISTRY, "utf8"))
    const out = kitSets(reg)
    for (const [name, r] of Object.entries(reg.roles ?? {})) {
      if (!r.agent?.delete_guard && !r.agent?.main_commit && !r.agent?.main_merge_ff_only) continue
      out[name] = { sets: [], pushAllow: [], ...out[name], deletes: !!r.agent.delete_guard,
        main: r.agent.main_commit ?? null, ffOnly: !!r.agent.main_merge_ff_only }
    }
    return out
  } catch (x) {
    console.error(`[git-guard] roles.json not read, ${read.roles ? "the last read's guards stay" : "only the kit's sets guard"}: ${x?.message ?? x}`)
    return read.roles ?? kitSets({})
  }
}

function committedPushAt(role) {  // the role's `pushAt` as `main`'s committed roles.json holds it, read at the push:
  // an entry only in the tree opens no push without a review (M2 review, finding 1); unreadable: none
  try {
    const reg = JSON.parse(execFileSync("git", ["-C", ROOT, "show", "refs/heads/main:./tools/work/roles.json"],
      { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 }))
    return kitSets(reg)[role]?.pushAt ?? []
  } catch {
    return []
  }
}

const commonDir = (d, from = ROOT) => {  // a repository's real common `.git` read from `from`, "" when none is read
  try {
    return realpathSync.native(resolve(from, d, execFileSync("git", ["-C", d, "rev-parse", "--git-common-dir"],
      { cwd: from, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 }).trim()))
  } catch {
    return ""
  }
}

// whether `-C <d>` names a tree of this repository, read from ROOT and from the shell's folder (`/x` is on its
// drive) and as Git Bash's `/c/x` too (M2 review 3, finding 1); this repository unreadable: every one is ours. A
// second clone of it is not seen
const ownTree = (here) => (d) => {
  const me = commonDir(ROOT)
  return [d, d.replace(/^\/([a-z])(?=\/)/i, "$1:")].some((p) => [ROOT, here].some((f) => !me || commonDir(p, f) === me))
}

function heldPushAt(pushAt, role) {
  // `pushAt` with each entry ending in `main` kept only as `main`'s committed roles.json holds it (M2 review,
  // finding 1); for every role (review 2, finding 1: the shipped coordinator). This repository's own `main`:
  // `pushedAt` asks `ownTree` at the push, for both readers (review 3, finding 1)
  if (!(pushAt ?? []).some((p) => p.main)) return pushAt ?? []
  const held = committedPushAt(role).filter((p) => p.main).map((p) => JSON.stringify(p))
  return pushAt.filter((p) => !p.main || held.includes(JSON.stringify(p)))
}

const same = (a, b) => JSON.stringify(a) === JSON.stringify(b)
function tighter(old, now) {  // a reload mid-session only adds guards: the session may write roles.json itself
  // (m3 review MF1: a builder dropped its own guards; with M2 a new `outward_allow` entry would open a `main`)
  const out = { ...now }
  for (const [name, o] of Object.entries(old)) {
    const n = now[name]
    if (!n) { out[name] = o; continue }
    out[name] = { ...n, sets: [...new Set([...o.sets, ...n.sets])], deletes: !!(o.deletes || n.deletes),
      ffOnly: !!(o.ffOnly || n.ffOnly), pushAllow: (n.pushAllow ?? []).filter((p) => (o.pushAllow ?? []).some((q) => same(p, q))),
      pushAt: (n.pushAt ?? []).filter((p) => (o.pushAt ?? []).some((q) => same(p, q))),
      main: o.main == null ? n.main ?? null : n.main == null ? o.main : n.main.filter((p) => o.main.includes(p)) }
  }
  for (const [name, n] of Object.entries(now)) if (!old[name]) out[name] = { ...n, pushAllow: [], pushAt: [] }
  return out
}

function installHook() {  // the ref-level guard (main_hook.mjs), put back at each start and each registry change
  try {
    const said = install(ROOT)
    if (!/^(current|not a repository:)/.test(said)) console.error(`[git-guard] main hook: ${said}`)  // a subfolder says so
  } catch (x) {
    console.error(`[git-guard] main hook not installed: ${x?.message ?? x}`)
  }
}

let read = { mtime: undefined, roles: null }
function current() {  // guarded(), read again when roles.json changes (before: a guard switched on mid-session never
  // ran); after the start a change only tightens (`tighter`), an unreadable file keeps the last read's
  let mtime = -1
  try { mtime = statSync(REGISTRY).mtimeMs } catch { /* none: the kit's sets alone */ }
  if (mtime !== read.mtime) {
    read = { mtime, roles: read.roles ? tighter(read.roles, guarded()) : guarded() }
    if (Object.values(read.roles).some((r) => r.ffOnly)) installHook()
  }
  return read.roles
}

const UNREAD = "main-guard: a `git commit` or `git merge` after a `cd` this check cannot read (a variable, `~`, " +
  "`popd`, or inside `( )`, `{ }` or a quoted script), or told its tree by `--git-dir`, `--work-tree` or " +
  "`GIT_DIR`: give the shell call `workdir` set to that tree instead"

const SHELL = /^(bash|sh|pwsh|powershell|cmd|eval|iex|invoke-expression)$/i  // mainRefusal's `typed`: one word

function mainRefusal(command, main, workdir, ffOnly, pushAt, own) {
  // "" or `main-guard: <why>` for the first `git commit` or `git merge` on `main`, read in the tree it runs in;
  // `pushAt`: the role's `git -C <dir> push` entries (heldPushAt) when its `push` set reads each push after this;
  // `own`: ownTree
  const git = (dir, ...a) => execFileSync("git", ["-C", dir, ...a],
    { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 })
  const ok = (p) => main.some((m) => (m.endsWith("/") ? (p + "/").startsWith(m) : p === m))  // `docs` is `docs/`
  const onMain = (dir) => {  // false: detached, or no repository
    try { return git(dir, "symbolic-ref", "-q", "--short", "HEAD").trim() === "main" } catch { return false }
  }
  const cs = commits(command)
  // `main_merge_ff_only`: a hand merge into `main` skips integrate.py's checks (TEST GONE, NO GATE ON HEAD), so by
  // hand `main` only catches up with its upstream (kit-trial-fixes-3 review: `--ff-only lane` and `pull . lane` passed)
  const commit = (dir, rev) => { try { return git(dir, "rev-parse", "-q", "--verify", `${rev}^{commit}`).trim() } catch { return "" } }
  const remotes = (dir) => { try { return git(dir, "remote").split("\n").map((r) => r.trim()).filter(Boolean) } catch { return [] } }
  const config = (dir, key) => { try { return git(dir, "config", "--get", key).trim() } catch { return "" } }
  // fixes-5 review: `branch -u lane` then `merge --ff-only '@{u}'` landed a lane, so main's upstream counts only as a
  // remote-tracking ref of a configured remote (never `.`)
  const tracked = (dir) => {  // main's upstream commit, or ""
    const remote = config(dir, "branch.main.remote")
    if (remote === "." || !remotes(dir).includes(remote)) return ""
    let full = ""
    try { full = git(dir, "rev-parse", "--symbolic-full-name", "main@{u}").trim() } catch { /* none */ }
    return full.startsWith(`refs/remotes/${remote}/`) ? commit(dir, full) : ""
  }
  const upstream = (dir, rev) => {  // `rev` is main's upstream (`@{u}`) or `origin/main`, by its commit
    const c = commit(dir, rev)
    const origin = remotes(dir).includes("origin") ? commit(dir, "refs/remotes/origin/main") : ""
    return !!c && [tracked(dir), origin].filter(Boolean).includes(c)
  }
  const MAIN = new Set(["main", "refs/heads/main"])
  const into = (spec) => MAIN.has(spec.replace(/^\+/, "").split(":").at(-1))  // a refspec whose end is `main`
  const tracking = (spec) => spec.includes(":") && spec.replace(/^\+/, "").split(":").at(-1).startsWith("refs/remotes/")
  const NOT = (dir, what) => `main-guard: ${dir ? `\`${dir}\` is on \`main\`, where ` : ""}a lane's branch lands by ` +
    `\`integrate.py\`; ${what}. By hand only \`git merge --ff-only origin/main\` (or \`'@{u}'\`), ` +
    "`git pull --ff-only` from a remote, `--abort` and `--continue` pass; an outside repository's `main` is pushed " +
    "only by its own `outward_allow` entry `git -C <dir> push <remote> main`"
  for (const m of ffOnly ? cs.merges : []) {
    if (!m.dirs) return UNREAD
    const dir = resolve(workdir, ...m.dirs)
    if (m.stop || !onMain(dir)) continue
    if (!m.ff) return NOT(dir, "not a fast-forward")
    // a bare `pull` or `merge` takes the upstream: refused unless it is a configured remote's
    if (!m.revs.length && !tracked(dir)) return NOT(dir, "its upstream is no configured remote's branch")
    const bad = m.pull ? m.revs.length && (!remotes(dir).includes(m.revs[0]) || !m.revs.slice(1).every((r) => MAIN.has(r)))
      : m.revs.find((r) => !upstream(dir, r))
    if (bad) return NOT(dir, `\`${m.pull ? m.revs.join(" ") : bad}\` is not main's upstream`)
  }
  // whether a `push` is typed outside quotes, or in a shell's own script: `rg 'git push' docs` only names one, and
  // so does `rg "bash|git push" docs` (a shell read as a command word outside quotes, never inside a file's name);
  // a word that is all a shell's name or a path to one, quoted or joined, runs one (`'bash' -c`, `b''ash -c`, a quoted
  // path with a space: review 5; `$'bash'`, `b\ash`: review 6), and so does a word that is all `push` right after a
  // `git` word (`git "push"`); `rg -e "push" -e 'git push' docs` names one
  const bare = command.replace(/'[^']*'|"[^"]*"/g, " ")
  const last = (x) => (!x || x.sep ? "" : String(x.v).replace(/^\$/, "").split(/[\\/]/).pop().replace(/\.exe$/i, ""))
  const said = (ws) => ws.some((x, i) => !x.sep && ((x.inner ?? []).some(said)
    || (String(x.v).replace(/\\/g, "") === "push" && /^git$/i.test(last(ws[i - 1])))
    || [last(x), String(x.v).replace(/^\$/, "").replace(/\\/g, "")].some((v) => SHELL.test(v))))
  const typed = /(^|[\s;&|(/\\])(bash|sh|pwsh|powershell|cmd|eval|iex|invoke-expression)(\.exe)?(?=[\s;&|()]|$)/i.test(bare)
    || /\bpush\b/.test(bare) || said(words(command)[0])
  for (const m of ffOnly ? cs.moves : []) {
    if (!m.dirs) return UNREAD
    const dir = resolve(workdir, ...m.dirs)
    // round 7: a push into a named remote's `main`, then a pull, landed a lane; `gate.py ship` pushes it, no shell call.
    // An `outward_allow` entry ending in `main` names one outside repository whose `main` this role may push
    // (heldPushAt: only one `main` holds committed; ownTree: never this repository)
    if (mainPushAllowed(m, pushAt, own)) continue
    const ref = m.sub === "push" ? m.pos.slice(1).some((p) => tracking(p) || into(p))
      : m.sub === "fetch" && m.pos.slice(1).some((p) => p.includes(":") && (into(p) || tracking(p)))
    if (ref) return NOT("", `a \`git ${m.sub}\` into \`main\` or a remote-tracking ref moves it from any tree`)
    // a push that names no branch, or `HEAD`, sends the checked-out one; `--all` and its like send every branch
    if (m.sub === "push" && typed && (m.long.some((l) => l.length > 3 && ["--all", "--branches", "--mirror"].some((n) => n.startsWith(l)))
      || ((m.pos.length < 2 ? !m.long.includes("--tags") : m.pos.slice(1).some((p) => /^\+?(HEAD|@)$/i.test(p))) && onMain(dir))))
      return NOT("", "this `git push` names no branch of yours and sends `main` into `main`: name the branch")
    if (m.sub === "branch") {  // its upstream picks what `merge --ff-only` takes
      if (m.up && (m.pos.some((p) => MAIN.has(p)) || onMain(dir)))
        return NOT(onMain(dir) ? dir : "", "`git branch -u`, `--set-upstream-to` or `--track` on it picks what fast-forwards into `main`")
      continue
    }
    if (!["cherry-pick", "rebase", "revert", "am", "reset"].includes(m.sub) || m.stop || !onMain(dir)) continue
    if (m.sub !== "reset" || (!m.dd && m.pos.length === 1 && ![commit(dir, "HEAD"), ""].includes(commit(dir, m.pos[0]))))
      return NOT(dir, `\`git ${m.sub}\` moves it`)
  }
  for (const c of main ? cs : []) {  // no `main_commit`: a fast-forward-only role's commits are not read
    if (!c.dirs) return UNREAD
    const dir = resolve(workdir, ...c.dirs)
    if (!onMain(dir)) continue
    try { git(dir, "rev-parse", "-q", "--verify", "MERGE_HEAD"); continue } catch { /* no merge under way */ }
    try { git(dir, "rev-parse", "-q", "--verify", "HEAD") } catch { continue }  // the first commit: setup's
    const lines = (...a) => git(dir, ...a).split("\n").map((l) => l.trim()).filter(Boolean)
    const top = git(dir, "rev-parse", "--show-toplevel").trim()  // git's real path: macOS `/var` is `/private/var`
    const path = (at, p) => (isAbsolute(p)  // an absolute path: from the top, its folder's real path (git commits a link file itself)
      ? relative(real(top), join(real(dirname(p)), basename(p))).replace(/\\/g, "/")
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

const real = (p) => { try { return realpathSync.native(p) } catch { return dirname(p) === p ? p : join(real(dirname(p)), basename(p)) } }  // links resolved; a missing tail kept as is

// what the tool `grep` may not print: a login file by its name or place, or a `.env`, as the agent files' `read` rules name it; in `.ssh` all but what holds no key
const LOGIN_FILE = /(^|[\\/])((\.credentials|auth)\.json|(gh|GitHub CLI)[\\/]hosts\.yml|glab-cli[\\/]config\.yml|\.git-credentials|[._]netrc|\.pypirc|\.pgpass|\.docker[\\/]config\.json|\.kube[\\/]config|\.aws[\\/]credentials|\.ssh([\\/](?!(config|known_hosts[^\\/]*|authorized_keys|[^\\/]*\.pub)$).*)?|(users|home)[\\/][^\\/]+[\\/]\.npmrc|root[\\/]\.npmrc|[^\\/]*\.env(\.(?!example$)[^\\/]*)?)$/i
// where logins lie, from the home folder: a search in a folder above one prints it
const LOGINS = [".ssh/id", ".npmrc", ".docker/config.json", ".kube/config", ".aws/credentials", ".netrc", ".pypirc", ".pgpass", ".git-credentials", ".config/gh/hosts.yml", ".config/glab-cli/config.yml",
  ".claude/.credentials.json", ".codex/auth.json", ".pi/agent/auth.json", ".local/share/opencode/auth.json", "AppData/Roaming/GitHub CLI/hosts.yml"]
// an `include` that names only files that are none: plain letters and `*`, one ending or `{ts,tsx}`; `!*.md` searches all the others
const NOT_LOGINS = /^[\w.*?/\\-]*\.(?:(?:md|txt|log|jsonl|py|m?js|tsx?|css|html|toml)|\{(?:md|txt|log|jsonl|py|m?js|tsx?|css|html|toml)(,(?:md|txt|log|jsonl|py|m?js|tsx?|css|html|toml))*\})$/i
// what a `*` may stand for. Names, no rule "`.env.` and anything": `*.ts` takes in a `.env.ts` too, and `*.test.*` a `.env.test.local`
const ENVS = [".env", "x.env", ...["local", "dev", "development", "development.local", "prod", "production", "production.local", "stage", "staging", "test", "ci", "docker", "qa", "uat", "preview"].map((x) => `.env.${x}`)]

// logins known by the file's own name, for an `include` that spells one by a pattern (`.cred*`)
const NAMED = [".credentials.json", "auth.json", ".netrc", "_netrc", ".pypirc", ".pgpass", ".git-credentials"]

function branches(glob) {  // each name the braces stand for, `{a,{b,c}}` too; too many, or a brace left open: null
  const out = [glob]
  for (let k = 0; k < out.length;) {
    if (glob.length > 5000 || out.length > 500) return null
    const m = /^([^]*?)\{([^{}]*)\}([^]*)$/.exec(out[k])
    if (m) out.splice(k, 1, ...m[2].split(",").map((x) => m[1] + x + m[3]))
    else if (/[{}]/.test(out[k++])) return null
  }
  return out.flatMap((x) => x.split(","))  // a list without braces too
}

function picksEnv(include) {  // an `include` opens what git ignores too: `*` prints the `.env` that a search without one leaves out
  return /[[\\]/.test(include) || include.split(/\s+/).filter((g) => g && g[0] !== "!").some((g) => {  // `[^a]`, `[[:punct:]]`, `\.`: ripgrep's own rules, not read here
    const all = branches(g)
    return !all || all.some((path) => {  // not read, so not opened
      const name = path.replace(/^.*\//, "").replace(/\*+|[?.+^$()|]/g, (c) => (c[0] === "*" ? ".*" : c === "?" ? "." : `\\${c}`))
      const one = new RegExp(`^${name}$`, "i"), takes = (x) => one.test(x)
      return LOGIN_FILE.test(path) || ENVS.some(takes) || (NAMED.some(takes) && !takes("x.json"))  // `*.json` passes: one search in fifty has it
    })
  })
}

// Windows: a disk's own network share (`\\localhost\C$\...`) as the disk itself, whatever the host's name
const disk = (p) => (process.platform === "win32" ? p.replace(/^\\\\(?:[?.]\\UNC\\)?[^\\]+\\([a-z])\$(?:\\|$)/i, "$1:\\") : p)

function places(dir, path) {  // what a typed path opens: as it stands and as a tool reads it (`~`; pi's `@` and `file://`; a drive as Git Bash or WSL writes it),
  // each with its real path (a link, a short name, `\\?\`)
  const typed = String(path ?? ".")
  let as = typed.replace(/\s/g, " ").replace(/^@/, "")
  if (process.platform === "win32") as = as.replace(/^[\\/](?:(?:mnt|cygdrive)[\\/])?([a-z])(?=[\\/]|$)/i, "$1:/")
  as = /^file:\/\//i.test(as) ? fileURLToPath(as) : as.replace(/^~(?=[\\/]|$)/, () => homedir())
  return [typed, as].map((p) => disk(resolve(dir, p))).flatMap((p) => [p, disk(real(p))])
}

function searched(dir, input) {  // null or [why, the way out]: the tool `grep` prints the lines it finds, and OpenCode's own rules on `read` do not reach it
  if ([input?.path, input?.include, input?.glob].flat().some((x) => String(x ?? "").length > 1000)) return ["this path is too long to be checked", "name a folder, and the files by their ending"]  // looking through one takes the square of its length
  const at = places(dir, input?.path), names = [input?.include, input?.glob].flat().filter((x) => x != null && x !== "").map(String)  // `glob`: pi's and Claude Code's key
  const to = LOGINS.map((x) => join(homedir(), x)).flatMap((p) => [p, real(p)]).map(disk)
  const ways = at.flatMap((p) => to.map((q) => relative(p.toLowerCase(), q.toLowerCase()))).filter((way) => !way.startsWith("..") && !isAbsolute(way))  // "": the login itself
  if (at.some((p) => LOGIN_FILE.test(p)) || ways.includes("") || (ways.length && !(names.length && names.every((x) => NOT_LOGINS.test(x)))))
    return [`\`${at[2]}\` holds a login, and this search would print it`, "search a folder without one, or name the files in `include` (`*.md`)"]
  const bad = names.find(picksEnv)
  return bad === undefined ? null : [`\`include\` \`${bad}\` takes in a \`.env\` or another login, or may (a \`[\` or a \`\\\` is not read here), and this search would print it`,
    "name the files by their ending (`*.ts`, `*.{ts,tsx}`), give the folder as `path` (`docs`, not `docs/**`), or leave `include` out"]
}

const SPLIT_SELF = /roles\.json|roles\.py|gate_coord\.py/i  // the allow-list, the spawn gate's entry points

export default {
  id: "git-guard",
  async setup(ctx) {
    current()
    await ctx.tool.hook("execute.before", async (e) => {
      if (e?.tool === "grep") {
        const hit = searched(await sessionDir(ctx, e.sessionID), e.input)
        if (hit) throw new Error(`login-guard: ${hit[0]}; fix: ${hit[1]}`)
      }
      if (e?.tool !== "shell" && e?.tool !== "bash") return
      const roles = current()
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
      // a TAB or a `\`-newline splits words where the agent file's space globs (coord_denies.py) see none
      if (/\t|\\\r?\n/.test(command) && SPLIT_SELF.test(command) && (agentName(e.agent) === "coordinator"
          || (e.sessionID && e.sessionID === coordinatorId())))
        throw new Error("git-guard: a TAB or a `\\`-newline beside the coordinator's own policy files: use spaces")
      // main_hook.mjs's permit, and git config moved by the environment (a `core.hooksPath` that skips the hooks:
      // round 8 review, `GIT_CONFIG_GLOBAL` or a moved `HOME`), with or without a git call in the same line
      const bound = g || (roles.coordinator && e.sessionID && e.sessionID === coordinatorId())
      if (bound && new RegExp(PERMIT, "i").test(command))
        throw new Error(`main-guard: ${PERMIT} is set by integrate.py and gate.py ship in their own process, or by ` +
          "the owner, never by an agent's shell call")
      if (bound && hooksOff(command)) throw new Error(hooksOff(command))
      if (!/git/i.test(command.replace(/[`^\\'"]/g, ""))) return
      if (!g && roles.coordinator && e.sessionID && e.sessionID === coordinatorId()) g = roles.coordinator
      const role = g === roles[agentName(e.agent)] ? agentName(e.agent) : "coordinator"
      const own = ownTree(await sessionDir(ctx, e.sessionID))
      if (g?.main || g?.ffOnly) {
        let why
        try {
          const cs = commits(command)
          if (cs.length || cs.merges.length || cs.moves.length) {
            const dir = resolve(await sessionDir(ctx, e.sessionID), String(e.input?.workdir ?? "."))
            why = mainRefusal(command, g.main, dir, g.ffOnly,
              g.sets?.includes("push") ? heldPushAt(g.pushAt, role) : [], own)
          }
        } catch (x) {
          why = `main-guard: this commit could not be read (${x?.message ?? x}): split it into plain commands`
        }
        if (why) throw new Error(why)
      }
      if (!g?.sets.length) return
      let why
      try {
        const here = e.input?.workdir  // a shell run in another folder is outside this project's repository
        const moved = Boolean(here) && resolve(ROOT, here) !== resolve(ROOT)
        why = refusal(command, g.sets, { pushAllow: g.pushAllow, pushAt: heldPushAt(g.pushAt, role), own, moved })
      } catch (x) {
        why = `git-guard: this call names git and could not be read (${x?.message ?? x}): split it into plain commands`
      }
      if (why) throw new Error(why)
    })
  },
}
