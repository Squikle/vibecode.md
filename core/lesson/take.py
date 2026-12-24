"""Reads lessons out of another file, whatever form they were kept in. It writes nothing: `rules.py` does.

The forms: a heading `## 12. <what happened>` with its lines, a line `- **12, 13** <rule> Check: <file>`, a line
`- 12 2026-01-31 <text>` (also one step in, under another), and `12. <text>`. A line that says more of an earlier lesson
(`- 12 addendum`, `- Repeats 12`) goes to that one. In the older kit's lists of known mistakes a line has no number: it gets
the next one. The list's own form, `## L12. [build] <rule>`, is read by `rules.parse`."""
import re

FORMS = ("`## 12. <text>`, `- **12, 13** <text>`, `- 12 2026-01-31 <text>`, `12. <text>`, "
         "or the lines under `## Known mistakes`")
N = r"L?(\d{1,4}[a-z]?)"
MORE = r"(?:addendum|correction|corrected|sibling|measured|repeats?|again)"
BLOCK = re.compile(rf"^#{{2,4}} {N}(?:\.|(?= \())\s*(?:\[([^\]]*)\](?!\())?\s*(.*)$")
BOLD = re.compile(r"^- \*\*(L?\d{1,4}[a-z]?(?:\s*[,/+&]\s*(?:L?\d{1,4}[a-z]?|[a-z]{2,5}))*)\*\*\s*(.*)$")
WORDS = re.compile(rf"^- \*\*{N}(?=[ :(])([^*]*)\*\*\s*(.*)$")  # `**12 (2026-01-31)**`, `**12 addendum 2026-01-31:**`
PLAIN = re.compile(rf"^\s*- {N} (?=\(\d{{4}}-|\d{{4}}-\d\d-|{MORE}\b)(.*)$")
LIST = re.compile(rf"^{N}\. (.*)$")
AGAIN = re.compile(rf"^- (?:\*\*)?(?:Repeats|Repeat of) (?:lesson )?{N}\b(?!-)(.*)$", re.I)
BARE = re.compile(r"^- \*\*\((\d[^)]*)\)\*\*\s*(.*)$")  # a date where the number should be
GONE = re.compile(r"^\|\s*(\d{1,4}[a-z]?(?:\s*[,/]\s*\d{1,4}[a-z]?)*)\s*(?:\([^)|]*\)\s*)?\|\s*(.+?)\s*\|\s*$")
FENCE = re.compile(r"^\s*(?:```|~~~)")
BULLET = re.compile(r"^- (?:\[([^\]]*)\](?!\()\s*)?(.*)$")
LISTS = re.compile(r"^## (?:Known mistakes|Rules)\s*$")
LABEL = re.compile(
    r"(?:^\s*(?:- )?|(?<=[.;:)\]`*'\">] ))(?:\*{1,2})?"
    r"(What happened|What|Mistake|Slip|Found|Pattern|Root cause|Cause|Rules?|[Gg]uard to-?do|Guard owed|Guard|guard(?=: (?:none|nothing|owed|to-?do)\b)|Check owed|Check|Siblings checked|"
    r"Siblings?|Seen|Why the guard missed|Why)\b(?:\*{1,2})?((?: ?\([^()]{0,80}\)| now| still|, built| decided [\d:]+)?):(?:\*{1,2})?\s*")
SEEN = re.compile(r"\b(\d+) times?\b")
DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
OWED = re.compile(r"\b(?:owed|to-?do)\b", re.I)


def _raw(text):
    """[{ids, tag, head, lines, line, more, about}] in the order of the file, and {number: why it is no lesson}. In a lesson a table
    or a block of code is part of it, whatever its lines look like."""
    out, gone, cur, theme, known, code = [], {}, None, "", False, False

    def new(ids, head, line, tag=None, more=False):
        out.append({"ids": ids, "tag": tag, "head": head.strip(), "lines": [], "line": line, "more": more, "about": theme})
        return out[-1]
    for k, row in enumerate(text.splitlines(), 1):
        if code or FENCE.match(row):
            code = code != bool(FENCE.match(row))
            if cur:
                cur["lines"].append(row.rstrip())
        elif m := BLOCK.match(row):
            cur = new([m[1]], m[3], k, m[2])
        elif m := BOLD.match(row):
            cur = new(re.findall(r"\d{1,4}[a-z]?", m[1]), m[2], k)
        elif m := WORDS.match(row):
            cur = new([m[1]], f"{m[2].strip(' :')} {m[3]}", k, more=bool(re.match(rf"\s*{MORE}\b", m[2])))
        elif m := PLAIN.match(row):
            cur = new([m[1]], m[2], k, more=bool(re.match(MORE, m[2])))
        elif m := LIST.match(row):
            cur = new([m[1]], m[2], k)
        elif m := AGAIN.match(row):
            cur = new([m[1]], row[2:], k, more=True)
        elif m := BARE.match(row):
            cur = new([], f"({m[1]}) {m[2]}", k)
        elif not cur and (m := GONE.match(row)):
            for n in re.findall(r"\d{1,4}[a-z]?", m[1]):
                gone.setdefault(n, m[2])
        elif row.startswith("#"):
            cur, theme, known = None, row.lstrip("# ").strip(), bool(LISTS.match(row))
        elif known and (m := BULLET.match(row)) and not (cur and cur["ids"]):
            cur = new([], m[2], k, m[1])
        elif cur and row.strip():
            cur["lines"].append(row.rstrip())
    return out, gone


