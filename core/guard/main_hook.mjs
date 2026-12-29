// main-hook: the guard at the ref itself. Three review rounds closed routes into `main` one command spelling at a
// time (a renamed git binary pushing, a remote retargeted at a lane's copy, `push origin lane:main` then a pull); each
// next round found another. The first two git hooks read the ref update, whatever command or script made it.
//
// node tools/kit/guard/main_hook.mjs install|remove|print [<repository top>]   (git-guard.js installs it at each start)
//
// They act in every shell, the owner's too: a switch read from the environment (`OPENCODE=1`) was turned off by any
// launcher that clears it (`env -i`, a child's `env={}`). The permit is `VIBECODE_MAIN=1`: `kit merge` and
// `kit gate ship` set it in their own process, the owner types it before a hand move on `main` the rules below refuse
// (a code merge, `commit --amend`, `reset`); git-guard.js refuses a shell
// call that names it. Without it:
// - `reference-transaction` (prepared): `refs/heads/main` moves only to
//   - a new commit on its head (one parent, held by no other branch, remote-tracking ref or tag: a commit, a revert,
//     the merge log);
//   - a merge on its head that changes only `docs/` (a product or architect pass);
//   - a fast-forward to its upstream (a configured remote's branch, never `.`) or `origin/main`, unless a local
//     branch held that commit as its tip before the upstream did (a lane copied into a remote, then pulled).
//   In the hidden folder of a project a job stands on no branch, so nothing tells its commit from one made on `main`: there a new
//   commit passes only when it changes the docs alone, and no `AGENTS.md` or `CLAUDE.md` among them (a merge of docs too), or takes the last landing back whole (its files are those of `main` one
//   step back: the way out when a landed guard does not load). The kit's own commits there carry the permit.
//   A deletion, a lane's commit, a code merge and a rewind are refused. Its first commit and a rename into it pass.
//   `pack-refs` (and `gc`) takes away `main`'s own file once `packed-refs` holds the same commit, and git shows that as
//   a deletion. It passes by two facts: `packed-refs` has `main` at its present commit, and nobody holds
//   `packed-refs.lock`. A real deletion holds that lock itself while the hook runs, wherever `main` is stored.
// - `pre-push`: a remote's `refs/heads/main` takes only the local `main` (a mirror's push of it passes). Where the settings, as
//   they lie there or on `main`, say `"mails": "noreply"`, no push of any branch or tag takes a commit or tag along in whose
//   head a mail address stands that is no noreply one (all but the message is read: a name, a signed tag that was merged), unless that server has it already: the server is asked, for
//   this clone may remember another one under the same name (`git remote set-url`), or a branch that stands elsewhere there. The permit does not open this: the kit's own pushes carry it. The project beside a hidden kit gets this one hook then, for this alone.
// - `pre-commit`: no commit on any branch takes the lines of an open conflict, in whatever file. A commit on `main` that
//   changes docs runs `kit docs check --staged` where the kit has that part: red (exit 1) stops this one commit; a check
//   that cannot run says so and stops nothing. `git merge`, `commit-tree` and `--no-verify` do not run this hook.
// `main` in any letter case is `main`: on Windows and macOS `Main` is the same file. A read that fails is no answer
// (another git replaces `packed-refs`): it is tried again for about 2 s, then the move is refused.
// git runs no hook when `branch -m` or `-c` writes the new name: there git-guard (`git_argv.mjs`) is the only wall.
// A hook already there that is not ours moves to `<name>.main-chained` and runs first with git's arguments and
// input; its refusal stands. One of the older kit (`tools/work/main_hook.mjs`) carries our mark and calls that slot itself: it
// moves to `<name>.older-kit` and runs in its place. Install changes nothing when the slot is taken, or when the hooks folder is in the
// work tree (a `core.hooksPath` such as `.husky`: the hooks would be committed). A hooks folder outside of this repository's git (a global
// `core.hooksPath`) is there for other projects too: nothing goes in, and what v3.0.0 wrote there goes out at each start, for one of
// their projects may still be on it. The hidden folder is the kit's own
// repository: there a `core.hooksPath` of its own is set, and its hooks stay on. Not covered: `--no-verify` on a push
// (git-guard refuses the typed forms), a call git-guard cannot read (a script, `python -c`, a permit name in parts)
// that sets the permit, moves git's config (`core.hooksPath`) or retargets a remote, a file tool writing `.git/config`
// or this hook, lane work under a fresh commit (made outside `refs/` and set by `update-ref`, or one more commit on a
// lane's copy that a retargeted remote serves: never a local tip, so the upstream rule passes it).
import { createHash } from "node:crypto"
import { chmodSync, copyFileSync, existsSync, mkdirSync, readFileSync, realpathSync, renameSync, rmSync, unlinkSync, writeFileSync } from "node:fs"
import { basename, dirname, isAbsolute, join, relative, resolve } from "node:path"
import { fileURLToPath } from "node:url"
import { runSync } from "./program.mjs"

