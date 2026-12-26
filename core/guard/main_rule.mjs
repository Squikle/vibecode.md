// main_rule: what a role may do by hand to `main`, read in the tree each git call runs in. `roles.json`
// `agent.main_commit`: the files it commits there (`x/` is a folder); `agent.main_merge_ff_only`: `main` only catches
// up with its upstream. `kit merge` commits in its own process, unseen; a typed commit while `MERGE_HEAD` stands ends a
// merge and passes. `main_hook.mjs` guards the same at the ref, for a call no reader understands.
import { existsSync, realpathSync, statSync } from "node:fs"
import { basename, dirname, isAbsolute, join, posix, relative, resolve } from "node:path"
import { commits, onDisk } from "./git_argv.mjs"
import { ask as asked, isOpen } from "./patient.mjs"
import { isMain, root } from "./root.mjs"

const UNREAD = "main-guard: a `git commit` or `git merge` after a `cd` this check cannot read (a variable, `~`, " +
  "`popd`, on Windows a folder that begins with `/` and is no `/c/...`, or inside `( )`, `{ }` or a quoted script), or told its " +
  "tree by `--git-dir`, `--work-tree`, `GIT_DIR`, `env -C` or `CDPATH`: give the shell call `workdir` set to that tree instead"

const SAYS = /^(symbolic-ref|check-ref-format|rev-parse (?!--show-prefix))/  // each answer has words in it
const CLOSES = /^(check-ref-format|rev-parse --symbolic-full-name)/  // 128 is a plain "none", and "none" is refused below

export function mainRefusal(command, main, workdir, ffOnly) {
  // "" or `main-guard: <why>`. What git could not say is no "not on `main`": the call is refused, to be tried again
  const lost = []
  let why = ""
  try { why = ruled(command, main, workdir, ffOnly, lost) } catch (x) { if (!lost.length) throw x }
  return lost.length ? `main-guard: git gave this check no answer (${lost[0]}), so it cannot tell whether this call goes ` +
    "to `main`; nothing ran. Fix: try again, a slow machine is no fault of the call; the same line each time: the owner " +
    "looks at git in that folder" : why
}

function stands(dir) {  // a repository holds `dir`: read by its real path, and past an empty `.git`, which git takes for none
  try {
    for (let top = root(realpathSync.native(dir)); top; top = dirname(top) === top ? "" : root(dirname(top))) {
      const at = join(top, ".git")
      if (statSync(at).isFile() || existsSync(join(at, "HEAD"))) return true
    }
    return false
  } catch { return existsSync(dir) }  // there, but not to be read
}

function ask(dir, a, lost) {  // git's words; it throws on git's own "no", and with a note in `lost` when git failed twice
  for (let t = 0; ; t++) {
    let x = "said nothing"
    if (!lost.length) try {
      const out = asked("git", ["-C", dir, ...a], { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 })
      if (out.trim() || !SAYS.test(a.join(" "))) return out
    } catch (e) {
      if (isOpen(e)) throw e
      // in a repository 128 is a failure too: a file git could not read just now
      if (e.status === 1 || (e.status === 128 && (CLOSES.test(a.join(" ")) || !stands(dir)))) throw e
      x = e.code ?? e.signal ?? `exit ${e.status}`
    }
    if (t || lost.length) { lost.push(`\`git ${a.join(" ")}\` in \`${dir}\`: ${x}`); throw new Error(lost[0]) }
    Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, 200)
  }
}

