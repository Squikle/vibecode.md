"""The design rule sets: the list, or the one a number or word asks for. Imports nothing of the kit: a caller gives
the folder that holds `how.md`, `mistakes.md` and `rules/`."""
import re
from pathlib import Path

PAGES = ("how", "mistakes", "defaults")
ROW = re.compile(r"^\| `((\d\d)-[\w-]+\.md)` \| (.+?) \| [^|]+ \|$", re.M)


def sets(folder):
    """[(number, path, read it when)] as `rules/README.md` lists them."""
    rules = Path(folder, "rules")
    return [(number, rules / name, when) for name, number, when in ROW.findall((rules / "README.md").read_text(encoding="utf-8"))]


def answer(folder, words):
    """(found, text). One match: its text; several: their lines; none: the whole list."""
    listed, asked = sets(folder), " ".join(words).strip().lower()
    if not asked:
        pages = "\n".join(f"{page}: {Path(folder, page + '.md')}" for page in PAGES)
        return True, f"{_lines(listed)}\n{pages}"
    if asked in PAGES:
        return True, Path(folder, asked + ".md").read_text(encoding="utf-8")
    if asked.isdigit():
        hits = [s for s in listed if s[0] == f"{int(asked):02}"]
    else:
        hits = [s for s in listed if all(w in f"{s[1].stem} {s[2]}".lower() for w in asked.split())]
    if len(hits) == 1:
        return True, hits[0][1].read_text(encoding="utf-8")
    if hits:
        return True, _lines(hits)
    return False, _lines(listed)


def _lines(listed):
    return "\n".join(f"{number}  {when}\n    {path}" for number, path, when in listed)
