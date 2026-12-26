"""Where to read in a file: its functions, classes and methods with their first and last lines, by how far each line stands in,
and those that fit the topic first. `kit map` shows a whole file; this picks three lines of it for an answer."""
import re

import common
from relate.graph import TICK

SHOWN, WHOLE = 3, 60  # names of one file; a file of 60 lines or fewer is read whole
DECL = re.compile(r"^(?:(?:export|default|declare|abstract|async)\s+)*"
                  r"(def|function\*?|const|let|var|class|interface|type|enum)\s+([A-Za-z_$][\w$]*)")
MEMBER = re.compile(r"^\s+(?:(?:public|private|protected|static|readonly|async|override|abstract|get|set|def)\s+)*"
                    r"(#?[A-Za-z_$][\w$]*)\s*(?:<[^>(]*>)?\s*\(")
NOT_MEMBER = {"if", "for", "while", "switch", "return", "catch", "function", "with", "else", "do", "typeof", "new",
              "await", "super", "this", "constructor"}
GOES_ON = (")", "]", "}", ".", "|", "&", "?", ":", "`")  # a line that starts so belongs to the one above
STOP = set("""the and for with from its into that this when what each after before only spec web src api tools test tests docs one two
not but are has all any new out off own per via fix more less then them they than""".split())
CODE_EXT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py")


def symbols(path, text):
    """[(name, first, last)] (1-based). One goes on until a line that stands no deeper and is not its own closing bracket; a
    comment or a decorator right above belongs to it."""
    rows, out, owner, step = text.split("\n") if path.endswith(CODE_EXT) else [], [], None, 0

    def deep(row):
        return len(row) - len(row.lstrip())

    def add(name, k, at):
        first, last = k, k + 1
        while last < len(rows) and (not rows[last].strip() or deep(rows[last]) > at or
                                    deep(rows[last]) == at and rows[last].lstrip().startswith(GOES_ON)):
            last += 1
        while not rows[last - 1].strip():
            last -= 1
        up = k - 1
        while up >= 0 and (deep(rows[up]) > at or rows[up].lstrip().startswith((*GOES_ON, "/**", "//", "@"))):
            first = up if rows[up].lstrip().startswith(("/**", "//", "@")) and deep(rows[up]) == at else first
            up -= 1
        out.append((name, first + 1, last))

    for k, row in enumerate(rows):
        if m := DECL.match(row):
            owner, step = m[2] if m[1] == "class" else None, 0
            add(m[2], k, 0)
        elif owner and row.strip():
            step = step or deep(row)
            if deep(row) == step and (m := MEMBER.match(row)) and m[1] not in NOT_MEMBER:
                add(f"{owner}.{m[1]}", k, step)
    return out


def at(root, path):
    """Where a path of the map stands: `.work/` is that of the main checkout, for every lane, and so is the hidden folder."""
    return (common.home() if path.startswith(".work/") else common.place() if path.startswith(f"{common.HIDDEN}/") else root) / path


def read(root, path):
    """A file's text, "" when there is none. One that is there and cannot be read is a refusal: it is not empty."""
    try:
        return at(root, path).read_text(encoding="utf-8-sig", errors="replace") if path else ""
    except (FileNotFoundError, NotADirectoryError):
        return ""
    except OSError as e:
        common.refuse(f"{path} cannot be read: {e.strerror}", "ask again in a moment", 3)


def sections(text):
    """(title, first line, last line) of each heading but the first, outside of code."""
    out, code, rows = [], False, text.splitlines()
    for number, line in enumerate(rows, 1):
        code ^= line.startswith("```")
        if not code and (m := re.match(r"(#{2,6})\s+(.+?)\s*$", line)):
            for one in out:  # those that this one ends
                if one[2] == len(rows) and one[3] >= len(m[1]):
                    one[2] = number - 1
            out.append([m[2], number, len(rows), len(m[1])])
    return [tuple(one[:3]) for one in out]


def parts(text):
    """`shiftLevel` -> shift, level"""
    return [w.lower() for w in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+", text or "")]


def words(g, seed, root):
    """(names, words) a topic is about: what its spec has in backticks; the parts of its id, its line and its modules."""
    n = g.nodes[seed]
    out, names = {*parts(seed.split(":", 1)[-1]), *parts(n["l0"])}, set()
    for mod in (o for o in g.linked(seed, "part-of") if o.startswith("mod:")):
        out |= {*parts(mod[4:]), *(w for s in g.nodes[mod].get("seeds", ()) for w in parts(s.rsplit("/", 1)[-1].split(".")[0]))}
    for p in filter(None, [n["path"] if n["kind"] == "spec" else None, *n.get("reads", ())]):
        for t in TICK.findall(read(root, p)):
            if "/" not in t and not re.search(r"\.(md|tsx?|jsx?|py|css|json)\b", t):
                names |= {x for x in re.findall(r"[A-Za-z_$][\w$]{2,}", t) if x.lower() not in STOP}
    return names, {w for w in out if len(w) >= 3 and w not in STOP}


def score(name, names, words):
    fits = sum(len(p) >= 3 and any(p == w or min(len(p), len(w)) >= 4 and (p.startswith(w) or w.startswith(p)) for w in words) for p in parts(name))
    return fits + 3 * (name in names or name.rsplit(".", 1)[-1] in names)


def ranges(text, path, about):
    """`:12-40 shiftLevel, 52-60 zoomTo`, ` (800 lines)` when nothing in it fits the topic, or "" for a short file."""
    count = text.count("\n") + 1
    if count <= WHOLE:
        return ""
    hits = sorted(((-score(name, *about), a, b, name) for name, a, b in symbols(path, text)), key=lambda h: h[:2])[:SHOWN]
    best = ", ".join(f"{a}-{b} {name}" for s, a, b, name in sorted(hits, key=lambda h: h[1]) if s < 0)
    return f":{best}" if best else f" ({count} lines)"
