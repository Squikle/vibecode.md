"""The backlog: its rows in order, and which of them may start. The table's order is the order; `#` is a row's own number.

For other parts: `order()`, `next_up()`, `stops(id)`, `why_not(id)`, `about(id, touch)`, `landed(tree, id)`, `missing(tree, id, left)`,
`wished(spec, top)`, `by_hand(tree)`."""
import functools
import re
import time
from pathlib import Path
from types import SimpleNamespace

import common
from engine import said as quotes
from plan import decisions, docs, log, names, passes, word, yes
from plan.book import RAW, SAME, WAITS, Backlog
from plan.table import EMPTY, TICK, plain

ID = re.compile(r"[a-z0-9][a-z0-9._-]{0,59}")  # what `kit start` takes: a row becomes the job of the same name
# A row starts by itself only when each part of its status is one that says nothing against it. Any other text is for a person
# to look at: no list of words that hold a row back is ever whole.
READY = re.compile(r"(?:(?:optional|nice to have),? *)?(?:ready\b(?: to (?:build|start)\b)?|(?=starts with\b))", re.I)
SIZE = r"[~≈]?\s?(?:\d+(?:[.,]\d+)?|½|half an?|an?|one)(?:\s?[-–]\s?\d+)?\s?(?:h|hours?|d|days?|min|minutes?|sessions?)(?: \(my guess\))?"
HARMLESS = re.compile(rf"(?:very )?(?:light|heavy|small|medium|big|(?:low|high) priority)|optional|nice to have|research|no behaviour change|one lane"
                      rf"|beside any lane|{SIZE}|starts with an? (?:\w+ ){{0,2}}(?:measurement|spike|reproduction|reading|test|case|trace|probe)|", re.I)
STAMPS = ("coord", "owner", "groomed", "planned", "how to build")
ONCE = re.compile(r"(?:once|after|when|as soon as|if)\b([^()]*)", re.I)
FILLER = re.compile(r"\b(?:once|after|when|as|soon|if|both|and|is|are|has|have|been|merged?|merges|built|done|lands?|landed)\b|[\s,.;:&]", re.I)
ASIDE = re.compile(r"\([^()]*\)")
ARCHIVE = "reports", "archive", "backlog-merged.md"
OWED = "the owner says yes or no"  # the status of a row for what a job left out


