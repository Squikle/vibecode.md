// main-hook: the guard at the ref itself. Three review rounds closed routes into `main` one command spelling at a
// time (a renamed git binary pushing, a remote retargeted at a lane's copy, `push origin lane:main` then a pull); each next round
// found another. These two git hooks read the ref update, whatever command or script made it.
//
// node tools/work/main_hook.mjs install|remove|print [<repository top>]   (git-guard.js installs it at each start)
//
// In an agent's shell (`OPENCODE=1`) and without the permit `VIBECODE_MAIN=1` (set by `integrate.py` and
// `gate.py ship` in their own process; git-guard.js refuses a call that names it):
// - `reference-transaction` (prepared): `refs/heads/main` moves only to a new commit on its head (one parent, held by
//   no other branch, remote-tracking ref or tag: a commit, a revert, the merge log) or by a fast-forward to its
//   upstream (a configured remote's branch, never `.`) or `origin/main`, held by no other local branch. A deletion,
//   a lane's commit, a merge commit and a rewind are refused. Its first commit and a rename into `main` pass.
// - `pre-push`: a remote's `refs/heads/main` takes only the local `main` (a mirror's push of it passes).
// The owner's own terminal (no `OPENCODE`) is never read. A hook already there that is not ours moves to
// `<name>.main-chained` and runs first with git's arguments and input; its refusal stands. When that slot is taken,
// install refuses and changes nothing. Not covered: `--no-verify` on a push (git-guard refuses the typed forms),
// a file tool writing `.git/config` or this hook, a commit made outside `refs/` and set by `update-ref`.
import { execFileSync } from "node:child_process"
import { chmodSync, existsSync, mkdirSync, readFileSync, renameSync, unlinkSync, writeFileSync } from "node:fs"
import { join, resolve } from "node:path"
import { fileURLToPath } from "node:url"

export const MARK = "vibecode-main-guard"
export const PERMIT = "VIBECODE_MAIN"
const CHAIN = ".main-chained"

// No fork before the quick exits (each sh start and each `$(cat)` costs tens of ms where processes are slow to start): git's input is read
// by the builtin `read`, and only after the hook knows it may act. A chained hook gets it through one `cat`.
const head = (name, what) => `#!/bin/sh
# ${MARK}: ${what} (tools/work/main_hook.mjs; \`node tools/work/main_hook.mjs remove\` takes it out)
c="\${0%/*}/${name}${CHAIN}" in= got=
if [ -x "$c" ]; then in=$(cat); got=1; printf '%s\\n' "$in" | "$c" "$@" || exit $?; fi
`
const lines = `[ -n "$got" ] || while IFS= read -r l; do in="$in$l
"; done
nl='
'
set -f; IFS=$nl
`

export const TEXT = {
  "reference-transaction": head("reference-transaction", "in an agent's shell `main` moves only by a new commit on " +
    "it or a fast-forward to its upstream") + `[ "$1" = prepared ] && [ "$OPENCODE" = 1 ] && [ "$${PERMIT}" != 1 ] || exit 0
${lines}case "$in" in *" refs/heads/main"*) ;; *) exit 0 ;; esac
cur=$(git rev-parse -q --verify refs/heads/main) || exit 0
for l in $in; do
  IFS=' '; set -- $l; new=$2
  [ "$3" = refs/heads/main ] && [ "$new" != "$cur" ] || continue
  why="not a new commit on it, nor a fast-forward to its upstream"
  case "$new" in *[!0]*) ;; *) why="a deletion"; new=nothing ;; esac
  if [ "$new" = nothing ]; then :
  elif [ "$(git rev-parse -q "$new^@" 2>/dev/null)" = "$cur" ] &&
     [ -z "$(git for-each-ref --contains "$new" --format=x refs/heads refs/remotes refs/tags)" ]; then continue
  else
    ok=
    r=$(git config branch.main.remote)
    if [ -n "$r" ] && [ "$r" != . ] && git remote | grep -qxF "$r"; then
      f=$(git rev-parse -q --symbolic-full-name "main@{u}" 2>/dev/null)
      case "$f" in "refs/remotes/$r/"*) [ "$(git rev-parse -q --verify "$f^{commit}")" = "$new" ] && ok=1 ;; esac
    fi
    git remote | grep -qx origin && [ "$(git rev-parse -q --verify "refs/remotes/origin/main^{commit}")" = "$new" ] && ok=1
    if [ -n "$ok" ] && git merge-base --is-ancestor "$cur" "$new" &&
       [ -z "$(git for-each-ref --contains "$new" --format='%(refname)' refs/heads | grep -vx refs/heads/main)" ]; then
      continue
    fi
  fi
  echo "main-guard (git hook): \\\`main\\\` moves to $new: $why. A branch merges by \\\`integrate.py\\\` only; by hand" \\
    "only a commit on \\\`main\\\` or \\\`git pull --ff-only\\\` from its remote pass" >&2
  exit 1
done
exit 0
`,
  "pre-push": head("pre-push", "in an agent's shell a remote's `main` takes only the local `main`") +
    `[ "$OPENCODE" = 1 ] && [ "$${PERMIT}" != 1 ] || exit 0
remote=$1
${lines}case "$in" in *" refs/heads/main "*) ;; *) exit 0 ;; esac
main=$(git rev-parse -q --verify refs/heads/main)
for l in $in; do
  IFS=' '; set -- $l
  [ "$3" = refs/heads/main ] && [ "$2" != "$main" ] || continue
  echo "main-guard (git hook): a push of $1 into $remote's \\\`main\\\`: only \\\`gate.py ship\\\` publishes \\\`main\\\`" >&2
  exit 1
done
exit 0
`,
}

