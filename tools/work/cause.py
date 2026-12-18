"""A merge's cause (`merge-cause`): the refs a `--from` text names, and the default when none is given.

A ref is a backticked batch id (`autodeploy`), a backticked docs path (`docs/specs/done/x.md`, `docs/QUESTIONS.md`,
`docs/DECISIONS.md#274`), a backticked red test (`x.spec.ts:12`, `src/x.test.ts`, `tests/test_x.py::test_y`), or
the owner's word with its day (`Owner 2026-11-24: "<quote>"`, `Owner, 2026-11-24 19:4x: ..` too; any capitalized
name works in place of Owner). The default (`default_cause`): the batch's spec, done or open, then the refs on the
`From:` line of its lane's report. Used by merge-log.py (which refuses a text with no ref), `gate.py ship` (the
default when `--from` is not given) and integrate.py (refuses early), so a batch nobody can trace back never merges.
The one reader of a batch's `.work/<id>/`: `reports` (the newest `report-N.md` first), `report_cause` (the reports'
`From:`, the brief's, the brief itself), `row_none` (`Row: none`), `handover_rows`, `try_in` (the default Try of
`gate.py ship` and merge-log.py: the spec's, else the report's), `try_refusal` (integrate.py's `RELATIVE TRY`),
`tests_gone` (integrate.py's `TEST GONE`).
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import re
from collections import Counter
from pathlib import Path

VAULT = Path(__file__).resolve().parents[1] / "vault"  # vault_parse.py: the one reading of a spec's Try line
_spec_try = []                                          # [the reader, or None once it was found missing]

WORD = r'[A-Z][\w-]*,? \d{4}-\d\d-\d\d(?: \d\d:\d[\dx])?: ["“][^"”]*["”]'
TEST = (r"(?:[\w.-]+/)*[\w.-]+\.(?:spec|test)\.[jt]sx?:\d+|(?:[\w.-]+/)*[\w.-]+\.test\.[jt]sx?"
        r"|(?:[\w.-]+/)*test_[\w.-]+\.py::[^`\s]+")  # a red test: a line of a spec, a unit test file, a named test
REF = re.compile(r'`(docs/[\w./-]+?\.md(?:#\d+)?)`|`([A-Za-z0-9][A-Za-z0-9-]*)`|`(' + TEST + ')`|(' + WORD + ')')
FROM_LINE = re.compile(r"^\s*(?:- )?(?:\*\*)?From:(?:\*\*)?\s*(.+)$", re.M)
# A report's `From:` line that names a cause.
HAS_CAUSE = re.compile(r'^\s*(- )?(\*\*)?From:(\*\*)?.*(`[^`]+`|[A-Z][\w-]*,? \d{4}-\d\d-\d\d[ :\d]*: ["“])', re.M)
ROW_NONE = re.compile(r"\bRow:(?:\*\*)?\s*`?none\b", re.I)


def refs_of(text: str) -> list[str]:
    """The refs in `text`, in order, each once: as written (backticks and quotes kept)."""
    out = []
    for m in REF.finditer(text or ""):
        got = m.group(1) or m.group(2) or m.group(3)
        ref = f"`{got}`" if got else m.group(4)
        if ref not in out:
            out.append(ref)
    return out


def default_cause(batch: str, exists, report: str) -> list[str]:
    """The spec (`exists(rel)` says if the tree has it), then the report's `From:` line's refs, each once."""
    spec = next((f"`{rel}`" for rel in (f"docs/specs/done/{batch}.md", f"docs/specs/{batch}.md") if exists(rel)), None)
    line = FROM_LINE.search(report or "")
    refs = ([spec] if spec else []) + (refs_of(line.group(1)) if line else [])
    return list(dict.fromkeys(refs))


def spec_at(batch: str, rev: str, git) -> bool:
    """`docs/specs/[done/]<batch>.md` is in `rev`'s tree (`git(*args, check=False)`): the batch's own cause."""
    return any(git("cat-file", "-e", f"{rev}:docs/specs/{d}{batch}.md", check=False).returncode == 0
               for d in ("done/", ""))


def ids_of(batch: str) -> list[str]:
    return [b for b in re.split(r"[,\s]+", batch) if b and b != "and"]


def read(p: Path) -> str:
    return p.read_bytes().decode("utf-8", "replace").replace("\r\n", "\n")


def reports(batch: str, main: Path) -> list[Path]:
    """`<main>/.work/<batch>/report.md` and `report-N.md`, the last written first, the higher N on a tie: a rescued
    batch's newest report is its report, the older ones hold what it lacks. By time, not N: a whole `report.md` can
    come after a partial `report-2.md`."""
    d = Path(main) / ".work" / batch
    found = [(p.stat().st_mtime, int(m.group(1) or 0), p) for p in (d.glob("report*.md") if d.is_dir() else [])
             if (m := re.fullmatch(r"report(?:-(\d+))?\.md", p.name))]
    return [p for *_, p in sorted(found, key=lambda f: f[:2], reverse=True)]


def known(ref: str, batch: str, main: Path) -> bool:
    """A ref a report's `From:` line may give: any but a bare backticked word, which must be this batch or one with a
    `.work/<id>/` or a spec in `main` (a line once gave `` `endpoint` ``, a word of its text, as its cause)."""
    word = re.fullmatch(r"`([A-Za-z0-9][A-Za-z0-9-]*)`", ref)
    return not word or word[1] == batch or any((Path(main) / rel).exists() for rel in (
        f".work/{word[1]}", f"docs/specs/{word[1]}.md", f"docs/specs/done/{word[1]}.md"))


def report_cause(batch: str, main: Path) -> list[str]:
    """The refs (`known`) of the newest report's `From:` line that has any, else of the brief's (`.work/<batch>/
    brief.md`), else `` `<batch>` (brief .work/<batch>/brief.md) `` when the brief exists (a coordinator batch), else
    `` `<batch>` (From: <its line>) `` when a line named stray words only; [] when none."""
    brief, loose = Path(main) / ".work" / batch / "brief.md", ""
    for text in [read(p) for p in reports(batch, main)] + ([read(brief)] if brief.is_file() else []):
        if (line := FROM_LINE.search(text)) and (got := refs_of(line.group(1))):
            if refs := [r for r in got if known(r, batch, main)]:
                return refs
            loose = loose or line.group(1).strip()
    if brief.is_file():
        return [f"`{batch}` (brief .work/{batch}/brief.md)"]
    return [f"`{batch}` (From: {loose[:160]})"] if loose else []


def row_none(batch: str, main: Path) -> bool:
    """The newest report's or the brief's first 5 lines say `Row: none`: a batch with no HANDOVER row (`--no-row`)."""
    files = reports(batch, main)[:1] + [Path(main) / ".work" / batch / "brief.md"]
    return any(ROW_NONE.search("\n".join(read(p).splitlines()[:5])) for p in files if p.is_file())


def handover_rows(rep: str, i: str) -> tuple[list[str], list[str]]:
    """The report's HANDOVER rows of `i` and the lines that hold them. A bare id is taken too; a fenced line is no
    row. The row may follow `HANDOVER row:` or `HANDOVER line:`, never other prose; one pair of backticks around it is
    dropped. Under a `## HANDOVER row` heading, its first line naming `i` may be plain, `38 <i> merged: what.` (the
    id in backticks or not): it becomes the row `what`."""
    rows, lines, fenced, under = [], [], False, False
    for l in rep.split("\n"):
        fenced ^= l.lstrip().startswith("```")
        m = None if fenced else re.match(r"^(?:\s*(?:- )?(?:\*\*)?HANDOVER (?:row|line):(?:\*\*)? +)?(`?)(\| (`?)"
                                         + re.escape(i) + r"\3 \|.*)\1\s*$", l)
        if m:
            rows.append(m.group(2)); lines.append(l)
        elif under and (p := re.match(r"^(?:\d+\.? +)?(`?)" + re.escape(i) + r"\1(?![\w-])(?: merged)?[:\s—–-]+(.+?)\.?\s*$", l)):
            rows.append(f"| `{i}` | {p.group(2)} |"); lines.append(l)
        under = not fenced and bool(re.match(r"#{1,6} HANDOVER (?:row|line)\s*$", l)) or under and not l.strip()
    return rows, lines


def row_cause(batch: str, text_of) -> list[str]:
    """`` `<batch>` (its BACKLOG row) `` or `` (its HANDOVER row) `` when `text_of(rel)` holds a row of `batch`: a row
    with no spec is its own cause (a merge drops the BACKLOG row and writes the HANDOVER one); [] when neither."""
    row = re.compile(r"(?m)^\| (?:\d+ \| )?`" + re.escape(batch) + "` \\|")
    return next(([f"`{batch}` (its {rel[5:-3]} row)"] for rel in ("docs/BACKLOG.md", "docs/HANDOVER.md")
                 if row.search(text_of(rel))), [])


def cause_in(batch: str, tree: Path, main: Path) -> str:
    """The default `--from` text of `batch` (one id, or ids apart by commas): its spec in `tree`, then `report_cause`,
    then its row in `tree` (`row_cause`); "" when there is none."""
    refs = []
    for i in ids_of(batch):
        own = default_cause(i, lambda rel: (Path(tree) / rel).is_file(), "") + report_cause(i, main)
        refs += own or row_cause(i, lambda rel: read(Path(tree) / rel) if (Path(tree) / rel).is_file() else "")
    return "; ".join(dict.fromkeys(refs))


# A report's Try (docs/HANDOVER.md "Try it"): `**Try it**`, `## Try on the board`, `- **Try:** ..`, and a plain
# `Try: ..` line with its colon.
TRY_HEAD = re.compile(r"^\s*(?:- )?(?:(?:#{1,4}\s+|\*\*)Try(?: it| on the board)?(?::\*\*|\*\*:?|:)?"
                      r"|Try(?: it| on the board)?:)(?:\s+(.*))?$", re.I)
TRY_LABEL = re.compile(r"^Try(?: it| on the board)?:\s*", re.I)  # its own label again (`### Try` over `Try: ..`)
ITEM = re.compile(r"^(?:\d+[.)]|[-*]) +\S")  # a numbered or bulleted list's item


def report_try(report: str) -> str:
    """The Try under the report's Try heading: the rest of its line, else the first line below it (a fenced one in
    backticks); a list there whole, numbered items as written, bullets without their dash and apart by `; ` (a
    merge log once held a Try's item 1 alone); "" when there is none."""
    lines = (report or "").splitlines()
    for i, line in enumerate(lines):
        head = TRY_HEAD.match(line)
        if not head:
            continue
        if (head.group(1) or "").strip():
            return TRY_LABEL.sub("", head.group(1).strip())
        fenced = False
        for k, below in enumerate(lines[i + 1:], i + 1):
            text = below.strip()
            if text.startswith("```"):
                fenced = True
            elif text and not fenced and ITEM.match(text):
                return list_of(lines[k:])
            elif text:
                text = TRY_LABEL.sub("", text)
                return f"`{text}`" if fenced else text
        return ""
    return ""


def list_of(lines: list[str]) -> str:
    """The list on top of `lines` as one line: blank lines between its items kept out, an indented line joined to its
    item."""
    items = []
    for line in lines:
        if ITEM.match(text := line.strip()):
            items.append(text)
        elif text and line[:1].isspace():
            items[-1] += " " + text
        elif text:
            break
    if items[0][0] in "-*":
        return "; ".join(TRY_LABEL.sub("", t[1:].strip()) for t in items)
    return " ".join(items)


def spec_reader():
    """`vault_parse.spec_try`, imported on first use; None when the project has no `tools/vault/vault_parse.py`
    (one stderr line names the fix; the callers fall back to the report's Try)."""
    if not _spec_try:
        if str(VAULT) not in sys.path:
            sys.path.insert(0, str(VAULT))                  # `python3 -I` leaves it off
        try:
            from vault_parse import spec_try
        except ImportError:
            spec_try = None
            print("cause: no tools/vault/vault_parse.py, so the spec's Try is not read (the report's is); fix: run "
                  "the kit's deploy.py on this project again, it adds the missing files and overwrites none",
                  file=sys.stderr)
        _spec_try.append(spec_try)
    return _spec_try[0]


def spec_try_in(batch: str, tree: Path) -> str:
    """The one-line `**Try:** ..` of the batch's spec in `tree`, open (`docs/specs/<id>.md`) or built (`done/`); ""
    when it has none or the project has no spec reader."""
    for p in (Path(tree) / "docs" / "specs" / f"{batch}.md", Path(tree) / "docs" / "specs" / "done" / f"{batch}.md"):
        if p.is_file():
            reader = spec_reader()
            return reader(read(p)) if reader else ""
    return ""


def try_in(batch: str, tree: Path, main: Path) -> str:
    """The ship's and merge-log.py's default Try, the one reader of both: per id in order, its spec's Try in `tree`,
    else its newest report's in `main`'s `.work/<id>/` that has one; "" when no id has one."""
    return next((got for i in ids_of(batch) if (got := spec_try_in(i, tree) or next(
        (t for p in reports(i, main) if (t := report_try(read(p)))), ""))), "")


# A Try command with a relative path runs from wherever the owner's terminal is (their home folder once): the Try
# names the absolute folder to run it from, before the command or in its sentence.
CMD = re.compile(r"`((?:python3?|py|node|npx|npm|bash|sh|docker)\s[^`]*)`")  # a command span of the Try
REL = re.compile(r"(?:^|\s)(?![-\"'])(?![A-Za-z]:[\\/])(?![\\/~$%])(?![\w+.-]*://)[\w.-]+[\\/]\S*")
ABS_DIR = re.compile(r"(?:\bfrom|\bin|\bcd)\s+`?(?:[A-Za-z]:[\\/]|~[\\/]|/(?:Users|home)/)", re.I)  # where to run it
SENTENCE = re.compile(r"\.\s|\n")  # a Try's sentence ends here: its folder comes before the command or in its sentence


def try_refusal(report: str) -> str:
    """Why integrate.py refuses a report's Try, or "": a Try command with a relative path and no absolute folder to
    run it from (`python3 tools/x.py` run from the owner's home folder)."""
    try_ = report_try(report)
    for m in CMD.finditer(try_):
        if REL.search(m.group(1).split(None, 1)[1]) and not ABS_DIR.search(upto(try_, m.end())):
            return (f"RELATIVE TRY: `{m.group(1)}` names a relative path and the Try names no absolute folder to run it "
                    f"from (`from <absolute folder>`, `cd <absolute folder>`)")
    return ""


def upto(text: str, end: int) -> str:
    """`text` up to the end of the sentence holding a command span ending at `end`: a folder named before the command
    (`cd <folder>`; a step or bullet before it) or in its sentence counts, one in a later sentence never does."""
    after = SENTENCE.search(text, end)
    return text[:after.start() if after else len(text)]


# A builder told to "extend a table" folded a project's own tests into one renamed table test (trial runs, 2 of 2):
# each test name a branch's test files lose is named in its report's `## Removed tests`, with why, or never merges.
# A case dropped from a table counts too (kit trial 2026-12-17: a dropped `subTest` row passed): the rows of each
# `parametrize` list, list a `subTest` loop walks (inline or a NAME the file assigns) and `it.each` list or template,
# summed over the changed test files, so a row moved to another file is no loss and an edited row stays one row.
# Not read: a file named otherwise (`helpers_spec.py`), a table built by code: those removals are the report's to name.
TEST_FILE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$|\.(test|spec)\.[cm]?[jt]sx?$"
                       r"|(^|/)__tests__/[^/]+\.[cm]?[jt]sx?$")
