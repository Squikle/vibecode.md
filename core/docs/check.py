"""`kit docs check` and `sizes`: is each link, table, limit and line of the code map right, and was a fault there before?"""
import contextlib
import functools
import json
import posixpath
import re
import subprocess
from collections import Counter
from fnmatch import fnmatchcase
from operator import or_
from pathlib import Path
from urllib.parse import unquote

import common
from docs.page import Fault, Page, many, plain

KIT = "tools/kit/"  # the kit's copy in a project; its docs are judged by the kit's own tests
START = re.compile(r"\*\*Start reads\*\* \(at most (\d+) KB\):(.*)")
ONE_KB = 50  # of one start read, when `limits` has no other for it
NEAR = 0.9  # of a limit: told, so that somebody trims the doc in time
SHOWN = 5  # of what stops nothing
MOVES = ("link ", "row ", "no line ")  # faults of a line or a name, which may go to another file with it
# `band` is read by nobody: it is from when a size stopped a job, and a project that still has it is not refused
RULES = {"limits": {}, "band": 0, "start_reads": {}, "searched": [], "lines": {}, "skip": [], "no_line": []}
SOURCE = re.compile(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|cs|swift|c|cc|cpp|h|hpp|rb|php|vue|svelte|dart|scala|lua|sh|ps1|css)")
NO_SOURCE = re.compile(r"(^|/)(\..*|tests?|__tests__|e2e|specs?|node_modules|vendor)/|(^|/)(test_[^/]*|conftest\.py|__init__\.py)$|[._](test|spec)\.\w+$|\.d\.ts$")


class Tree:
    """The project's files: on the disk, as git's index holds them (`at` ""), or in a commit."""

    def __init__(self, top, at=None, docs=None):
        self.top, self.at, self.pages, self.texts, self.unseen, self.mapped = top, at, {}, {}, Counter(), ("", [])
        rows = common.git(*(["ls-tree", "-r", "-z", at] if at else ["ls-files", "-s", "-z"]), cwd=top).split("\0")
        self.names = {name: (row.split()[0], row.split()[2 if at else 1]) for row, name in (x.split("\t", 1) for x in rows if x)}
        if at is None:
            self.names |= {name: ("100644", "") for name in self._git("-o", "--exclude-standard")}
            for name in self._git("-d"):
                self.names.pop(name, None)
        self.docs = [x for x in (docs if at else self._docs()) if self.names.get(x, " ")[0].startswith("100")]
        self.folders = {".", *(x for name in self.names for x in _above(name))}
        if at is not None:
            self._blobs([x for x, (mode, _) in self.names.items() if x.lower().endswith(".md") and mode.startswith("100")])

    def _git(self, *args):
        return [x for x in common.git("ls-files", "-z", *args, cwd=self.top).split("\0") if x]

    def _docs(self):
        """The `.md` files that the setting `docs` names."""
        all_ = sorted(x for x in self.names if x.lower().endswith(".md") and not x.startswith(KIT))
        text = {*self._git(*([] if self.at == "" else ["-co", "--exclude-standard"]), "--", *common.settings()["docs"])}
        self.unseen["`.md` files outside the setting `docs`"] += sum(x not in text for x in all_)
        for name in text - {*all_}:
            if not name.startswith(KIT) and (end := posixpath.splitext(name)[1]) in (".txt", ".rst", ".mdx", ".html", ".adoc"):
                self.unseen[f"`{end}` files"] += 1
        if common.work() in (hidden := common.docs()).parents:
            self.unseen[f"docs in {hidden.relative_to(common.home()).as_posix()}/, which git does not hold"] += len([*hidden.rglob("*.md")])
        return [x for x in all_ if x in text]

    def _blobs(self, names):
        """Reads them in one go: a process for each would take most of the time."""
        out = subprocess.run(["git", "cat-file", "--batch"], input="".join(f"{self.names[x][1]}\n" for x in names).encode(), cwd=self.top,
                             capture_output=True, timeout=600).stdout
        at = 0
        for name in names:
            begin = out.index(b"\n", at) + 1
            end = begin + int(out[at:begin].split()[2])
            self.texts[name], at = out[begin:end], end + 1

    def text(self, name):
        """With `\\n` at the ends, so that it is as long on every system. A ValueError or OSError: it cannot be read."""
        if name not in self.texts:
            if self.at is None:
                self.texts[name] = (self.top / name).read_bytes()
            else:
                self._blobs([name])
        return self.texts[name].decode("utf-8-sig").replace("\r\n", "\n")

    def page(self, name):
        if name not in self.pages:
            self.pages[name] = Page(self.text(name))
        return self.pages[name]