function ruled(command, main, workdir, ffOnly, lost) {
  // "" or `main-guard: <why>` for the first `git commit` or `git merge` on `main`, read in the tree it runs in
  const git = (dir, ...a) => ask(dir, a, lost)
  const ok = (p) => main.some((m) => (m.endsWith("/") ? (p + "/").startsWith(m) : p === m))  // `docs` is `docs/`
  const said = (dir, ...a) => { try { return git(dir, ...a).trim() } catch { return "" } }
  const top = (dir) => said(dir, "rev-parse", "--show-toplevel")
  const inside = (a, b) => !isAbsolute(relative(a, b)) && !relative(a, b).startsWith("..")
  // `went`: the earlier calls of this command that change a branch; the tree is read before any of them has run
  const onMain = (dir, went = []) => {  // now, or after them; false: detached, or no repository
    const now = said(dir, "symbolic-ref", "-q", "HEAD")
    return isMain(now) || (went.length > 0 && endsOn(dir, went, now))
  }
  const endsOn = (dir, went, now, unread = "main") => {  // on `main` after `went`; `unread`: what a name in a variable counts as
    const here = top(dir)
    let on = here ? now : null, before = null  // null: no tree there yet, nothing left yet
    for (const w of went) {
      if (!w.dirs) { if (isMain(w.to ?? "main")) on = "main"; continue }  // which tree cannot be read: it may be this one
      const at = resolve(workdir, ...w.dirs), there = top(at)
      if ((there || here ? there !== here : !inside(at, dir)) || (on === null && !w.tree)) continue
      const to = /^(-|@\{-1\})$/.test(w.to ?? "") ? before ?? (said(dir, "check-ref-format", "--branch", "@{-1}") || "main") : w.to ?? unread
      if (to && !isMain(to) && !commit(here ? dir : workdir, to)) continue  // a file, or no branch: it stays where it was
      [on, before] = [to, on]
    }
    return isMain(on ?? "")
  }
  const cs = commits(command, (dirs) => {
    const is = (p) => !!statSync(p, { throwIfNoEntry: false })?.isDirectory()
    let at = resolve(workdir, ...dirs)
    if (/[*?[]/.test(dirs.at(-1)) || is(at)) return ""  // a pattern (`../lan*`) is not read here, so no word that it is missing
    do at = dirname(at); while (!is(at) && dirname(at) !== at)
    return at
  }, workdir)
  const stayed = cs.gone && ` (\`cd ${cs.gone}\` leads to no such folder, so what follows it runs where the shell stood)`
  // `main_merge_ff_only`: a hand merge into `main` skips `kit merge`'s checks (TEST GONE, NO GATE ON HEAD), so by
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
  const into = (spec) => isMain(spec.replace(/^\+/, "").split(":").at(-1))  // a refspec whose end is `main`
  const tracking = (spec) => spec.includes(":") && spec.replace(/^\+/, "").split(":").at(-1).startsWith("refs/remotes/")
  const NOT = (dir, what) => `main-guard: ${dir ? `\`${dir}\` is on \`main\`, where ` : ""}a branch merges by ` +
    `\`kit merge\` only; ${what}${stayed}. By hand only \`git merge --ff-only origin/main\` (or \`'@{u}'\`), ` +
    "`git pull --ff-only` from a remote, `--abort` and `--continue` pass"
  for (const m of ffOnly ? cs.merges : []) {
    if (!m.dirs || m.blind) return UNREAD
    const dir = resolve(workdir, ...m.dirs)
    if (m.stop || !onMain(dir, m.went)) continue
    if (!m.ff) return NOT(dir, "not a fast-forward")
    // a bare `pull` or `merge` takes the upstream: refused unless it is a configured remote's
    if (!m.revs.length && !tracked(dir)) return NOT(dir, "its upstream is no configured remote's branch")
    const bad = m.pull ? m.revs.length && (!remotes(dir).includes(m.revs[0]) || !m.revs.slice(1).every((r) => MAIN.has(r)))
      : m.revs.find((r) => !upstream(dir, r))
    if (bad) return NOT(dir, `\`${m.pull ? m.revs.join(" ") : bad}\` is not main's upstream`)
  }
  for (const m of ffOnly ? cs.moves : []) {
    // round 7: a push into a named remote's `main`, then a pull, landed a lane; `kit gate ship` pushes it, no shell call
    const ref = m.sub === "push" ? m.pos.slice(1).some((p) => tracking(p) || into(p))
      : m.sub === "fetch" && m.pos.slice(1).some((p) => p.includes(":") && (into(p) || tracking(p)))
    if (ref) return NOT("", `a \`git ${m.sub}\` into \`main\` or a remote-tracking ref moves it from any tree`)
    if (m.sub === "push" || m.sub === "fetch" || (m.sub === "branch" && !m.up)) continue  // its words alone decide
    if (!m.dirs || m.blind) return UNREAD
    const dir = resolve(workdir, ...m.dirs)
    if (m.sub === "branch") {  // its upstream picks what `merge --ff-only` takes
      if (m.pos.some(isMain) || onMain(dir))
        return NOT(onMain(dir) ? dir : "", "`git branch -u`, `--set-upstream-to` or `--track` on it picks what fast-forwards into `main`")
      continue
    }
    if (!["cherry-pick", "rebase", "revert", "am", "reset"].includes(m.sub) || m.stop || !onMain(dir, m.went)) continue
    if (m.sub !== "reset" || (!m.dd && m.pos.length === 1 && m.pos[0] !== "HEAD" && ![commit(dir, onMain(dir) ? "HEAD" : "refs/heads/main"), ""].includes(commit(dir, m.pos[0]))))
      return NOT(dir, `\`git ${m.sub}\` moves it`)
  }
  for (const c of cs) {
    if (!c.dirs || c.blind) return UNREAD
    const dir = resolve(workdir, ...c.dirs)
    if (!onMain(dir, c.went)) continue
    if (!onMain(dir)) return "main-guard: this call goes to `main` and commits there, before this check can read the tree (a " +
      "branch in a variable counts as `main`); fix: the `git switch` in a call of its own, then the commit"
    try { git(dir, "rev-parse", "-q", "--verify", "MERGE_HEAD"); continue } catch { /* no merge under way */ }
    if (!commit(dir, "HEAD") && !commit(dir, "HEAD")) continue  // the first commit: setup's; git calls a file it cannot open a missing ref
    const lines = (...a) => git(dir, ...a).split("\n").map((l) => l.trim()).filter(Boolean)
    const top = git(dir, "rev-parse", "--show-toplevel").trim()  // git's real path: macOS `/var` is `/private/var`
    const real = (p) => { try { return realpathSync.native(p) } catch { return dirname(p) === p ? p : join(real(dirname(p)), basename(p)) } }
    const path = (at, typed, p = onDisk(typed) ?? typed) => (isAbsolute(p)  // an absolute path: from the top, its folder's real path (git commits a link file itself)
      ? relative(real(top), join(real(dirname(p)), basename(p))).replace(/\\/g, "/")
      : posix.normalize((git(at, "rev-parse", "--show-prefix").trim() + p).replace(/\\/g, "/")))
    // no pathspec: the staged files and each `git add <path>` of this command; every changed one when `-a` or
    // another call in it can stage them
    const more = c.all || (!cs.adds && (cs.length > 1 || /[;&|\n]/.test(command)))
    const fresh = c.fresh ? relative(dir, resolve(workdir, ...c.fresh)) : ""  // made in this call: no file in it yet
    const files = c.paths.length ? c.paths.map((p) => path(dir, fresh && !isAbsolute(p) ? join(fresh, p) : p))
      : [...(fresh ? [path(dir, fresh)] : []), ...lines("diff", "--cached", "--name-only"), ...(more ? lines("diff", "--name-only") : []),
        ...(more ? lines("ls-files", "-o", "--exclude-standard", "--full-name") : []),
        ...(more ? [] : (cs.adds ?? []).flatMap((a) => a.paths.map((p) => path(resolve(workdir, ...a.dirs), p))))]
    // a program of this call may write, and has not run: a clean tree says nothing, so what the call stages counts by its name
    if (!c.paths.length && cs.writes) for (const a of c.all ? [null] : c.named) for (const p of a?.paths ?? [""]) {
      const at = a ? path(dir, resolve(workdir, ...a.dirs, onDisk(p) ?? p)) || "." : "any changed file"
      if (!/^(\.\.(\/|$)|[a-z]:)/i.test(at)) files.push(at)  // else in another tree
    }
    const bad = [...new Set(files.filter((p) => !ok(p)))]
    if (bad.length)  // the advice moves no tree that the call does not move: a main tree other sessions share stays on `main`
      return `main-guard: \`${dir}\` is on \`main\`, where this role commits by hand only ` +
        `${main.join(" ") || "nothing"}, not ${bad.slice(0, 3).join(" ")}${stayed}. A lane commits in its own tree (the ` +
        "shell call's `workdir` set to it); a batch's work goes on its branch (HANDOVER step 1) and merges by " +
        "`kit merge`; an allowed file is committed alone, by path" + (endsOn(dir, c.went, "main", "") ? "" :
          ". This call changes the branch itself, but it is read before it runs: the `git switch`, `git checkout -b` or " +
          "`git worktree add` goes in a call of its own, first; then the rest")
  }
  return ""
}