export const MARK = "vibecode-main-guard"
export const PERMIT = "VIBECODE_MAIN"
const CHAIN = ".main-chained", OLDER = ".older-kit", ASIDE = ".kit-removed"
const V300 = new Set([  // the hooks of v3.0.0, the one version that wrote into a shared folder: on Windows, and elsewhere
  "5bd01ddb51ead807d9d6a9183db2d3df6c8454f7e1fbf3d0c0bc29709c5619d3", "f9af65485c1a2893f5ffa9f6d56bbd5b1bb10b4ca3a5549d9490586c0e7d0978",
  "308e852c26c80bbc56d74fe4ebc5e34afc5cf4c0a890c0b0c36c1b07ff31316e", "df0ad80aec2e088c13f406a35a31882fca6fb98fb81d3ccdfc366dba74321e1e",
  "0eb87a1e41eaf3101cfcf954df99bda63e1af50d25c4015dff223c4d44052f70", "7f2fea7567cf1ea217dea1ada496c8f42860ad150c529746453fd49a152f267a"])
const ours = (text) => text.includes(MARK) && text.includes("tools/kit/guard/main_hook.mjs")  // the older kit's has the mark too
const NOREPLY = "<([^ @<>]+@(users[.])?noreply[.][^ @<>]+|noreply@[^ @<>]+)>"  // GitHub, GitLab; Codeberg has no `users.`
// sh patterns for every name that is `main`'s file on some disk; macOS takes `ſ` for an `s` too (`refs/headſ/main`)
const NAMES = ["[Ss]", "\u017f"].flatMap((a, _, s) => s.map((b) => `[Rr][Ee][Ff]${a}/[Hh][Ee][Aa][Dd]${b}/[Mm][Aa][Ii][Nn]`))
const main = (before, after) => NAMES.map((n) => before + n + after).join("|")