def _above(name):
    while name := posixpath.dirname(name):
        yield name


def links(tree, doc):
    out, page = [], tree.page(doc)
    for line, to in page.links:
        dead, unseen = _aim(tree, doc, to.strip("<>").strip())
        tree.unseen.update([unseen] if unseen else [])
        out += [Fault(line, f"link {to}", f"`{to}`: {dead}")] if dead else []
    tree.unseen.update(+page.unseen)
    return out + page.faults


def _aim(tree, doc, to):
    """(why the link is dead, None), (None, what was not looked at) or (None, None): it leads somewhere."""
    if re.match(r"(https?:)?//", to, re.I):
        return None, "web addresses"
    if re.match(r"[a-z]:[\\/]|[~$]", to, re.I):
        return None, "paths of one machine"
    if kind := re.match(r"([a-z][\w+-]*):(?!\d)", to, re.I):
        return None, f"`{kind[1].lower()}:` addresses"
    path, _, head = to.partition("#")
    path, head, at = plain(unquote(path.split("?")[0])), plain(unquote(head)), None
    name = posixpath.normpath(posixpath.join("" if path[:1] == "/" else posixpath.dirname(doc), path.lstrip("/"))) if path else doc
    if f"{name}/".startswith("../"):
        return None, "links that lead out of the project"
    if name not in tree.names and (line := re.fullmatch(r"(.+?):(\d+)([-:]\d+)?", name)):
        name, at = line[1], int((line[3] or "")[1:] if (line[3] or " ")[0] == "-" else line[2])
    if name in tree.folders:
        return None, None
    if name not in tree.names:
        if name.split("/")[0] == ".work":
            return None, "links into `.work/`, which git does not hold"
        if any(x in tree.names for x in _above(name)):
            return None, "links into another repository or through a linked folder"
        like = next((x for x in [*tree.names, *tree.folders] if plain(x).lower() == name.lower()), None)
        return f"no file {name}" + (f"; there is {like}, and most systems tell capitals apart" if like else ""), None
    if line := re.fullmatch(r"L(\d+)(?:C\d+)?(?:-L?(\d+)(?:C\d+)?)?", head):
        at = int(line[2] or line[1])
    try:
        if at:
            has = len(tree.text(name).splitlines())
            return (f"{name} has {many(has, 'line')}", None) if at > has else (None, None)
        if not head or head == "top":
            return None, None
        if not name.lower().endswith(".md") or not tree.names[name][0].startswith("100"):
            return None, "places inside files that are no Markdown"
        return (None, None) if head in tree.page(name).heads else (f"no heading #{head} in {name}", None)
    except (OSError, ValueError):
        return None, "places in files that cannot be read"


def rules(tree):
    """`.kit/docs.json`, or None. An odd word in it is refused: a limit nobody reads would look kept."""
    if ".kit/docs.json" not in tree.names:
        return None
    try:
        said = json.loads(tree.text(".kit/docs.json"))
    except (OSError, ValueError) as e:
        common.refuse(f".kit/docs.json cannot be read: {e}", "correct that file")
    number = (int, float)
    if not isinstance(said, dict) or (odd := [key for key, value in said.items() if key not in RULES or type(value) not in (
            number if key == "band" else (type(RULES[key]),)) or not all(isinstance(x, number if type(value) is dict else str) for x in (
                value.values() if type(value) is dict else value if type(value) is list else ()))]):
        common.refuse(f".kit/docs.json: {', '.join(map(repr, odd)) if isinstance(said, dict) else 'no object'} does not fit",
                      f"its words are {', '.join(RULES)}; the form of each: kit docs --help")
    return {**RULES, **said}


def _of(table, name):
    """What a table of names and patterns says of this file: its own name counts first, then the longest pattern."""
    fit = [x for x in table if fnmatchcase(name, x)]
    return table.get(name, table[max(fit, key=len)] if fit else None)


def _kb(text):
    return len(text.encode()) / 1024