class Now:
    """What keeps a row from its start, asked once for all rows of a backlog."""

    def __init__(self, book):
        self.book, self.held, self._over = book, passes.held(), {}
        self.open = set(book.ids) - {None}
        self.by_number = {row.number: row.id for row in book.rows if row.number is not None}

    @functools.cached_property
    def jobs(self):
        from branch import state
        return {b["id"]: b["state"] for b in state.batches()}

    @functools.cached_property
    def merges(self):
        """Every name in a heading or a table's line of the list of merges."""
        text = common.read(docs.where("MERGES.md", top=self.book.top)) or ""
        gone = common.read(docs.where(*ARCHIVE, top=self.book.top)) or ""
        return {x.strip(".") for line in text.splitlines() if line.startswith(("#", "|")) for x in re.findall(r"[a-z0-9][a-z0-9._-]*", line)} \
            | {m[1] for line in gone.splitlines() if line.startswith("|") and (m := TICK.search(line))}

    @functools.cached_property
    def said(self):
        return log.newest(self.book.top)

    @functools.cached_property
    def stamp(self):
        return re.compile(rf"\((?:{'|'.join(map(re.escape, (word.stamp(self.book, self.said), *STAMPS)))}) \d{{4}}-\d\d-\d\d\)", re.I)

    def stops(self, name, row=None):
        """What nobody may start over: its plan is not checked, it is on hold, or the owner dropped it."""
        if self.said.get(name) == "drop":  # also when it is no row any more, or somebody wrote it back
            return "the owner dropped it"
        if name in self.held:
            return self.held[name]
        status = _status(row) if row else ""
        if row and self.said.get(name) == "hold":  # also when somebody has written another status since
            return "the owner put it on hold" + (f": {status}" if status.lower().startswith("held") else "")
        return f"it is on hold: {status}" if status.lower().startswith("held") else ""

    @functools.cached_property
    def left(self):
        return log.left(self.book.top)

    def why(self, row):
        """Nothing when the row may start now, else why not, in one sentence."""
        if not row.id:
            return "it has no name: put one in backticks at the start of its Batch cell"
        if (job := self.jobs.get(row.id)) and job != "closed":
            return f"it is merged: kit plan done {row.id}" if job == "merged" else f"it is at work already ({job})"
        if why := self.stops(row.id, row):
            return why
        status = _status(row)
        if not (ready := READY.match(status)):
            return f"its status: {status}" if status else "it has no status"
        waits = [row.get(x) for x in WAITS]
        for part in self.stamp.sub("", status[ready.end():]).split(";"):
            part = part.strip(" ,.:")
            once = ONCE.fullmatch(part)
            if once and TICK.search(once[1]) and not FILLER.sub("", TICK.sub("", once[1])):
                waits.append(once[1])
            elif not all(HARMLESS.fullmatch(x.strip()) for x in re.split(r",\s", part)):
                return f"look: {status}"
        if why := next(filter(None, map(self._waits, waits)), "") or self._beside(row):
            return why
        spec = self.book.spec(row)
        return f"its spec {docs.short(spec, self.book.top)} is not there" if spec and not spec.is_file() else ""

    def _waits(self, cell):
        """A cell names rows by their name or their number. What else stands there no code can judge: it holds the row."""
        if EMPTY.fullmatch(cell):
            return ""
        said = ASIDE.sub(" ", cell)
        rest, waits = FILLER.sub(" ", TICK.sub(" ", said)), TICK.findall(said)
        if rest.strip() and not re.sub(r"[\d\s]", "", rest):
            for number in map(int, rest.split()):
                if number not in self.by_number:
                    return f"it waits for row {number}, which is not in the backlog"
                waits.append(self.by_number[number])
            rest = ""
        for name in waits:
            if name in self.open:
                return f"it waits for `{name}`"
            if not self.over(name):
                return f"it waits for `{name}`, which is no row, and nothing shows it as merged"
        return f"it waits for: {cell}" if rest.strip() or not waits else ""  # also `nothing (until they say so)`

    def over(self, name):
        """Is a row that is not there any more done? By its finished spec, its job, `kit plan done`, the list of merges or the archive."""
        if name not in self._over:
            self._over[name] = (docs.where("specs", "done", f"{name}.md", top=self.book.top).is_file()
                                or self.jobs.get(name) == "merged" or name in self.left or name in self.merges)
        return self._over[name]

    def _beside(self, row):
        """Another row on the same files that is being built: two at once would clash."""
        cell = row.get(*SAME)
        if not cell and (spec := self.book.spec(row)):
            head = (common.read(spec) or "").splitlines()[:15]
            cell = next((x.split(":", 1)[1] for x in head if x.lower().startswith("same files as:")), "")
        for name in TICK.findall(cell):
            if name != row.id and self.jobs.get(name) not in (None, "merged", "closed", "queued"):
                return f"it touches the same files as `{name}`, which is being built"
        return ""


def _status(row):
    return row.get("status").replace("*", "").strip()


def order(top=None):
    """Every name in the backlog, the first one first. None there: an empty list."""
    return [x for x in Backlog(top or common.home()).ids if x]


def stops(name, top=None):
    """Why this row may not start, whoever asks: nobody has checked its plan, it is on hold, or the owner dropped it. Else "", so also
    for a name that is no row. `why_not` has the reasons that pass by themselves too, such as a wait for another row."""
    book = Backlog(top or common.home())
    return Now(book).stops(name, next((x for x in book.rows if x.id == name), None))


def why_not(name, top=None):
    """Why this row may not start now, "" when it may. None: it is no row."""
    book = Backlog(top or common.home())
    row = next((x for x in book.rows if x.id == name), None)
    return Now(book).why(row) if row else None