// No fork before the quick exits (each sh start and each `$(cat)` costs tens of ms where processes are slow to
// start): git's input is read by the builtin `read`, and only after the hook knows it may act. A chained hook gets
// it through one `cat`. git hands its own `--literal-pathspecs` and the like on to its hooks: unset, else `:(exclude)docs/` leaves
// out no folder, or `DOCS/` too.
const head = (name, what) => `#!/bin/sh
# ${MARK}: ${what} (tools/kit/guard/main_hook.mjs; \`node tools/kit/guard/main_hook.mjs remove\` takes it out)
c="\${0%/*}/${name}${OLDER}" in= got=
[ -x "$c" ] || c="\${0%/*}/${name}${CHAIN}"
if [ -x "$c" ]; then in=$(cat) || exit 1; got=1; { [ -z "$in" ] || printf '%s\\n' "$in"; } | "$c" "$@" || exit $?; fi
unset GIT_LITERAL_PATHSPECS GIT_GLOB_PATHSPECS GIT_NOGLOB_PATHSPECS GIT_ICASE_PATHSPECS
`
const lines = `[ -n "$got" ] || while IFS= read -r l; do in="$in$l
"; done
nl='
'
set -f; IFS=$nl
`
// `ask <git words>`: `out` is what git says. git can miss a ref with exit 0 and a warning (`for-each-ref`), or call a
// file it cannot open a missing ref (`rev-parse -q`), so `main` is missing only when no file holds it, three times over
// `rules`: the rule files that the move changes. OpenCode gives a nested one to who reads a file beside it (seen on 2.4.1 and 2.6.6).
const reads = `docs() { docs=; ! hidden || docs=$(git show "$cur:.kit/kit.json" 2>/dev/null | sed -n 's/.*"docs_folder" *: *"\\([^"]*\\)".*/\\1/p'); docs=\${docs:-docs/}; }  # a project beside a hidden folder may keep them elsewhere
hidden() { case "$(git rev-parse --path-format=absolute --git-common-dir)" in */.vibecode/.git) ;; *) return 1 ;; esac; }
told="an AGENTS.md or CLAUDE.md is in it, and OpenCode gives such a file to each role that reads a file beside it, so it is a rule and no doc; fix:"
rules() { ask diff --name-only --no-renames "$cur" "$new" -- ':(icase,glob)**/agents.md' ':(icase,glob)**/claude.md'; }
no() {
  echo "main-guard (git hook): \\\`main\\\` stays: the refs could not be read just now ($1): run it again; the same line each time: that ref's file is broken, the owner removes it" >&2
  exit 1
}
ask() {
  for t in 1 2 3 4 5 6 7 8 9 10; do
    out=$(LC_ALL=C git "$@" 2>&1) && case "$nl$out" in *"$nl"warning:*refs/*|*"$nl"error:*refs/*) ;; *) return 0 ;; esac
    sleep 0.2
  done
  no "$out"
}
mains() {
  none=
  for t in 1 2 3 4 5 6 7 8 9 10; do
    cur=$(git rev-parse -q --verify refs/heads/main 2>/dev/null) && return 0
    if d=$(git rev-parse --git-common-dir) && [ ! -f "$d/refs/heads/main" ] &&
      { [ ! -e "$d/packed-refs" ] || { grep -q " refs/heads/main$" "$d/packed-refs" 2>/dev/null; [ $? = 1 ]; }; }
    then none=x$none; [ $none = xxx ] && return 1; fi
    sleep 0.2
  done
  no "refs/heads/main"
}
`
const KIT = `${process.platform === "win32" ? "python" : "python3"} -I -X utf8 tools/kit/kit.py`, PULL = `${KIT} pull`
const BY_HAND = `the owner sets \\\`VIBECODE_MAIN=1\\\` for the call; the server's own merges come in by \\\`git merge --abort; ${PULL}\\\` in the project's folder (\\\`ship\\\` is \\\`request\\\`; the abort ends the merge that a refused \\\`git pull\\\` leaves open)`