def _part(tree, path):
    """The text of `a.md` or of its part `a.md#3`, from the heading `## 3.` on; None: there is none."""
    name, _, part = path.partition("#")
    if name not in tree.names:
        return None
    if not part:
        return tree.text(name)
    fenced, inside, out = False, False, []
    for line in tree.text(name).splitlines(True):
        fenced ^= line.startswith("```")
        if line.startswith("## ") and not fenced:
            inside = line.startswith(f"## {part}.")
        out += [line] * inside
    return "".join(out) or None


def starts(tree, doc):
    """(its own limit in KB, {path: text or None}) of the line that names what a role reads at its start, or None."""
    line = next((x for x in map(START.search, tree.text(doc).split("\n")[:10]) if x), None)
    return line and (int(line[1]), {x: _part(tree, x.replace("\\", "/").removeprefix("./")) for x in re.findall(r"`([^`]+)`", line[2])})


def limits(tree, doc, law):
    """(faults, what stands over its limit or just below it). A size stops no job, it is told: the owner, "not strict rule but
    recommendation: avoid bloating things"."""
    out, over, text = [], [], tree.text(doc)
    size, limit = _kb(text), _of(law["limits"], doc)
    if limit is not None and size > limit:
        over.append(Fault(1, "size", f"{size:.1f} KB, its limit is {limit} KB"))
    elif limit is not None and size >= limit * NEAR:
        over.append(Fault(0, "near", f"{doc} {size / limit:.0%}"))
    if (longest := _of(law["lines"], doc)) is not None:
        for n, x in enumerate(text.split("\n"), 1):
            if (long := len(x.encode())) > longest:
                over.append(Fault(n, "long", f"a line of {long:,} bytes, the limit is {longest:,}: a search gives back the whole line"))
    found = law["start_reads"] and starts(tree, doc)
    if (most := _of(law["start_reads"], doc)) is None:
        return out + [Fault(1, "start limit", "names start reads, and .kit/docs.json has no limit for them")] * bool(found), over
    if not found:
        return [*out, Fault(1, "start line", "no `**Start reads** (at most <n> KB): ...` in its first ten lines")], over
    own, reads = found
    names = [x.partition("#")[0] for x in reads]
    total = sum(_kb(x or "") for x in reads.values())
    said = [f"allows itself {own} KB for its start, .kit/docs.json {most}"] * (own > most) + ["its start reads do not name itself"] * (doc not in names)
    said += [f"starts with `{x}`, and there is no such {'part' if '#' in x else 'file'}" for x, body in reads.items() if body is None]
    said += [f"starts with `{x}`, which is to be searched, never read whole" for x in names if any(fnmatchcase(x, y) for y in law["searched"])]
    over += [Fault(0, "near", f"{doc}, its start reads {total / own:.0%}")] * (own * NEAR <= total <= own)
    over += [Fault(1, "start size", f"its start reads have {total:.1f} KB, its limit is {own}")] * (total > own)
    over += [Fault(1, "start read", f"starts with `{x}`, which has {_kb(body):.1f} KB; one start read may have {ONE_KB}, if `limits` has no other for it")
             for x, body in reads.items() if _kb(body or "") > ONE_KB and _of(law["limits"], x.partition("#")[0]) is None]
    return [*out, *(Fault(1, x, x) for x in said)], over


def _rows(tree, docs):
    """[(doc, line, its words in backticks, those it is a row for: the first cell of a table, but for what it says in brackets;
    the first word of a point, when no sentence goes on from it)]."""
    out, clean = [], lambda x: re.sub(r"[:#].*|[,;]$", "", x).removeprefix("./")
    for doc in docs:
        with contextlib.suppress(OSError, ValueError):  # `faults` names a doc that cannot be read
            for n, row in enumerate(tree.text(doc).split("\n"), 1):
                if words := " ".join(re.findall(r"`([^`]+)`", row)).split():
                    cell = re.match(r"\s*\|((?:\\.|[^|\\])*)|\s*[-*+]\s+\**(`[^`]+`)(?!\**\s*\w)", row)
                    out.append((doc, n, [*map(clean, words)], [clean(x) for x in re.findall(r"`\s*([^`\s]+)[^`]*`", re.sub(r"\([^()]*`[^()]*\)", "", cell[1] or cell[2] or ""))] if cell else []))
    return out