def next_up(top=None):
    """(the first row that may start or None, [(row, why)] of those before it)"""
    book, passed = Backlog(top or common.home()), []
    now = Now(book)
    for row in book.rows:
        if not (why := now.why(row)):
            return row, passed
        passed.append((row, why))
    return None, passed


def about(name, touch=(), top=None):
    """What a job must know before it begins: its spec, then each decision that binds it; `file:line: ` and one sentence each."""
    top = Path(top or common.home())
    book = Backlog(top)
    row = next((x for x in book.rows if x.id == name), None)
    spec = book.spec(row) if row else None
    if not spec:
        there = (docs.where("specs", *sub, f"{name}.md", top=top) for sub in ((), ("done",)))
        spec = next((x for x in there if x.is_file()), None)
    text, out = (common.read(spec) if spec else None) or "", []
    if spec:
        head = next((x.strip("# ") for x in text.splitlines() if x.startswith("#")), name)
        out.append(f"{docs.short(spec, top)}:1: the spec: {head}" if text else f"{docs.short(spec, top)}: the spec of `{name}` is not there")
    return out + decisions.binding(name, list(touch or []), text, top)


def by_hand(tree):
    """`decisions.by_hand`: a merge asks here before it gives the numbers."""
    return decisions.by_hand(tree)


def landed(tree, name):
    """The row leaves the backlog and its spec goes to `specs/done/`, in the checkout `tree`: the files that changed, from its
    root on. Nothing is committed. A second call changes nothing. The row itself is kept, word for word, in the archive. A spec that
    another open row or a wish names stays."""
    files, moves = _leaves(Path(tree), name)
    docs.write(files, moves)
    return [x.relative_to(tree).as_posix() for x in (*files, *(path for pair in moves for path in pair)) if x.is_relative_to(tree)]


def _leaves(tree, name):
    """({file: its text}, [(old path, new path)]) of a row that is done. Nothing is written."""
    book = Backlog(tree)
    mine = [book.one(name)] if name in book.ids else []
    specs = docs.where("specs", top=tree)
    spec = (book.spec(mine[0]) if mine else None) or specs / f"{name}.md"
    used = any(x not in mine and (other := book.spec(x)) and other.resolve() == spec.resolve() for x in book.rows)
    goal = specs / "done" / spec.name if spec.is_file() and spec.parent.resolve() == specs.resolve() and not (used or wished(spec, tree)) else None
    if goal and goal.exists():
        common.refuse(f"{docs.short(goal, tree)} is there already", f"move {docs.short(spec, tree)} by hand, under another name")
    files = {book.path: (book.raw, book.table.move(mine, None, []))} if mine else {}
    if mine:
        path, first = docs.where(*ARCHIVE, top=tree), next(x[0] for x in book.table.heads if x[0] <= mine[0].n < x[1])
        old = docs.read(path)
        files[path] = old, _archived(old or docs.form("archive.md"), mine[0].line, book.table.lines[first - 2:first])
    return files, [(spec, goal)] if goal else []


def _archived(text, row, head):
    """The text with this row under the day of today, the newest first, below the headings that it had in the backlog."""
    end, day = "\r\n" if "\r\n" in text else "\n", f"## {time.strftime('%Y-%m-%d')}"
    lines, row, head = text.splitlines(), row.rstrip("\r\n"), [x.rstrip("\r\n") for x in head]
    if row in lines:
        return text
    at = next((n for n, x in enumerate(lines) if x.startswith("## ")), len(lines))
    if lines[at:at + 1] != [day]:
        lines[at:at] = [*[""] * bool(at and lines[at - 1].strip()), day, "", *head, row, ""]
    elif lines[at + 2:at + 4] == head:
        lines.insert(at + 4, row)
    else:
        lines[at + 1:at + 1] = ["", *head, row]
    return end.join(lines).rstrip() + end