def wide(text):
    """The first line of a table that has more columns than a number and a reason, or None: that form is not known, and its
    lessons would be lost without a word."""
    cur = False
    for k, row in enumerate(text.splitlines(), 1):
        if re.match(r"^\|\s*\d{1,4}[a-z]?\s*\|", row) and not cur and re.sub(r"`[^`]*`|\\\|", "", row).count("|") > 3:
            return k
        cur = bool(cur and not row.startswith("#") or BLOCK.match(row) or BOLD.match(row) or WORDS.match(row) or LIST.match(row))
    return None


def fields(head, lines):
    """[(label, text)]: the text cut at its own labels (`Rule:`, `Guard:` ...). Nothing is left out: the note of a label, as
    in `Rule (sharper now):`, stands in front of its text."""
    out, code = [["", ""]], False
    for row in (head, *lines):
        at, code = 0, code != bool(FENCE.match(row))
        for m in () if code else LABEL.finditer(row):
            out[-1][1] += " " + row[at:m.start()]
            note = m[2].strip(", ")
            out.append([m[1], note if note[:1] in ("", "(") else f"{note}:"])
            at = m.end()
        out[-1][1] += " " + row[at:] + "\n" * bool(out[-1][0] and lines)
    return [(label, _flat(text)) for label, text in out if _flat(text)]


def _flat(text):
    text = " ".join(re.sub(r"\s*\n\s*- ", " ", text).split())
    text = re.sub(r"^\*\*(?=[^*]*$)|(?<=\S)\*\*$", lambda m: "" if text.count("**") % 2 else m[0], text)
    return text.strip(" *") if text.strip(" *-|") else ""


def _one(raw):
    rule, guard, rest, seen = "", [], [], 0
    parts = fields(raw["head"], raw["lines"])
    said = [text for label, text in parts if label.startswith("Rule")]
    for label, text in parts:
        if label.startswith("Rule"):
            note = re.match(r"(\([^()]*\)) (.+)", text)  # what the rule says comes first: an agent is told its first words
            rule = f"{rule} {f'{note[2]} {note[1]}' if note else text}".strip()
        elif not label and not said and not rule:
            rule = text
        elif label.startswith(("Guard", "guard", "Check")):  # `Guard owed, built:` is one that was built since
            guard.append(f"owed: {text}" if OWED.search(label) and not OWED.search(text[:40]) and not text.startswith("built:") else text)
        elif label == "Seen":
            seen = max(seen, int(m[1]) if (m := SEEN.search(text)) else 0)
            rest.append(("Seen", text))
        else:
            rest.append((label or "What", text))
    first = " ".join((raw["head"], *raw["lines"]))
    date = DATE.search(raw["head"]) or DATE.search(first)
    return {**raw, "rule": rule, "guard": " | ".join(guard), "rest": rest, "seen": seen, "date": date[1] if date else ""}


def read(text):
    """The lessons of a file: ([{ids, tag, rule, guard, rest, seen, date, line, about}], {number: why it is none}).
    A line that says more of an earlier lesson is in that one's `rest`; `Repeats` raises its count."""
    raws, gone = _raw(text)
    out, by = [], {}
    for raw in raws:
        one, had = _one(raw), [by[n] for n in raw["ids"] if n in by]
        if had and raw["more"]:
            old = had[0]
            old["rest"].append(("More", " ".join(t for t in (raw["head"], *(x.strip() for x in raw["lines"])) if t)))
            old["seen"] = max(old["seen"], 1) + 1 if re.match(r"repeat", raw["head"], re.I) else old["seen"]
            continue
        out.append(one)
        for n in raw["ids"]:
            by.setdefault(n, one)
    return out, {n: why for n, why in gone.items() if n not in by}