def _ends(name):
    """`src/ui/run.py`, `ui/run.py`, `run.py`."""
    return [name[at:] for at in range(len(name)) if at == 0 or name[at - 1] == "/"]


def _maps(tree):
    """{the code map or the list of tools: its files}, of those that the project has."""
    home = common.docs(top=tree.top)
    home = home.relative_to(tree.top).as_posix() if home.is_relative_to(tree.top) else ".work"
    code = [x for x in tree.names if x == f"{home}/ARCHITECTURE.md" or x.startswith(f"{home}/architecture/") and x.endswith(".md")]
    return {f"{home}/ARCHITECTURE.md": code} | ({f"{home}/tools.md": [f"{home}/tools.md"]} if f"{home}/tools.md" in tree.names else {})


def unmapped(tree, law):
    """[(file, fault)]: a source without a row in the code map (a script in `tools/`: in the list of tools, if there is one), and a row for no file.

    The rule: a name with its folder (`ui/run.py`, or `ui/` and `run.py` in one row) stands for each file whose path ends so.
    A bare name stands for one file a row; files that no name with a folder stands for share those rows."""
    out, maps = [], _maps(tree)
    files, all_ends = {x: [] for x in maps}, {y for x in tree.names for y in _ends(x)}
    code, tools = [*maps, None][:2]
    for x in tree.names:
        if SOURCE.fullmatch(posixpath.splitext(x)[1]) and not x.startswith((KIT, *(f"{posixpath.dirname(y)}/" for y in maps))) and not NO_SOURCE.search(x):
            if any(fnmatchcase(x, y) for y in law["no_line"]):
                tree.unseen["files left out by `no_line`"] += 1
            else:
                files[tools if tools and x.startswith("tools/") else code].append(x)
    tree.mapped = code, files[code]
    for doc, pages in maps.items():
        if not pages:
            tree.unseen[f"source files without a row, for there is no {doc}"] += len(files[doc])
            continue
        said, left = Counter(), {}
        for page, n, words, heads in _rows(tree, pages):
            long = {f"{x}{y}" for x in words if x[-1:] == "/" for y in words if f"{x}{y}" in all_ends}
            said.update(long | {x for at, x in enumerate(words) if not any(f"{y}{x}" in long for y in words[:at])})  # a folder told of after the name takes nothing from it
            out += [(page, Fault(n, f"gone {x}", f"a row for `{x}`, and there is no such file")) for x in heads if x not in all_ends and re.fullmatch(r"\w[\w./-]*", x)
                    and SOURCE.fullmatch(posixpath.splitext(x)[1]) and ("/" in x or not x.endswith(".js"))]  # `three.js` is a library
        for x in files[doc]:
            if not any("/" in y and y in said for y in _ends(x)):
                left.setdefault(posixpath.basename(x), []).append(x)
        for name, some in left.items():
            if not said[name]:
                out += [(x, Fault(1, f"no line {name}", f"no line in {doc}")) for x in some]
            elif (n := len(some) - said[name]) > 0:
                out.append((doc, Fault(1, f"no line {name}", f"`{name}` stands in {many(said[name], 'row')}, for {len(some)} files: {', '.join(some)}; add the folder", n)))
    gone = [x.key[5:] for _, x in out if x.key.startswith("gone ")]
    built = common.run(["git", "check-ignore", *gone], 60, cwd=tree.top).stdout.split("\n") if gone else ()  # git does not show it, and it may be there
    return [(name, x) for name, x in out if x.key[5:] not in built]


def _folders(now, found, before):
    """The faults without those of a map of folders: a code map that lacks more than half of the files which were there before this lane. They are counted."""
    code, files = now.mapped
    bare = {name for name, x in found if x.key.startswith("no line") and x.why.endswith(code)}
    there = [x for x in files if x in before] or files
    if len(bare.intersection(there)) * 2 <= len(there):
        return found
    now.unseen[f"source files without a row in {code}, which has none for most of them, so it is taken as a map of folders"] += len(bare)
    return [(name, x) for name, x in found if not (x.key.startswith("no line") and (name == code or name in bare))]


