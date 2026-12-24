"""Two lists side by side: which lesson of another file is here already, and what its copy there knows that the one here does not.
`left` and `take` both ask this, so what `check` names is what `take` brings. It reads and writes no file.

A lesson of the other file is in the form it would have here (`rules._stored`), with `came`, its own `From` line. What stood here
once is kept as `Guard before` and `Acts before`: by that the older of two is known."""
import re
from collections import Counter

from lesson import fit

TWIN = "Same rule as"  # the label of a lesson whose rule another one has too, with another story
OWN = re.compile(rf"(?:From|Filed|Seen|Guard|Acts) before|Also said|{TWIN}|Missed \d{{4}}-\d\d-\d\d")  # the list's lines, no story


def norm(text):
    return " ".join(re.sub(r"[\W_]+", " ", text.lower()).split())


def flat(text):
    return " ".join(text.split()).lstrip("- ")


def story(lesson):
    return {flat(text) for label, text in lesson["rest"] if not OWN.fullmatch(label)}


class Here:
    """The lessons here, to be asked for each one of `file`, once and in its order. `places`: what a `From` line calls the list here
    and that file, when it is the kit's own list in its other place; only there a number says anything."""

    def __init__(self, lessons, file, places=None):
        self.places, self.rules, self.all, self.known = places, {}, [], set()
        for x in lessons:
            self.add(x)
        self.known = {id(y) for x in file if (y := self._same(x))}

    def add(self, x):
        self.all.append(x)
        self.known.add(id(x))  # what the file has just given: a later one with its number is another lesson
        self.rules.setdefault(flat(x["rule"]), []).append(x)

    def of(self, x):
        """(the lesson here, why). `same`: rule and story, word for word. `number`: see `_moved`. Else (None, `new`), as one filed
        twice is seen and one mixed into another is not."""
        if y := self._same(x):
            return y, "same"
        if y := next((y for y in self.all if self.places and id(y) not in self.known and self._moved(x, y)), None):
            self.known.add(id(y))  # one here answers for one there
            return y, "number"
        return None, "new"

    def _same(self, x):
        """A lesson without a rule is known by its check."""
        got = [y for y in self.rules.get(flat(x["rule"]), ()) if story(y) == story(x)
               and (x["rule"] or _pieces([x["guard"]]) <= _pieces([y["guard"], *_before(y, "Guard")]))]
        return next((y for y in got if y["id"] == x["id"]), got[0] if got else None)

    def _moved(self, x, y):
        """One was made from the other and kept its number, both were filed in the same minute, and a word of the rule is the same.
        The minute: each computer has a `.work/LESSONS.md` of its own, and each begins at L1."""
        made = any(re.fullmatch(re.escape(name) + r", line \d+", origin) for origin, name in zip((x["came"], y["from"]), self.places))
        return made and x["id"] == y["id"] and x["filed"] == y["filed"] != "" and bool(fit.words(x["rule"]) & fit.words(y["rule"]))


def _words(raw):
    return set(re.split(r"[\s,]+", (raw or "").strip())) - {""}


def _before(lesson, label):
    return [text for name, text in lesson["rest"] if name == f"{label} before"]


def _pieces(texts):
    return {norm(piece) for text in texts for piece in text.split(" | ")} - {""}


def _missed(lesson):
    return Counter((label, flat(text)) for label, text in lesson["rest"] if label.startswith("Missed ") and OWN.fullmatch(label))


def lacks(x, here):
    """What `x` knows and the lesson here does not, {} when nothing: `count`, the right one; `check` and `acts`, `newer` or, when
    they were changed on both sides, `both`; `notes`. A check or act that stood here once is nothing new."""
    out, its, mine = {}, _missed(x), _missed(here)
    if (times := max(x["seen"] + sum((mine - its).values()), here["seen"] + sum((its - mine).values()))) > here["seen"]:
        out["count"] = times
    mine, its = _pieces([here["guard"]]), _pieces([x["guard"]])
    if its - mine - _pieces(_before(here, "Guard")):
        out["check"] = "newer" if mine - its <= _pieces(_before(x, "Guard")) else "both"
    mine, its = _words(here["raw"]), _words(x["raw"])
    if its - mine or its and mine in map(_words, _before(x, "Acts")):
        if its != mine and its not in map(_words, _before(here, "Acts")):
            out["acts"] = "newer" if mine - its <= _words(" ".join(_before(x, "Acts"))) else "both"
    return {**out, **({"notes": more} if (more := story(x) - story(here)) else {})}


def past(rows):
    return [f"- Guard before: {row[9:]}" if row.startswith("- Guard: ") else row for row in rows]


def acted(rows, lesson, said):
    """Its lines with other acts; those it had stay readable."""
    old = flat(lesson["raw"] or "")
    head = re.sub(r"^(## \w+\.)[ \t]*(?:\[[^\]]*\](?!\())?[ \t]*", lambda m: f"{m[1]} [{said}] ", rows[0])
    return [head, *rows[1:], *([f"- Acts before: {old}"] if old and _words(old) != _words(said) else [])]


def counted(rows, times, last=""):
    rows = [row for row in rows if not re.match(r"- Seen: \d+ times?(?:, last [\d-]+)?$", row)]
    return [*rows, f"- Seen: {times} times" + (f", last {last}" if last else "")]


def brought(rows, x, here):
    """The lines of the lesson here, with what only `x` knows. Changed on both sides: the check here stays and the other one is
    under `Guard before`, the acts are those of both."""
    new, its = lacks(x, here), flat(x["raw"] or "")
    if how := new.get("check"):
        rows = [*past(rows), f"- Guard: {x['guard']}"] if how == "newer" else [*rows, f"- Guard before: {x['guard']}"]
    if how := new.get("acts"):
        mine = flat(here["raw"] or "")
        rows = acted(rows, here, its if how == "newer" else " ".join([mine, *(w for w in re.split(r"[\s,]+", its) if w not in _words(mine))]))
        rows += [f"- Acts before: {its}"] if how == "both" else []
    known = {flat(text) for text in (here["guard"], x["guard"], here["raw"] or "", its, *_before(here, "Guard"), *_before(here, "Acts"))}
    rows = [*rows, *dict.fromkeys(f"- {label or 'More'}: {text}" for label, text in x["rest"] if (
        flat(text) not in known if label in ("Guard before", "Acts before") else not OWN.fullmatch(label) and flat(text) in new.get("notes", ())))]
    rows += [f"- {label}: {text}" for label, text in (_missed(x) - _missed(here)).elements()]
    return counted(rows, new["count"], max(x["last"], here["last"])) if "count" in new else rows
