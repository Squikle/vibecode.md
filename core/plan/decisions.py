"""Decisions that a later job must obey: one row each in `DECISIONS.md`, in one table or in several under headings.

On `main` a decision gets the next number. A lane writes `DNEW-<its branch>`, for two lanes would take the same number; the
merge gives the number then. `by_hand` finds the numbers that nobody handed out."""
import collections
import re
import time
from pathlib import Path

import common
from plan import docs, log
from plan.table import TICK, Tables, plain

WHERE = ("binds", "where")  # the column that names files and jobs
SOME = r"(?:decisions?\s+)?((?:#?\d{1,4}(?!\d|-0|-\d+-)(?:\s*(?:,|&|and|or|to|[-\u2013])\s*(?=#?\d))?)+)"  # `2026-01-03` is none
RANGE = re.compile(r"(\d+)(?:\s*(?:to|[-\u2013])\s*#?(\d+))?")
WIDEST = 20  # from its first to its last number: "2 to 900" is no range of decisions
CITED = re.compile(rf"\bdecisions?(?:\.md)?[`)\]]*,?\s+(?:rows?\s+)?{SOME}|\bD(\d{{3}})\b", re.I)
CHANGES = re.compile(rf"\b(?:amend|supersed|replac|overrul|chang)(?:e?s|ing)\s+{SOME}", re.I)
CHANGED = re.compile(rf"\b(?:amend|supersed|replac|overrul|chang)ed\s+by\s+{SOME}", re.I)
GONE = re.compile(r"\b(superseded by [^:;.)]{1,60}|withdrawn)", re.I)
REASON = re.compile(r" \((?:the owner, \d{4}-\d\d-\d\d \d\d:\d\d: .*|[^()]*(?:\([^()]*\)[^()]*)*\(\d{4}-\d\d-\d\d, not the owner's word\))\)")  # as `decide` writes it
LONG = 200


class Decisions:
    def __init__(self, top, text=None):
        self.path = docs.where("DECISIONS.md", top=top)
        self.raw = docs.read(self.path) if text is None else text
        self.table = Tables(self.raw or "", "#", "decision")
        self.rows = self.table.rows

    def numbers(self):
        return [int(x.get("#")) for x in self.rows if x.get("#").isdigit()]


def cited(text, pattern=CITED):
    """Every number that a text names as a decision: "decision 12", "decisions 3, 4 and 7", "365 to 372", "D382"."""
    out = set()
    for a, b in (x for m in pattern.finditer(text) for x in RANGE.findall(m[m.lastindex])):
        out |= {*range(int(a), int(b) + 1)} if b and 0 < int(b) - int(a) <= WIDEST else {int(x) for x in (a, b) if x}
    return out


def sentence(row):
    """A decision in one sentence: what stands in bold at its start, else up to the first full stop. ` ...` behind it: more stands
    there, such as its "unless"; a model takes what is told as the whole of it."""
    text = row.get("decision").strip()
    bold = re.match(r"\*\*(.+?)\*\*", text)
    said = bold[1] if bold else re.split(r"(?<=[.;])\s+(?=[A-Z`*(])", text, maxsplit=1)[0]
    gone = GONE.search(text)
    more = text[bold.end() if bold else len(said):].replace(gone[0] if gone else "", "").strip(" .()")
    if len(said) > LONG:
        said, more = said[:LONG - 4].rsplit(" ", 1)[0], True
    return said + " ..." * bool(more) + (f" ({gone[0]})" if gone and gone[0] not in said else "")


def _names(row):
    """What the row binds: names in backticks of the column for it. A table without one, or an empty cell: of the whole row."""
    return TICK.findall(row.get(*WHERE)) or TICK.findall(row.line)


def _same_place(name, path):
    """Does a name in a decision mean this file or folder? It may be a folder above it, a file below it, have a star, or be
    only the end of a path."""
    a, b = (x.replace("\\", "/").strip("/").lower() for x in (name, path))
    if not a or not b or not re.search(r"[/\\.]", name) or " " in a:
        return False
    if "*" in a:
        return bool(re.match(".*".join(map(re.escape, re.split(r"\*+", a))) + r"(/|$)", b))
    return a == b or b.startswith(a + "/") or a.startswith(b + "/") or b.endswith("/" + a)