def faults(tree, docs, law, mapped=True):
    """([(file, fault)], [(file, what is over its limit or near it)])."""
    out, over = [], []
    for doc in docs:
        try:
            some, soft = limits(tree, doc, law)
            out += [(doc, x) for x in [*links(tree, doc), *some]]
            over += [(doc, x) for x in soft]
        except (OSError, ValueError) as e:
            out.append((doc, Fault(1, "not read", f"not read, so nothing in it was looked at: {type(e).__name__} {e}")))
    if mapped:
        out += unmapped(tree, law)
        out += [(".kit/docs.json", Fault(1, f"gone {x}", f"names `{x}`, and there is no such file")) for x in {**law["limits"], **law["start_reads"]}
                if not re.search(r"[*?[]", x) and x not in tree.names]
    return out, over


def check(files, staged, whole):
    top = common.desk()
    now = Tree(top, "" if staged else None)
    law = rules(now)
    own = law or RULES
    docs = [x for x in now.docs if not any(fnmatchcase(x, y) for y in own["skip"])]
    now.unseen["docs left out by `skip`"] += len(now.docs) - len(docs)
    some = _asked(files, docs, top) if files else docs
    if not some:
        common.refuse("no doc to look at", "the setting `docs` of .kit/kit.json says which files are docs", 2)
    found, over = faults(now, some, own, not files)
    bases = _bases(top, staged)
    same = bases == [_sha(top, "HEAD")] and not staged and not common.git("status", "--porcelain", cwd=top)
    was, touched, gone, before = Counter(), {*now.names}, {}, {*now.names}
    if same:
        was, touched = _much(found), set()
    elif bases:
        past = [_before(top, base, now, found, own, staged) for base in bases]
        was, touched = functools.reduce(or_, (x[0] for x in past)), set.intersection(*(x[1] for x in past))
        gone = {x: y for x, y in past[0][2].items() if all(x in z[2] for z in past)}
        before = set().union(*(x[3] for x in past))
    found = _folders(now, found, before)
    lost = _lost(now, some, gone)
    new, old = _split(found, was)
    shown = [one for one in old if whole or same or one[0] in touched]
    grew = lambda doc: any(x.replace("\\", "/").removeprefix("./").partition("#")[0] in touched for x in starts(now, doc)[1])  # what a role reads at its start
    near = [(doc, x) for doc, x in over if whole or doc in touched or x.key.startswith("start ") and grew(doc)]
    for word, rows, most in (("NEW", new, None), ("told", lost, SHOWN), ("over", [x for x in near if x[1].line], None if whole else SHOWN), ("was there", shown, None if whole else SHOWN)):
        for name, x in rows[:most]:
            print(f"{word}  {name}:{x.line}: {x.why}")
        if most and len(rows) > most:
            print(f"{word}  {len(rows) - most:,} more")
    if full := [x.why for _, x in near if not x.line]:
        print(f"nearly full: {', '.join(full)}")
    _tell(now, some, docs, law, bases, same)
    print(f"DOCS {'red, ' + many(len(new), 'new fault') if new else 'ok'}, {many(len(old), 'fault')} there before (--all)"
          + f"; {many(len(over), 'limit')} full or nearly (kit docs sizes)" * bool(over))
    return 1 if new else 0


def _much(rows):
    out = Counter()
    for name, x in rows:
        out[name, x.key] += x.n
    return out


def _split(found, was):
    """(new, there before). A fault was there when `was` has as much of it; one of a single line also when it left another file since."""
    new, old, free = [], [], Counter()
    for (_, key), n in (was - _much(found)).items():
        free[key] += n * key.startswith(MOVES)
    for name, x in sorted(found, key=lambda one: (one[0], one[1].line)):
        have = next((c for c, key in ((was, (name, x.key)), (free, x.key)) if c[key] >= x.n), None)
        if have is not None:
            have[(name, x.key) if have is was else x.key] -= x.n
        (new if have is None else old).append((name, x))
    return new, old


def _sha(top, name):
    return common.run(["git", "rev-parse", "-q", "--verify", name], 60, cwd=top).stdout.strip()


def _bases(top, staged):
    """The commits that a fault may come from without being this lane's: where it left `main`, or the last commit; while a merge is under way also what comes in."""
    return [*dict.fromkeys(x if staged else common.git("merge-base", x, "main", cwd=top) for x in (_sha(top, "HEAD"), _sha(top, "MERGE_HEAD")) if x)]


