"""One Markdown text as its readers see it: headings, links and tables, and what is no text at all (code, comments)."""
import re
import unicodedata
from collections import Counter, namedtuple

Fault = namedtuple("Fault", "line key why n", defaults=[1])  # `key`: what stays the same when only the line moves; `n`: how much of it
QUOTE = re.compile(r"^(\s{0,3}>\s?)+")
FENCE = re.compile(r"\s*(?:(?:[-*+]|\d+[.)])\s+)*(`{3,}(?=[^`]*$)|~{3,})")
ITEM = re.compile(r"\s*(?:[-*+]|\d+[.)])\s")
CODE = re.compile(r"(?<![`\\])(`+)(?!`)(.*?[^`])\1(?!`)")
HEAD = re.compile(r"\s{0,3}#{1,6}\s+(.*?)(?:\s+#+)?\s*$")
ANCHOR = re.compile(r"<[a-z][^>]*?\s(?:id|name)=[\"']([^\"']+)", re.I)
LINKS = (re.compile(r"(?<!\\)\]\(\s*(<[^<>]*>|(?:[^\s()<>]|\([^\s()]*\))*)(?:\s+(?:\"[^\"]*\"|'[^']*'|\([^()]*\)))?\s*\)"),
         re.compile(r"^\s{0,3}\[(?!\^)[^\]]+\]:\s+(<[^>]*>|\S+)"), re.compile(r"<(?:a|img)\b[^>]*?\s(?:href|src)=[\"']([^\"']*)", re.I))
BLANK = re.compile(r"(?<!\\)\]\(([^()<>\"']*[^\s()<>\"']\s[^()<>\"']*\.\w{1,5}(?:#[^()]*)?)\)")
RULER = re.compile(r"\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*")
ENDS = re.compile(r"\s*(?:$|#{1,6}\s|[-*+]\s|\d+[.)]\s|<)")  # a table ends before one of these
PATH = re.compile(r"[\w.-]*(?:/[\w.-]+)+\.\w{1,5}(?:[:#]\S*)?")


def slug(text):
    """The name a link gives a heading, as the big code hosts make it."""
    out = []
    for n, part in enumerate(re.split(r"`+([^`]*)`+", text)):
        if n % 2 == 0:  # no code: its marks go
            part = re.sub(r"<[^>]*>", "", re.sub(r"!?\[([^\]]*)\](?:\([^)]*\)|\[[^\]]*\])", r"\1", part))
            part = re.sub(r"(?<!\w)_+(\S.*?)_+(?!\w)", r"\1", part)
        out.append(part)
    return plain("".join(c for c in "".join(out).strip().lower() if c.isalnum() or c in "-_ " or unicodedata.category(c)[0] == "M")).replace(" ", "-")


def plain(text):
    """One spelling of a letter with a mark; without the sign that only asks for the coloured form of a symbol."""
    return unicodedata.normalize("NFC", text).replace("\ufe0f", "")


def cells(row):
    row = re.sub(r"(?<!\\)\|$", "", row.strip().removeprefix("|"))
    return len(re.findall(r"(?<!\\)\|", row)) + 1


def many(n, word):
    return f"{n:,} {word}{'s' * (n != 1)}"