def wished(spec, top):
    """Where a line of `.work/inbox` still names this spec: a wish in it is not built yet. "" when none does."""
    name = docs.short(spec, top)
    return next((f".work/inbox/{path.name}:{n}" for path in sorted((common.work() / "inbox").glob("*.md"))
                 for n, line in enumerate((common.read(path) or "").splitlines(), 1) if name in line), "")


def missing(tree, job, left):
    """A row for each thing that a job left out, `[{"row", "what", "why"}]`, at the end of the backlog in the checkout `tree`: the files
    that changed. Nothing is committed. None for one that the owner has spoken about or that was built since. Without a table to
    write in there are no rows: the job's record still has them."""
    book = Backlog(tree)
    was = book.raw
    book = Backlog(tree, docs.form("backlog.md")) if was is None else book
    now = Now(book)
    new = [x for x in left if x["row"] not in book.ids and x["row"] not in now.said and not now.over(x["row"])]
    if not new or not book.table.heads:
        return []
    _, end, head, _ = book.table.heads[-1]
    known = [(x.number, x.id) for x in book.rows]
    lines = [_line(head, {"batch": f"`{x['row']}` missing: {x['what']}", "what": f"left out of `{job}`: {x['why']}", "status": OWED, "spec": "none",
                          **dict.fromkeys(WAITS, "nothing"), **dict.fromkeys(SAME, "none"), "#": names.take(x["row"], job, x["what"], known, again=True)}) for x in new]
    docs.write({book.path: (was, book.table.move([], end, lines))})
    return [book.path.relative_to(tree).as_posix()] if book.path.is_relative_to(tree) else []


def _line(head, values):
    return "| " + " | ".join(plain(values.get(x, "-")) for x in sorted(head, key=head.get)) + " |"


def done(name, top=None):
    """`landed` by hand, committed. ([what changed], [rows that still name it as what they wait for], not committed: why)"""
    from branch import missing  # it imports this file
    if any(x["row"] == name for x in missing.waiting(None)):
        common.refuse(f"a job left `{name}` out, and the owner has said neither yes nor no to it", f"{missing.HOW}. Built since: the report of the job that did it says Covers: {name}")
    top = common.desk(top)
    with docs.hold(top):
        if word.shut([name], top):
            common.refuse(f"`{name}` is on hold for the owner's yes, and that opens on their words alone; nothing changed",
                          f"ask them and name it; then kit plan word \"<their words>\" --rows {name} --status ready, and this again")
        files, moves = _leaves(top, name)
        spec = docs.where("specs", "done", f"{name}.md", top=top)
        if files and not spec.is_file() and spec not in [new for _, new in moves] and name not in log.left(top):  # then only this line shows it
            files.update([log.entry([name], "done", "kit plan done", top=top, kind="DONE")])
        said = docs.save(files, f"Backlog: {name} is done", moves) if files or moves else docs.finish(top)
        waits = [x.id for x in Backlog(top).rows if name in TICK.findall(x.get(*WAITS)) and x.id]
    return [docs.short(x, top) for x in (*files, *(path for pair in moves for path in pair))], waits, said


def into_pass(name, ids):
    """Puts rows that are there into a planning pass. One that still needs grooming is `ready` with it, for the pass holds it; what
    else its status says stays. ([(old line, new line)] of those, what to say when it is not committed)"""
    with docs.hold(common.desk()):
        book = Backlog().need()
        picked = [book.one(x) for x in ids]
        passes.join(name, [(x.number, x.id) for x in picked])
        said = log.newest(book.top)
        raw = [x.id for x in picked if x.get("status").lower().startswith(RAW) and said.get(x.id) != "hold"]
        ended = "" if raw else docs.finish(book.top)
    changes, _, said = word.word(f"planned in the pass {name}", raw, "status", status=lambda old: "ready" + old[len(RAW):]) if raw else ([], "", ended)
    return changes, said