export const TEXT = {
  "reference-transaction": head("reference-transaction", "`main` moves only by a new commit on it, a docs merge " +
    "or a fast-forward to its upstream") + `[ "$1" = prepared ] && [ "$${PERMIT}" != 1 ] || exit 0
${lines}case "$in" in ${main('*" "', "*")}) ;; *) exit 0 ;; esac
${reads}for l in $in; do
  IFS=' '; set -- $l; old=$1 new=$2; IFS=$nl
  case "$3" in ${main("", "")}) ;; *) continue ;; esac
  cur=  # git has checked a given old value under its own lock: no read; zeros: the caller named none
  case "$new" in *[!0]*) case "$old" in *[!0]*) cur=$old ;; esac ;; esac
  [ -n "$cur" ] || mains || continue
  [ "$new" != "$cur" ] || continue
  pass="; by hand only a commit on \\\`main\\\`, a docs merge or \\\`git pull --ff-only\\\` pass; ${BY_HAND}"
  why="not a new commit on it, a docs merge, nor a fast-forward to its upstream. A branch merges by \\\`kit merge\\\`"
  case "$new" in
    *[!0-9a-f]*) why="a name for another ref"; ps= ;;
    *[!0]*) ask rev-parse -q "$new^@"; ps=$out ;;
    *) why="a deletion"; new=nothing ;;
  esac
  if [ "$new" = nothing ]; then
    d=$(git rev-parse --git-common-dir)
    [ "$old" = "$cur" ] && [ -n "$d" ] && [ ! -e "$d/packed-refs.lock" ] &&
      grep -qxF "$cur refs/heads/main" "$d/packed-refs" 2>/dev/null && continue
  elif [ "$ps" = "$cur" ] && ask for-each-ref --contains "$new" --format=x refs/heads refs/remotes refs/tags &&
    [ -z "$out" ]
  then
    hidden || continue
    docs
    ask diff --name-only --no-renames "$cur" "$new" -- . ":(exclude)$docs"
    more=$out; rules
    [ -z "$more$out" ] && continue
    [ "$(git rev-parse -q --verify "$new^{tree}")" = "$(git rev-parse -q --verify "$cur~1^{tree}")" ] && continue
    why="a commit that changes more than the docs: that goes by a job, \\\`kit own <id>\\\`"
    [ -n "$more" ] || { why="$told take it out of this commit, the other docs may go by hand, and change it by a job, \\\`kit own <id>\\\`"; pass=; }
  elif [ "\${ps%%$nl*}" = "$cur" ] && [ "\${ps#*$nl}" != "$ps" ] && [ "\${ps#*$nl*$nl}" = "$ps" ]; then
    docs
    ask diff --name-only --no-renames "$cur" "$new" -- . ":(exclude)$docs"
    more=$out out=; ! hidden || rules
    [ -z "$more$out" ] && continue
    why="a merge that changes more than \\\`$docs\\\`: it merges by \\\`kit merge\\\`"
    [ -n "$more" ] || { why="$told merge it by \\\`kit merge\\\` out of a job, \\\`kit own <id>\\\`"; pass=; }
  else
    up=
    r=$(git config branch.main.remote)
    if [ -n "$r" ] && [ "$r" != . ] && git remote | grep -qxF "$r"; then
      f=$(git rev-parse -q --symbolic-full-name "main@{u}" 2>/dev/null)
      case "$f" in "refs/remotes/$r/"*) [ "$(git rev-parse -q --verify "$f^{commit}")" = "$new" ] && up="$f" ;; esac
    fi
    git remote | grep -qx origin && [ "$(git rev-parse -q --verify "refs/remotes/origin/main^{commit}")" = "$new" ] &&
      up="$up refs/remotes/origin/main"
    if [ -n "$up" ] && git merge-base --is-ancestor "$cur" "$new"; then
      rt= bt=  # when the upstream first held it; when another local branch first held it as its tip
      ask log -g --all --date=unix --format='%H %gD'
      for e in $out; do
        [ "\${e%% *}" = "$new" ] || continue
        r=\${e#* }; t=\${r##*@\\{}; t=\${t%\\}}; r=\${r%@\\{*}
        case "$r" in
          refs/heads/main) ;;
          refs/heads/*) [ -z "$bt" ] || [ "$t" -lt "$bt" ] && bt=$t ;;
          *) case " $up " in *" $r "*) [ -z "$rt" ] || [ "$t" -lt "$rt" ] && rt=$t ;; esac ;;
        esac
      done
      [ -z "$bt" ] || { [ -n "$rt" ] && [ "$bt" -ge "$rt" ]; } && continue
      why="its upstream's commit was a local branch's tip before the upstream had it (a lane copied into a remote)"
    fi
  fi
  echo "main-guard (git hook): \\\`main\\\` moves to $new: $why$pass" >&2
  exit 1
done
exit 0
`,
  "pre-push": head("pre-push", "a remote's `main` takes only the local `main`") +
    `d=$(git rev-parse --path-format=absolute --git-common-dir)
k=\${d%/*} g=$d
if [ -e "$k/.vibecode/.git" ]; then k=$k/.vibecode; g=$k/.git; fi
# the shell of Git for Windows takes \`<ref>:<path>\` for a list of paths and writes it anew: then what \`main\` says is not read
mails=$({ MSYS_NO_PATHCONV=1 git --git-dir="$g" show refs/heads/main:.kit/kit.json; cat "$k/.kit/kit.json"; } 2>/dev/null | tr '\\n\\r\\t' '   ' |
  grep -o '"mails" *: *[^ ,}]*' | grep -v '"any"$')
[ "$${PERMIT}" != 1 ] || [ -n "$mails" ] || exit 0
remote=$1 url=$2
${lines}if [ -n "$mails" ]; then
  no() { echo "main-guard (git hook): $1: nothing went out" >&2; exit 1; }
  export LC_ALL=C GIT_NO_REPLACE_OBJECTS=1 GIT_NO_LAZY_FETCH=1  # a letter of another encoding hides no line; what goes out is read, not its stand-in
  # which commits and tags hold another address, in whatever line of their head: a name that is one, a signed tag that a merge took in.
  # Only the message is not read. "end": all of it was
  odd() {
    awk '/^broken$/ { b = 1 } /^commit / { c = $2; next } /^(    | ?tag )/ { next }
      { own = ($0 ~ /^(author|committer|tagger) /); n = gsub(/${NOREPLY}/, "") }
      (own && !n || /[^ <>]@[^ <>]/) && !seen[c]++ { printf " %s", c } END { if (!b) print " end" }'
  }
  new= bad=
  for l in $in; do
    n=\${l% *}; n=\${n% *}; t=\${n##* }; n=\${n% *}  # from the end: a source may hold spaces, \`HEAD^{/some words}\`
    # no hash: one of a source's own lines, git takes a line break in it too; read as one, \`^<hash>\` there took that commit out of what is looked at
    case "$t" in ""|*[!0-9a-f]*) continue ;; *[!0]*) ;; *) continue ;; esac  # zeros: a branch taken away there
    new="$new$nl$t"
    while o=$(git cat-file tag "$t" 2>/dev/null); do  # a tag may stand on a tag
      o=$(printf '%s\\n' "$o" | sed '/^$/,$d')
      x=$(printf 'commit %s\\n%s\\n' "\${n#refs/tags/}" "$o" | odd)
      case "$x" in *" end") bad="$bad\${x% end}" ;; *) no "the tag $n could not be read" ;; esac
      t=\${o#object }; t=\${t%%$nl*}
    done
  done
  if [ -n "$new" ]; then
    at=$(git ls-remote "$url") || no "the server did not say what it has already"
    heads=$(printf '%s\\n' "$at" | cut -f2 | grep '^refs/heads/')
    for t in 1 2; do
      has=$(printf '%s\\n' "$at" | cut -f1 | git cat-file --batch-check='%(objectname) %(objecttype)' | sed -n 's/^\\(.*\\) commit$/^\\1/p')
      all=$({ printf '%s\\n' $new $has | git log --format=raw --abbrev-commit --no-show-signature --no-decorate --no-notes --no-color --no-mailmap --stdin || echo broken; } | odd)
      case "$all" in *" end") all=\${all% end} ;; *) no "the commits of this push could not be read" ;; esac
      [ -n "$all" ] && [ -n "$heads" ] && [ $t = 1 ] || break
      # the server may have them under a branch that others moved on: its commits are fetched and looked at, no ref of this clone moves
      printf '%s\\n' "$heads" | git fetch -q --no-tags --no-prune --no-recurse-submodules --no-auto-maintenance --no-write-fetch-head --stdin "$url" || break
    done
    bad="$bad$all"
  fi
  IFS=' '; set -- $bad; IFS=$nl
  [ $# -lt 10 ] || bad=" $1 $2 $3 and $(($# - 3)) more"
  [ -z "$bad" ] || no "this project sends no private mail address (\\\`mails\\\` in .kit/kit.json), and these have a mail that is no noreply address:$bad. The owner may ask their own build chat to write them anew: git config user.email <a noreply address>, and a user.name that is no address, then git commit --amend --reset-author --no-edit for the last one, git rebase -r --exec 'git commit --amend --reset-author --no-edit' <the commit before the first> for more; a tag: git tag -f -a; the merge of a signed tag: merge <tag>^{commit} instead. Not for commits of others: bring the server's branch level with theirs first"
fi
[ "$${PERMIT}" != 1 ] || exit 0
grep -q ${MARK} "\${0%/*}/reference-transaction" 2>/dev/null || exit 0  # alone it stands in the project beside a hidden kit
case "$in" in ${main('*" "', '" "*')}) ;; *) exit 0 ;; esac
main=$(git rev-parse -q --verify refs/heads/main)
for l in $in; do
  n=\${l% *}; r=\${n##* }; n=\${n% *}; t=\${n##* }; n=\${n% *}  # from the end, as above
  case "$r" in ${main("", "")}) ;; *) continue ;; esac
  [ "$t" != "$main" ] || continue
  echo "main-guard (git hook): a push of $n into $remote's \\\`main\\\`: only \\\`kit gate ship\\\` publishes \\\`main\\\`;" \\
    "${BY_HAND}" >&2
  exit 1
done
exit 0
`,
  "pre-commit": head("pre-commit", "no open conflict in a commit, and the docs check before a docs commit on `main`") +
    `o=$(LC_ALL=C git diff --cached --check 2>/dev/null)
case "$o" in *"leftover conflict marker"*)
  # a line of seven "=" alone may be the underline of a heading
  if git diff --cached -U0 --no-color --no-ext-diff --no-textconv | grep -aqE '^[+](<<<<<<<|>>>>>>>)( |$)'; then
    echo "main-guard (git hook): no commit: lines of an open conflict are staged:" >&2
    printf '%s\\n' "$o" | while IFS= read -r l; do case "$l" in *": leftover conflict marker") echo "  $l" >&2 ;; esac; done
    echo "  Solve them, then git add the files again. A file that is to hold such lines: \\\`<file> conflict-marker-size=32\\\` in .gitattributes" >&2
    exit 1
  fi ;;
esac
[ "$(git symbolic-ref -q HEAD)" = refs/heads/main ] || exit 0
t=$(git rev-parse --show-toplevel) && [ -f "$t/tools/kit/docs/cli.py" ] || exit 0
git diff --cached --quiet -- docs '*.md' && exit 0
cd "$t" || exit 0
o=$(${KIT} docs check --staged </dev/null 2>&1); r=$?
[ $r != 0 ] || exit 0
printf '%s\\n' "$o" | tail -n 25 >&2
if [ $r = 1 ]; then
  echo "main-guard (git hook): no commit on \\\`main\\\`: \\\`kit docs check --staged\\\` is red. Mend what it names, git add it, commit again" >&2
  exit 1
fi
echo "main-guard (git hook): the docs could not be checked (exit $r), so this commit goes on without it" >&2
exit 0
`,
}