class Page:
    def __init__(self, text):
        self.heads, self.links, self.faults, self.unseen, self.tables = set(), [], [], Counter(), 0
        names, asked, last, columns, cut = set(), [], "", 0, None
        for line, raw, clean in self._lines(text.split("\n")):
            was, columns = columns, self._row(line, raw, last, columns)
            if was and not raw:
                cut = "empty"  # it ended a table; a row right below it is one no longer, or the head of the next table
            elif cut and raw:
                if cut != "empty" and not RULER.fullmatch(raw):
                    self._cut(*cut)
                cut = (line, raw) if cut == "empty" and raw.startswith("|") else None
            if raw.startswith("<<<<<<< "):
                self.faults.append(Fault(line, f"marks {raw}", "a merge left its marks here: keep what both sides wanted and take the three marks out"))
            if head := HEAD.match(raw):
                self._head(head[1])
            elif last.strip() and re.fullmatch(r"\s{0,3}(=+|-+)\s*", raw):
                self._head(last)
            self.heads |= {plain(x) for x in ANCHOR.findall(clean)}
            self.links += [(line, x) for kind in LINKS for x in kind.findall(clean)]
            self.faults += [Fault(line, f"link {x}", f"`{x}` holds a blank, so this is no link: write `%20` for it") for x in BLANK.findall(clean)]
            names |= {x.lower() for x in re.findall(r"^\s{0,3}\[([^\]]+)\]:", clean)}
            asked += re.findall(r"\]\[([^\]]+)\]", clean)
            self.unseen["[[wiki]] links"] += len(re.findall(r"\[\[[^\]]+\]\]", clean))
            self.unseen["paths in backticks"] += sum(bool(PATH.fullmatch(x)) for _, x in CODE.findall(raw))
            last = raw
        if cut and cut != "empty":
            self._cut(*cut)
        self.unseen["links with no such name below, `[a][b]`"] += sum(x.lower() not in names for x in asked)

    def _lines(self, lines):
        """(number, the line without its quote marks, the same without code and comments) of what is no block of code."""
        head = next((n for n, x in enumerate(lines) if n and x.rstrip() == "---"), 0) if lines[0].rstrip() == "---" else 0
        fence, opened, listed, code, empty = "", 0, False, False, True
        for line, raw in enumerate(lines, 1):
            raw = QUOTE.sub("", raw).rstrip().expandtabs(4)
            if head and line <= head + 1:
                continue
            if fence and fence != "-->":
                end = re.fullmatch(r"\s*(`{3,}|~{3,})", raw)
                fence = "" if end and end[1].startswith(fence) else fence
                continue
            if not fence:
                deep = len(raw) - len(raw.lstrip())
                if raw and deep > 3 and not listed and (empty or code):
                    code, empty = True, False
                    continue
                if raw:
                    listed = bool(ITEM.match(raw)) or listed and not (empty and deep < 2)
                    code = False
                empty = not raw
                if start := FENCE.match(raw):
                    fence, opened = start[1], line
                    continue
            clean = CODE.sub("`", raw)
            if fence:
                if "-->" not in clean:
                    continue
                clean, fence = clean.split("-->", 1)[1], ""
            clean = re.sub(r"<!--.*?-->", "", clean)
            if "<!--" in clean:
                clean, fence, opened = clean.split("<!--")[0], "-->", line
            yield line, raw, clean
        if fence:
            what = "comment" if fence == "-->" else "block of code"
            self.faults.append(Fault(opened, f"open {what}", f"the {what} that begins here is never closed: nothing below it is text, and nothing was looked at"))

    def _head(self, text):
        name, n = slug(text), 0
        while (one := f"{name}-{n}" if n else name) in self.heads:
            n += 1
        self.heads.add(one)

    def _cut(self, line, raw):
        self.faults.append(Fault(line, f"row {raw[:80]}", "no row any more: the empty line above it ended the table; take that line out"))

    def _row(self, line, raw, last, columns):
        """How many columns the table has that this line stands in; 0: it stands in none."""
        if not columns:
            if "|" not in raw or not last.strip() or not RULER.fullmatch(raw):
                return 0
            self.tables += 1
            if (top := cells(last)) == (columns := cells(raw)):
                return columns
            self.faults.append(Fault(line - 1, f"row {last.strip()[:80]}", f"no table is shown: its header has {many(top, 'cell')}, the line below it {columns}"))
        elif not ENDS.match(raw):
            if (has := cells(raw)) != columns:
                hint = "; a `|` inside backticks or `[[..]]` parts cells too: write `\\|`" if any(
                    re.search(r"(?<!\\)\|", x) for x in [*(x for _, x in CODE.findall(raw)), *re.findall(r"\[\[[^\]]*\]\]", raw)]) else (
                    "; an empty line ends a table" if "|" not in raw else "")
                self.faults.append(Fault(line, f"row {raw.strip()[:80]}", f"this row has {many(has, 'cell')}, its header {columns}{hint}"))
            return columns
        return 0