def add(name, title, by, *, spec=False, plan=None, status="", waits="", same="", more=(), place=("end", None), found=None, top=None):
    """A new row, and with `spec` its file. `found`: the owner's message, by `yes.need`. (its number, its status, [files], what to
    say when they are not committed)"""
    if not ID.fullmatch(name):
        common.refuse(f"{name!r} cannot name a row", "1-60 of a-z 0-9 . _ -, the first a letter or a digit: the job gets the same name", 2)
    if not title.strip():
        common.refuse("no title", "say what the owner gets, in one line", 2)
    top = common.desk(top)
    if plan:
        passes.room(plan, [name])
    with docs.hold(top):
        book, says = Backlog(top), f"Backlog: add {name}"
        was = book.raw
        if name in book.ids and (ended := docs.finish(top, says)):  # the run that added it was cut before its commit
            row = book.one(name)
            return row.number, row.get("status"), [], ended
        book = Backlog(top, docs.form("backlog.md")) if was is None else book.need()
        last = _refuse_known(name, found, book)
        status = status or ("ready" if plan else RAW)  # a pass holds its rows itself
        path = docs.where("specs", f"{name}.md", top=top)
        values = {"batch": f"`{name}` {title}", "status": status, "spec": f"`{docs.short(path, top)}`" if spec or path.is_file() else "none",
                  **{x: waits or "nothing" for x in WAITS}, **{x: same or "none" for x in SAME}}
        how, anchor = place
        anchor = book.one(anchor) if anchor else None
        head = next(x for x in book.table.heads if x[0] <= anchor.n < x[1]) if anchor else book.table.heads[0 if how == "top" else -1]
        for column, text in more:
            if column.lower() not in head[2] or column == "#":
                common.refuse(f"no column {column!r} to fill", f"one of {', '.join(x for x in head[2] if x != '#')}", 2)
            values[column.lower()] = text
        at = head[1] if how == "end" else head[0] if how == "top" else anchor.n + (how == "after")
        new = lambda number: book.table.move([], at, [_line(head[2], {**values, "#": number})])
        files = dict([log.entry([name], "back", found=found, top=top)]) if last == "drop" else {}
        if last != "drop" and (broken := word.new_faults(book, new(0))):
            common.refuse(f"it would stand against the owner's word: {'; '.join(broken)}", "leave --top, --after or --before out")
        number = names.take(name, by, title, [(x.number, x.id) for x in book.rows], again=last in ("drop", "back"))
        files[book.path] = was, new(number)
        if spec and not path.is_file():
            files[path] = None, _spec(name, title, found, status, waits, same)
        if plan:
            passes.join(plan, [(number, name)])
        yes.store(found, [name], new=True)  # before the commit, for a run may be cut
        said = docs.save(files, says)
    return number, status, [docs.short(x, top) for x in files], said


def _refuse_known(name, found, book):
    """A name that is there, that was built, or that the owner dropped: that one comes back only on a newer word of theirs, which
    names it. Any other new row is made from the message, so it needs no name in it. Gives the owner's newest move of it."""
    if name in book.ids or name in order():
        common.refuse(f"`{name}` is a row already", f"kit plan for {name} shows it; or another name")
    if docs.where("specs", "done", f"{name}.md", top=book.top).is_file():
        common.refuse(f"`{name}` was built already, its spec is in specs/done/", "another name for what is new")
    last = log.last(book.top, common.main_checkout(book.top)).get(name, ("",))[0]
    if last == "drop" and not found:
        common.refuse(f"the owner dropped `{name}`", 'add it again only on their word: --words "<their words>"')
    if found:
        mine = found if last == "drop" else {**found, "rows": [name]}
        yes.check(mine, SimpleNamespace(id=name, title="", number=None), book)
        found["since"] = mine["since"]
    return last


def _spec(name, title, found, status, waits, same):
    quote = (f"The owner, {found['at'][:10]}: \"{' '.join(quotes.shown(common.engine(), found).split())}\"" if found
             else "The owner's words and nothing else, quoted, each with its date and the number of its message.")
    fill = {"title": title, "id": name, "status": status, "waits": waits or "nothing that is open", "same": same or "none", "words": quote}
    return re.sub(r"\{(\w+)\}", lambda m: fill.get(m[1], m[0]), docs.form("spec.md"))