def _before(top, base, now, found, law, staged):
    """(how much of each fault stood in `base`, under the name its file has now; the files changed since; {a file gone since: its new name or ""}; its files)."""
    def diff(*args):
        return common.git("diff", *args, "-z", *["--cached"] * staged, base, cwd=top).split("\0")
    moves = diff("-M", "--diff-filter=R", "--name-status")
    later = dict(zip(moves[1::3], moves[2::3]))
    names = {now: old for old, now in later.items()}
    changed = {x for x in diff("--name-only", "--no-renames") if x} | {x for x, (_, sha) in now.names.items() if not sha}
    docs = {names.get(name, name) for name, _ in found} | changed
    tree = Tree(top, base, sorted(x for x in docs if x.endswith(".md")))
    was = faults(tree, tree.docs, law, any(x.key.startswith(("no line", "gone ")) for _, x in found))[0]
    first = [x for x in _maps(now) if x not in tree.names]  # the lane brought the map itself: files without a row were there
    was += [(names.get(name, name), x) for name, x in found if x.key.startswith("no line") and any(name == y or x.why.endswith(y) for y in first)]
    return _much((later.get(name, name), x) for name, x in was), changed, {x: later.get(x, "") for x in tree.names if x not in now.names}, {*tree.names}


def _lost(now, docs, gone):
    """[(doc, fault)]: paths in backticks that lead nowhere since this lane took the file away."""
    ends = {y: x for x in gone for y in _ends(x) if "/" in y or y == x}
    for x in now.names if ends else ():
        for y in _ends(x):
            ends.pop(y, None)
    return [(doc, Fault(n, f"gone {x}", f"names `{x}`, which is gone here" + f"; it is {gone[ends[x]]} now" * bool(gone[ends[x]])))
            for doc, n, words, _ in (_rows(now, docs) if ends else ()) for x in dict.fromkeys(words) if x in ends]


def _asked(files, docs, top):
    out = []
    for file in files:
        at = Path(file).resolve()
        name = at.relative_to(top).as_posix() if at.is_relative_to(top) else file
        out += [x for x in docs if x == name or name == "." or x.startswith(f"{name}/")] or common.refuse(f"{file} is no doc of this project", "name a `.md` file that git shows, or a folder", 2)
    return [*dict.fromkeys(out)]


def _tell(now, some, docs, law, bases, same):
    pages = [now.pages[x] for x in some if x in now.pages]
    print(f"looked at {len(some):,} of {many(len(docs), 'doc')}: {many(sum(len(x.links) for x in pages), 'link')}, {many(sum(x.tables for x in pages), 'table')}; "
          f"held against {' and '.join(x[:8] for x in bases) or 'nothing, there is no commit yet'}" + "; nothing here is newer than main" * same)
    unseen = [f"{x}: {n:,}" for x, n in sorted(now.unseen.items()) if n]
    unseen += ["sizes and start reads: there is no .kit/docs.json"] if law is None else [
        f"{key} for no doc: {', '.join(gone)}" for key in ("limits", "start_reads", "lines") if (gone := [x for x in law[key] if re.search(r"[*?[]", x) and not any(fnmatchcase(y, x) for y in docs)])]
    unseen += ["the code map: files were named"] * (len(some) < len(docs))
    print("not looked at: " + "; ".join(unseen or ["nothing that is known"]))


def sizes():
    tree = Tree(common.desk())
    law, rows, free = rules(tree) or RULES, [], []
    for doc in tree.docs:
        try:
            size, limit = _kb(tree.text(doc)), _of(law["limits"], doc)
            rows += [(size / limit, f"{doc:<50} {size:7.1f} of {limit} KB")] if limit else []
            free += [] if limit else [(size, doc)]
            if _of(law["start_reads"], doc) is not None and (found := starts(tree, doc)):
                total = sum(_kb(x or "") for x in found[1].values())
                rows.append((total / found[0], f"{doc + ': its start reads':<50} {total:7.1f} of {found[0]} KB"))
        except (OSError, ValueError) as e:
            print(f"not read: {doc}: {e}")
    for part, text in sorted(rows, reverse=True):
        print(f"{part:4.0%} {text}{'  OVER' * (part > 1)}")
    if free:
        print(f"no limit: {many(len(free), 'doc')}, {sum(x for x, _ in free):,.0f} KB; the biggest: "
              + ", ".join(f"{doc} {size:.0f} KB" for size, doc in sorted(free, reverse=True)[:10]))
    return 0