def binding(name, touch, spec, top):
    """`file:line: number: sentence` of each decision for a job: first those that name it or that its spec names, then those of
    the files it touches. The one that changed another comes right behind it."""
    book = Decisions(top)
    named, first, second = cited(spec), [], []
    for row in book.rows:
        number = row.get("#")
        if name in TICK.findall(row.line) or number == f"DNEW-{name}" or number.isdigit() and int(number) in named:
            first.append(row)
        elif any(_same_place(x, path) for x in _names(row) for path in touch):
            second.append(row)
    later = collections.defaultdict(list)
    for row in book.rows:
        for number in cited(row.get("decision"), CHANGES):
            later[str(number)].append(row)
        for number in cited(row.get("decision"), CHANGED):
            later[row.get("#")] += [x for x in book.rows if x.get("#") == str(number)]
    out = []
    for row in first + second:
        out += [x for x in (row, *later[row.get("#")]) if x not in out]
    return [f"{docs.short(book.path, top)}:{row.n + 1}: {row.get('#')}: {sentence(row)}" for row in out]


def lane(top):
    """The name behind `DNEW-` in this checkout: its branch, "" when it stands on none. None on `main`."""
    branch = common.run(["git", "symbolic-ref", "-q", "--short", "HEAD"], 60, cwd=top).stdout.strip()
    return None if branch == "main" else re.sub(r"[^\w.-]", "-", branch.rsplit("/", 1)[-1])


def decide(text, *, found=None, why="", binds="", under="", top=None):
    """Writes one down. `found`: the owner's message, by `yes.need`. (its number or `DNEW-..`, its file, the heading it stands under, what to say when it is not
    committed). The same text again changes nothing and gives what stands there."""
    if not text.strip():
        common.refuse("no decision", "say in one sentence what holds from now on", 2)
    if not found and not why.strip():
        common.refuse("no reason", 'give the owner\'s words with --words "<...>", or, when it is not their word, --why "<...>"', 2)
    top = common.desk(top)
    if (mine := lane(top)) == "":
        common.refuse(f"{top} stands on no branch", "git switch to the job's branch: the decision is named after it")
    with docs.hold(top):
        book = Decisions(top)
        if (was := book.raw) is None:
            book = Decisions(top, docs.form("decisions.md"))
        if not book.table.heads:
            common.refuse(f"no table with the columns # and Decision in {docs.short(book.path, top)}", "give it one: | # | Decision | Why | Where |")
        text = plain(text)
        if there := next((x for x in book.rows if _says(x, text)), None):
            return there.get("#"), docs.short(book.path, top), "", docs.finish(top) or "it stands there already, nothing changed"
        heads = [h for h in book.table.heads if under.lower() in h[3].lower()]
        if not heads or under and len(heads) > 1 and not (heads := [h for h in heads if h[3].lower() == under.lower()]):
            common.refuse(f"{under!r} is not one heading of {docs.short(book.path, top)}", f"one of: {'; '.join(h[3] for h in book.table.heads)}", 2)
        _, end, col, title = heads[-1]
        number = _free(mine, book) if mine else str(max([*book.numbers(), 0]) + 1)
        today = time.strftime("%Y-%m-%d")
        reason = f"the owner, {found['at'][:16].replace('T', ' ')}: \"{plain(log.first(found))}\"" if found else ""
        reason = "; ".join(x for x in (reason, plain(why) if reason else f"{plain(why)} ({today}, not the owner's word)") if x)
        values = {"#": number, "decision": text if "why" in col else f"{text} ({reason})", "why": reason, **{x: binds or "-" for x in WHERE}}
        line = "| " + " | ".join(plain(values.get(x, "-")) for x in sorted(col, key=col.get)) + " |"
        said = docs.save({book.path: (was, book.table.move([], end, [line]))}, f"Decide {number}: {_short(text)}")
    return number, docs.short(book.path, top), title, said


def _says(row, text):
    """Is this the row of that very text? In a table with no column for the reason `decide` writes it behind the text, in brackets. Any other
    bracket belongs to another decision: a second row loses nothing, and one that is not written is lost."""
    have, text = (x.replace("**", "") for x in (row.get("decision"), text))
    return have == text or "why" not in row.col and have.startswith(text) and bool(REASON.fullmatch(have[len(text):]))


