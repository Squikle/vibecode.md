"""Tables in a doc that people write by hand. A read loses nothing: `text()` of what was not changed is the file, byte for
byte, also with mixed line ends or none at the end. A change writes one cell or one line, and no other."""
import re

import common

PIPE = re.compile(r"(?<!\\)\|")
RULE = re.compile(r"\s*\|?(\s*:?-+:?\s*\|)*\s*:?-+:?\s*\|?\s*")
TICK = re.compile(r"`([^`\n]+)`")
EMPTY = re.compile(r"(?:nothing|none|no)?[-–—\s.]*", re.I)  # a cell that says nothing
LINE = re.compile(r"[^\n]*\n|[^\n]+")  # not `splitlines`: that one also cuts at signs which are part of a text


def spans(line):
    """(begin, end) of each cell of a table's line, else none. What stands behind the last pipe is a cell only with a word in it."""
    body = line.rstrip("\r\n")
    if not body.lstrip().startswith("|"):
        return []
    pipes = [m.start() for m in PIPE.finditer(body)]
    ends = [*pipes[1:], len(body)] if body[pipes[-1] + 1:].strip() else pipes[1:]
    return [(a + 1, b) for a, b in zip(pipes, ends)]


def cells(line):
    return [line[a:b].strip() for a, b in spans(line)]


def plain(text):
    """Free text as one cell: no line break and no pipe of its own."""
    return PIPE.sub(r"\\|", " ".join(str(text).split()))


class Row:
    def __init__(self, n, line, col):
        self.n, self.line, self.col, self._cells = n, line, col, cells(line)

    def get(self, *names):
        """The cell under the first of these headings that the table has; "" when it is not there or empty."""
        at = next((self.col[x] for x in names if x in self.col), None)
        return self._cells[at] if at is not None and at < len(self._cells) else ""

    def put(self, name, text):
        """This line with another text in one cell; the blanks around it stay."""
        found = spans(self.line)
        if self.col[name] >= len(found):
            common.refuse(f"line {self.n + 1} has no cell under {name!r}: {self.line.strip()[:80]}", "give that row all its cells")
        a, b = found[self.col[name]]
        old = self.line[a:b]
        left = old[:len(old) - len(old.lstrip())] if old.strip() else " "
        return f"{self.line[:a]}{left}{plain(text)}{old[len(old.rstrip()):] if old.strip() else ' '}{self.line[b:]}"

    def fit(self, line, col, alike):
        """This row's `line`, with its cells under the headings `col` of another table. `alike`: headings that mean the same."""
        if col == self.col:
            return line
        have, new = cells(line), ["-"] * (max(col.values()) + 1)
        name = {at: x for x, at in self.col.items()}
        for at, text in enumerate(have):
            goal = next((x for x in (name.get(at), *(alike if name.get(at) in alike else ())) if x in col), None)
            free = goal and EMPTY.fullmatch(new[col[goal]])  # two headings of one meaning have one place there
            if free and text:
                new[col[goal]] = text
            elif not free and not EMPTY.fullmatch(text):
                common.refuse(f"line {self.n + 1} has {text[:60]!r} under {name.get(at, 'no heading')!r}, and the table it goes to has no " + ("free place for it" if goal else "such column"),
                              "put that text into another cell of the row by hand, or give that table the column")
        return f"| {' | '.join(new)} |{line[len(line.rstrip(chr(13) + chr(10))):]}"


class Tables:
    """Every table of a text whose header has all of `need` (small letters), one after the other. `heads`: [(line of its first
    row, line behind its last one, {heading: place}, the `#` heading above it)]. `stray`: lines that look like a row and
    stand in no table, as below a blank line."""

    def __init__(self, text, *need):
        self.lines, self.heads, self.rows, self.stray = LINE.findall(text), [], [], []
        fence, title, i, other = False, "", 0, False  # `other`: inside a table of another kind
        while i < len(self.lines):
            line = self.lines[i]
            fence ^= line.lstrip().startswith("```")
            if not fence and re.match(r"#+ ", line):
                title = line.strip("# \r\n")
            col = {} if fence else {name.lower(): k for k, name in reversed(list(enumerate(cells(line))))}
            i += 1
            begins = bool(col) and i < len(self.lines) and "-" in self.lines[i] and bool(RULE.fullmatch(self.lines[i].rstrip("\r\n")))
            other = bool(col) and (other or begins)
            if col and not other:
                self.stray.append(i)
            if begins and set(need) <= set(col):
                other = False
                i = first = i + 1
                while i < len(self.lines) and spans(self.lines[i]):
                    self.rows.append(Row(i, self.lines[i], col))
                    i += 1
                self.heads.append((first, i, col, title))
        self.end = "\r\n" if self.lines and self.lines[0].endswith("\r\n") else "\n"

    def text(self):
        return "".join(self.lines)

    def move(self, gone, at, new):
        """The text without the rows of `gone`, and with the lines of `new` before line `at`."""
        out, gone = [], {row.n for row in gone}
        for i in range(len(self.lines) + 1):
            out += [x if x.endswith("\n") else x + self.end for x in new] if i == at else []
            if i < len(self.lines) and i not in gone:
                out.append(self.lines[i])
        if self.lines and not self.lines[-1].endswith("\n"):  # the text ended without a line end, and still does
            out = [x if x.endswith("\n") else x + self.end for x in out[:-1]] + [x.rstrip("\r\n") for x in out[-1:]]
        return "".join(out)