const git = (dir, ...a) => execFileSync("git", ["-C", dir, ...a],
  { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 }).trim()
const same = (a, b) => process.platform === "win32" ? resolve(a).toLowerCase() === resolve(b).toLowerCase()
  : resolve(a) === resolve(b)

export function hooksOf(dir) {  // the hooks folder (`core.hooksPath` honoured) of the repository whose top is `dir`, or ""
  try {
    if (!same(git(dir, "rev-parse", "--show-toplevel"), dir)) return ""  // the kit's templates, a subfolder
    return resolve(git(dir, "rev-parse", "--path-format=absolute", "--git-path", "hooks"))
  } catch {
    return ""
  }
}

export function plan(hooks) {  // per hook: install, current, rewrite, chain or refuse
  return Object.fromEntries(Object.keys(TEXT).map((n) => {
    const p = join(hooks, n)
    if (!existsSync(p)) return [n, "install"]
    const text = readFileSync(p, "utf8")
    if (text === TEXT[n]) return [n, "current"]
    if (text.includes(MARK)) return [n, "rewrite"]
    return [n, existsSync(p + CHAIN) ? "refuse" : "chain"]
  }))
}

export function install(dir) {  // one line: what it did
  const hooks = hooksOf(dir)
  if (!hooks) return "not a repository's top: no hook"
  const steps = Object.entries(plan(hooks))
  const bad = steps.filter(([, s]) => s === "refuse").map(([n]) => n)
  if (bad.length) return `refused: ${bad.join(", ")}: its ${CHAIN} is taken; nothing changed`
  const done = steps.filter(([, s]) => s !== "current")
  if (!done.length) return "current"
  mkdirSync(hooks, { recursive: true })
  for (const [n, s] of done) {
    const p = join(hooks, n)
    if (s === "chain") renameSync(p, p + CHAIN)
    writeFileSync(p, TEXT[n])
    chmodSync(p, 0o755)
  }
  return "installed: " + done.map(([n, s]) => (s === "chain" ? `${n} (yours runs first: ${n}${CHAIN})` : n)).join(", ")
}

export function remove(dir) {
  const hooks = hooksOf(dir)
  if (!hooks) return "not a repository's top: nothing to remove"
  const gone = []
  for (const n of Object.keys(TEXT)) {
    const p = join(hooks, n)
    if (!existsSync(p) || !readFileSync(p, "utf8").includes(MARK)) continue
    unlinkSync(p)
    if (existsSync(p + CHAIN)) renameSync(p + CHAIN, p)
    gone.push(n)
  }
  return gone.length ? "removed: " + gone.join(", ") : "none of ours"
}

if (process.argv[1] && same(process.argv[1], fileURLToPath(import.meta.url))) {
  const [verb = "print", dir = "."] = process.argv.slice(2)
  const hooks = hooksOf(resolve(dir))
  const said = verb === "install" ? install(resolve(dir)) : verb === "remove" ? remove(resolve(dir))
    : verb === "print" ? (hooks ? `${hooks}: ${JSON.stringify(plan(hooks))}` : "not a repository's top") : ""
  if (!said) console.error("usage: node tools/work/main_hook.mjs install|remove|print [<repository top>]")
  else console.log(said)
  process.exitCode = !said ? 2 : /^(refused|not a)/.test(said) ? 1 : 0
}