def _free(mine, book):
    """`DNEW-<lane>`, and `-2` behind it for its second one."""
    have = {x.get("#") for x in book.rows}
    return next(x for n in range(1, len(have) + 2) if (x := f"DNEW-{mine}" + f"-{n}" * (n > 1)) not in have)


def _short(text):
    text = re.sub(r"[`*\"$\\]", "", text)  # it goes through a shell when the owner commits by hand
    return text if len(text) <= 60 else text[:57].rsplit(" ", 1)[0] + "..."


def twice(top):
    counted = collections.Counter(Decisions(top).numbers())
    return [f"decision {n} stands {k} times" for n, k in sorted(counted.items()) if k > 1]


def by_hand(tree):
    """`file:line: ...` of each decision whose number nobody handed out.

    In a lane that is every number which `main` did not have where the lane last took it in: a lane gets `DNEW-<branch>`.
    Ask before the merge gives the numbers. On `main` it is one that a commit brought which is neither a merge nor
    `kit decide`'s own, from the first `kit decide` on: before that all were written by hand. Docs that git never sees: none."""
    tree = Path(tree)
    book = Decisions(tree)
    if not book.rows or not book.path.is_relative_to(tree):
        return []
    file = book.path.relative_to(tree).as_posix()
    if (mine := lane(tree)) is not None:
        base = common.run(["git", "merge-base", "HEAD", "refs/heads/main"], 60, cwd=tree).stdout.strip()
        old = common.run(["git", "show", f"{base}:{file}"], 60, cwd=tree) if base else None
        if not old:
            return []
        new = collections.Counter(book.numbers()) - collections.Counter(Decisions(tree, old.stdout if not old.returncode else "").numbers())
        fix = f"write DNEW-{mine or '<branch>'}, the merge gives the number"
    else:
        new, fix = _brought(tree, file), "leave the next one to `kit decide`"
    out = []
    for row in reversed(book.rows):  # of two with one number the lower one is the newer
        if row.get("#").isdigit() and new[int(row.get("#"))] > 0:
            new[int(row.get("#"))] -= 1
            out.insert(0, f"{file}:{row.n + 1}: number {row.get('#')} was written by hand: {fix}")
    return out


def _brought(tree, file):
    """Numbers that a commit of `main` itself added which was not `kit decide`'s."""
    log = common.run(["git", "log", "--first-parent", "--no-merges", "--reverse", "-p", "-U0", "--no-color", "--no-ext-diff",
                      "--format=%x00%s", "refs/heads/main", "--", file], 60, cwd=tree)
    began, new = False, collections.Counter()
    for part in log.stdout.split("\0")[1:]:
        says, _, diff = part.partition("\n")
        given = re.match(r"Decide (\d+): ", says)
        began = began or bool(given)
        if began:
            here = collections.Counter(map(int, re.findall(r"^\+\| *(\d+) *\|", diff, re.M)))
            here.subtract(map(int, re.findall(r"^-\| *(\d+) *\|", diff, re.M)))
            if given:
                here[int(given[1])] = 0
            new.update(here)
    return new


def question(text, choice, change="", by="", top=None):
    """A question that is left open, with what holds until the owner answers."""
    top = common.desk(top)
    with docs.hold(top):
        path = docs.where("QUESTIONS.md", top=top)
        was = docs.read(path)
        table = Tables(was or docs.form("questions.md"), "question")
        if not table.heads:
            common.refuse(f"no table with the column Question in {docs.short(path, top)}", "give it one: | Question | Choice taken | Where to change it | Asked by |")
        if any(x.get("question") == plain(text) for x in table.rows):
            return docs.short(path, top), docs.finish(top) or "it stands there already, nothing changed"
        _, end, col, _ = table.heads[0]
        values = {"question": text, "choice taken": choice, "where to change it": change or "-", "asked by": by or lane(top) or "main"}
        rest = [x for x in ("choice taken",) if x not in col]
        if rest:
            values["question"] = f"{text} Until the answer: {choice}"
        line = "| " + " | ".join(plain(values.get(x, "-")) for x in sorted(col, key=col.get)) + " |"
        said = docs.save({path: (was, table.move([], end, [line]))}, f"Question: {_short(text)}")
    return docs.short(path, top), said