const git = (dir, ...a) => runSync("git", ["-C", dir, ...a],
  { encoding: "utf8", stdio: ["ignore", "pipe", "ignore"], timeout: 10000 }).trim()
const real = (p) => {  // symlinks resolved (macOS: /var is /private/var, as git prints it); a missing tail kept as is
  const a = resolve(p)
  try {
    return realpathSync.native(a)
  } catch {
    return dirname(a) === a ? a : join(real(dirname(a)), basename(a))
  }
}
const same = (a, b) => process.platform === "win32" ? real(a).toLowerCase() === real(b).toLowerCase()
  : real(a) === real(b)
const topOf = (dir) => {  // the work tree's top holding `dir`, or "" outside one
  try {
    return real(git(dir, "rev-parse", "--show-toplevel"))
  } catch {
    return ""
  }
}
const missed = (dir) => topOf(dir) ? `not the repository's top (it is ${topOf(dir)})` : "not a repository"
const within = (p, d) => {  // `p` is `d` or under it (path.relative is case-blind on Windows)
  const r = relative(d, p)
  return !r.startsWith("..") && !isAbsolute(r)
}

export function hooksOf(dir) {  // the hooks folder (`core.hooksPath` honoured) of the repository whose top is `dir`, or ""
  try {
    if (git(dir, "rev-parse", "--show-cdup") !== "") return ""  // the kit's templates, a subfolder; git, not a path compare
    return real(git(dir, "rev-parse", "--path-format=absolute", "--git-path", "hooks"))
  } catch (x) {
    if (x.status !== 1 && x.status !== 128) throw new Error(`git gave no answer (${x.code ?? x.signal ?? x.status ?? x.message})`)
    return ""
  }
}