TEST_NAME = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)\s*\(|(?<![.\w])(?:test|it)\s*\(\s*([\"'`])(.+?)\2"
                       r"|(?<![.\w])(?:test|it)\.each\b[\s\S]*?[)`]\s*\(\s*([\"'`])(.+?)\4", re.M)
REMOVED = re.compile(r"^#{2,4}\s+Removed tests\s*$(.*?)(?=^#{1,4}\s|\Z)", re.M | re.S)


def test_names(text: str) -> Counter:
    """Each test a file defines, by name: a Python `def test_*`, a JS `test("...")`, `it("...")` or
    `it.each(..)("...")`."""
    return Counter(m.group(1) or m.group(3) or m.group(5) for m in TEST_NAME.finditer(text))


TABLE = re.compile(r"\bparametrize\s*\(|^[ \t]*(?:async\s+)?for\b[^\n]*?\bin\s+"
                   r"(?=[\[(]|(?:self\.|cls\.)?[A-Za-z_]\w*\s*:)"
                   r"|(?<![.\w])(?:test|it|describe)\.each\s*(?=[\[(`])", re.M)
OPEN, CLOSE = "([{", ")]}"


def _skip(text: str, i: int, py: bool) -> int:
    """The index after a string or comment starting at `i`, or `i` when none starts there."""
    if text.startswith(("'''", '"""'), i) and py:
        end = text.find(text[i:i + 3], i + 3)
        return len(text) if end < 0 else end + 3
    if text[i] in "'\"`":
        j = i + 1
        while j < len(text) and text[j] != text[i] and (text[i] == "`" or text[j] != "\n"):
            j += 2 if text[j] == "\\" else 1
        return j + 1
    if text.startswith("#" if py else "//", i):
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    return i


def _group(text: str, i: int, py: bool) -> tuple[int, list[str]]:
    """(the index after the bracket group opening at `i`, the texts of its top-level items)."""
    depth, j, items, start = 0, i, [], i + 1
    while j < len(text):
        if (k := _skip(text, j, py)) != j:
            j = k
            continue
        c = text[j]
        if c in OPEN:
            depth += 1
        elif c in CLOSE:
            depth -= 1
            if depth == 0:
                return j + 1, [s for s in items + [text[start:j]] if s.strip()]
        elif c == "," and depth == 1:
            items.append(text[start:j])
            start = j + 1
        j += 1
    return j, []


def _named(text: str, name: str, py: bool) -> list[str]:
    decl = r"^[ \t]*(?:(?:export\s+)?(?:const|let|var)\s+)?"  # a JS table; indented: a class attribute (`self.CASES`)
    m = re.search(rf"{decl}{re.escape(name)}\s*(?::[^=\n]*)?=\s*(?=[\[(])", text, re.M)
    return _group(text, m.end(), py)[1] if m else []


def table_rows(text: str, py: bool) -> int:
    """The cases of the tables a test file reads (`TABLE`)."""
    n = 0
    for m in TABLE.finditer(text):
        at, word = m.end(), m.group(0)
        if word.startswith("parametrize"):
            end, args = _group(text, at - 1, py)
            values = args[1].strip() if len(args) > 1 else ""
            n += len(_group(values, 0, py)[1]) if values[:1] in OPEN else len(_named(text, values, py))
        elif word.lstrip().startswith(("for", "async")):
            if name := re.match(r"(?:self\.|cls\.)?([A-Za-z_]\w*)", text[at:]):
                end, rows = at + len(name.group(0)), _named(text, name.group(1), py)
            else:
                end, rows = _group(text, at, py)
            n += len(rows) if "subTest(" in text[end:end + 300] else 0
        else:  # `it.each([..])`, `it.each(NAME)` or `` it.each`..` ``
            at = re.compile(r"\(?\s*").match(text, at).end() if text[at] == "(" else at
            if text[at:at + 1] == "`":
                end = text.find("`", at + 1)
                n += max(sum(1 for line in text[at + 1:end].splitlines() if line.strip()) - 1, 0)
            elif name := re.match(r"[A-Za-z_]\w*", text[at:]):
                n += len(_named(text, name.group(0), py))
            elif text[at:at + 1] in OPEN:
                n += len(_group(text, at, py)[1])
    return n


def tests_gone(before: dict[str, str], after: dict[str, str], report: str) -> str:
    """integrate.py's TEST GONE, or "": `before`/`after` are the test files a branch changes ({path: text} on its merge
    base, on its head; a file gone is ""). A name `before` holds more often than `after` is gone, unless a
    `## Removed tests` part of `report` names it. A file that gains a test is a changed one, so a move is no loss.
    Table cases count the same way, summed: fewer on the head is a loss unless the part names each file that lost
    some."""
    lost = sum((test_names(t) for t in before.values()), Counter()) - sum((test_names(t) for t in after.values()),
                                                                          Counter())
    said = "".join(REMOVED.findall(report))
    rows = {p: table_rows(t, p.endswith(".py")) - table_rows(after.get(p, ""), p.endswith(".py"))
            for p, t in before.items()}
    fewer = sum(rows.values()) - sum(table_rows(t, p.endswith(".py")) for p, t in after.items() if p not in before)
    if fewer > 0:
        lost.update({f"{rows[p]} table case(s) of {p}": 1 for p in rows if rows[p] > 0 and not re.search(
            rf"(?<![\w.-]){re.escape(p.rsplit('/', 1)[-1])}(?![\w.-])", said)})  # the name, not `test_s.py.bak`
    if gone := sorted(n for n in lost if not re.search(rf"(?<!\w){re.escape(n)}(?!\w)", said)):
        return (f"TEST GONE: {', '.join(gone[:5])}{' ...' if len(gone) > 5 else ''} (on the merge base, not on the "
                'branch): a test the project had keeps its name and asserts; a real removal names it under '
                '"## Removed tests" in the report, with why')
    return ""


# Test-first had only words: two trial builders changed the code with no test and lost a hidden test-first check
# (split-1-c, split-2-c). A branch that changes code and no test never merges, unless its report says why.
CODE = re.compile(r"\.(py|[cm]?[jt]sx?|go|rs|java|kt|cs|rb|php|swift|c|cc|cpp|h|vue|svelte)$")
TESTISH = re.compile(r"(^|/)(tests?|__tests__|e2e|spec)/")  # a helper or fixture beside the tests is a test change
KIT = re.compile(r"^(tools|\.vibecode|\.opencode|\.githooks)/")  # the kit's own tooling, tested in the kit
NO_TEST = re.compile(r"^#{2,4}\s+No test\s*$\s*[^\s#]", re.M)  # a reason line, not the next heading


def untested(files: list[str], report: str) -> str:
    """integrate.py's NO TEST, or "": `files` are the paths a branch changes; a code file changed with no test file
    changed, and no `## No test` part with a line in `report`."""
    code = [f for f in files if CODE.search(f) and not (TEST_FILE.search(f) or TESTISH.search(f) or KIT.match(f))]
    if code and not any(TEST_FILE.search(f) or TESTISH.search(f) for f in files) and not NO_TEST.search(report):
        return (f"NO TEST: {', '.join(code[:3])}{' ...' if len(code) > 3 else ''} changed and no test did: logic gets a "
                "test seen red first; a change no test can see (a rename, a constant) says why under \"## No test\" "
                "in the report")
    return ""


# an unfinished report (`placeholder`): a lane writes `SUITES_PENDING` or `GATE_LINE_PLACEHOLDER` while its runs go on
PLACEHOLDER_TOKEN = re.compile(r"\b(?:[A-Z][A-Z0-9_]*_PENDING|(?:[A-Z][A-Z0-9_]*_)?PLACEHOLDER)\b")
SUITES_HEAD = re.compile(r"^##\s+Suites\b[^\n]*$", re.M | re.I)
NEXT_SECTION = re.compile(r"^(?:#{1,2}\s|[\s>*`_-]*READY FOR REVIEW\b)", re.M)
RULE_LINE = re.compile(r"^\s*(?:-{3,}|\*{3,}|_{3,})\s*$")
GATE_LINE = re.compile(r"^[\s>*_-]*Gate(?![a-z])[^\n]*$", re.M | re.I)  # GATE_LINE_PLACEHOLDER too


def placeholder(report: str) -> str:
    """Why `report` still holds an unfinished placeholder, or "" (`ready_check.py`'s `placeholder`, `ready.lines`): a
    `## Suites` body with `*_PENDING`, `PLACEHOLDER` or no digit (empty, `TBD`), or a `Gate` line holding `*_PENDING`
    or `PLACEHOLDER`. A comment (`<!-- -->`) is no body; the word in prose is no token."""
    text = re.sub(r"<!--.*?-->", "", report or "", flags=re.S)
    for m in SUITES_HEAD.finditer(text):
        rest = text[m.end():]
        end = NEXT_SECTION.search(rest)
        body = rest[:end.start()] if end else rest
        if tok := PLACEHOLDER_TOKEN.search(body):
            return tok[0]
        if not any(line.strip() and not RULE_LINE.match(line) for line in body.splitlines()):
            return "empty ## Suites"
        if not re.search(r"\d", body):
            return "no test count in ## Suites"
    for m in GATE_LINE.finditer(text):
        if tok := PLACEHOLDER_TOKEN.search(m[0]):
            return tok[0]
    return ""


if __name__ == "__main__":  # self-check: python3 -I tools/work/cause.py
    assert refs_of('`docs/specs/x.md` and `x-1`, Owner 2026-11-24: "do it"') == [
        "`docs/specs/x.md`", "`x-1`", 'Owner 2026-11-24: "do it"']
    assert refs_of("no ref here") == []
    assert HAS_CAUSE.search("- **From:** `parent-batch`") and not HAS_CAUSE.search("From: nothing")
    assert HAS_CAUSE.search('From: Owner 2026-11-24: "yes"')
    print("cause.py ok")