export function plan(hooks, names = Object.keys(TEXT)) {  // per hook: install, current, rewrite, chain, keep (the older kit's) or refuse
  return Object.fromEntries(names.map((n) => {
    const p = join(hooks, n)
    if (!existsSync(p)) return [n, "install"]
    const text = readFileSync(p, "utf8")
    if (text === TEXT[n]) return [n, "current"]
    if (ours(text)) return [n, "rewrite"]
    if (text.includes(MARK)) return [n, !existsSync(p + OLDER) || readFileSync(p + OLDER, "utf8").includes(MARK) ? "keep" : "refuse"]
    return [n, existsSync(p + CHAIN) ? "refuse" : "chain"]
  }))
}

const commonOf = (dir) => real(git(dir, "rev-parse", "--path-format=absolute", "--git-common-dir"))
const own = (dir, hooks) => within(hooks, real(dir)) || within(hooks, commonOf(dir))

function takeOut(hooks, others) {  // the names of ours that went out of there; the one before each comes back. `others`: other projects run them too
  const gone = []
  for (const n of Object.keys(TEXT)) {
    const p = join(hooks, n), before = [p + OLDER, p + CHAIN].find((x) => existsSync(x))  // looked for first: where another start was faster, `p` is theirs by now
    const text = existsSync(p) ? readFileSync(p, "utf8") : ""
    if (!ours(text)) continue
    let kept = ""
    if (others && text !== TEXT[n] && !V300.has(createHash("sha256").update(text).digest("hex"))) {  // a line of theirs may stand in it
      let to = p + ASIDE
      for (let i = 2; existsSync(to); i++) to = `${p}${ASIDE}-${i}`
      copyFileSync(p, to)
      kept = ` (changed by hand, so it is kept as ${basename(to)} and runs no more)`
    }
    if (before) renameSync(before, p)
    else rmSync(p, { force: true })
    gone.push(n + kept)
  }
  return gone
}

function cleaned(dir, hooks) {  // what v3.0.0 wrote where other projects share it goes out, also where this one has a folder of its own by now; "" or what was done
  let set = [], said = ""
  try {
    set = git(dir, "config", "--type=path", "--get-all", "core.hooksPath").split("\n").filter((x) => isAbsolute(x)).map(real)
  } catch {}  // none is set
  for (const at of new Set([hooks, ...set])) {
    if (own(dir, at) || existsSync(join(dirname(at), "HEAD"))) continue  // or another repository's: a copy of a project still names the first one's
    try {
      const gone = takeOut(at, true)
      if (gone.length) said += `taken out of ${at}, which other projects share: ${gone.join(", ")}; `
    } catch (x) {  // no reason to leave this project without its guard
      said += `the kit's hooks may still stand in ${at}, which other projects share (${x?.message ?? x}); `
    }
  }
  return said
}

export function install(dir, names = Object.keys(TEXT), kits = false) {  // one line: what it did. `kits`: this repository is the kit's own
  const hooks = hooksOf(dir)
  if (!hooks) return `${missed(dir)}: no hook`
  const top = real(dir), common = commonOf(dir), off = names.length > 1 ? "main is not guarded at the ref" : "a private mail is not held back"
  const out = cleaned(dir, hooks)
  if (!within(hooks, common)) {
    const usual = join(common, "hooks"), his = (within(real(usual), common) ? usual : join(common, "kit-hooks")).replaceAll("\\", "/")  // it may be a link to elsewhere
    if (kits) {
      git(dir, "config", "core.hooksPath", his)
      return out + install(dir, names)
    }
    if (within(hooks, top))  // `core.hooksPath=.husky`: a hook written there is committed
      return `refused: ${out}the hooks folder ${relative(top, hooks)} is in the work tree; ${off} ` +
        `here: add ${names.join(" and ")} there by hand (their text: \`TEXT\` in tools/kit/guard/main_hook.mjs)`
    return `refused: ${out}the hooks folder ${hooks} is not this project's alone, so the kit writes nothing there; ${off} here. For a guard in this project alone ` +
      `the owner types: git -C "${top}" config core.hooksPath "${his}"; then the hooks in that other folder run here no more`
  }
  // the older kit's own `remove` takes out both of its hooks, and this kit's in their place: then what is kept here of it goes too
  const marked = (n) => existsSync(join(hooks, n)) && readFileSync(join(hooks, n), "utf8").includes(MARK)
  if (!marked("reference-transaction"))
    for (const n of names) if (!marked(n) && marked(n + OLDER)) unlinkSync(join(hooks, n + OLDER))
  const steps = Object.entries(plan(hooks, names))
  const bad = steps.filter(([, s]) => s === "refuse").map(([n]) => n)
  if (bad.length) return `refused: ${out}${bad.join(", ")}: its ${CHAIN} or ${OLDER} is taken; nothing changed`
  const done = steps.filter(([, s]) => s !== "current")
  if (!done.length) return out + "current"
  mkdirSync(hooks, { recursive: true })
  for (const [n, s] of done) {
    const p = join(hooks, n)
    if (s === "chain" || s === "keep") renameSync(p, p + (s === "keep" ? OLDER : CHAIN))
    writeFileSync(p, TEXT[n])
    chmodSync(p, 0o755)
  }
  return out + "installed: " + done.map(([n, s]) => (s === "chain" ? `${n} (yours runs first: ${n}${CHAIN})`
    : s === "keep" ? `${n} (the older kit's stays and runs too: ${n}${OLDER})` : n)).join(", ")
}

export function remove(dir) {
  const hooks = hooksOf(dir)
  if (!hooks) return `${missed(dir)}: nothing to remove`
  const out = cleaned(dir, hooks), gone = own(dir, hooks) ? takeOut(hooks, false) : []
  return out + (gone.length ? "removed: " + gone.join(", ") : "none of ours in its own folder")
}

if (process.argv[1] && same(process.argv[1], fileURLToPath(import.meta.url))) {
  const [verb = "print", dir = "."] = process.argv.slice(2)
  const hooks = hooksOf(resolve(dir))
  const said = verb === "install" ? install(resolve(dir)) : verb === "remove" ? remove(resolve(dir))
    : verb === "print" ? (hooks ? `${hooks}: ${JSON.stringify(plan(hooks))}` : missed(resolve(dir))) : ""
  if (!said) console.error("usage: node tools/kit/guard/main_hook.mjs install|remove|print [<repository top>]")
  else console.log(said)
  process.exitCode = !said ? 2 : /^(refused|not )/.test(said) ? 1 : 0
}
