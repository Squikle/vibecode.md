"""Helpers for text: cells of a table, sections, ids, names, hashes; and the links that name nothing (`dangling`)."""
import hashlib
import re

STATE = {"📋": "ready", "🧹": "grooming", "⏸": "owner", "🔨": "building", "🔀": "review", "✅": "done", "🔴": "blocked"}
WIKI = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
HEAD = re.compile(r"^#{1,6}\s+(.+?)\s*#*\s*$", re.M)
CODE = re.compile(r"^(```|~~~).*?^\1\s*$", re.M | re.S)       # a fenced block: its links are text
TICKS = re.compile(r"`[^`\n]*`")
OUTSIDE = {"now": "live/Now.md"}                              # written by `kit view`
BAD_HEAD = re.compile(r"[|#^\[\]:%]")
TICK_ID = re.compile(r"`(-?[a-z0-9][a-z0-9-]*)`")


def h12(x):
    return hashlib.sha256(x if isinstance(x, bytes) else x.encode("utf-8")).hexdigest()[:12]


def cells(line):
    """Split a table row on `|` outside backticks."""
    out, cur, tick = [], "", False
    for ch in line.strip().strip("|"):
        tick ^= ch == "`"
        if ch == "|" and not tick:
            out.append(cur.strip())
            cur = ""
        else:
            cur += ch
    return out + [cur.strip()]


def sections(text, level="## "):
    """[(heading, line, body)] by headings of exactly this level; the first has heading None."""
    out, cur, start, buf = [], None, 0, []
    for i, l in enumerate(text.splitlines()):
        if l.startswith(level) and not l.startswith(level + "#"):
            if cur is not None or buf:
                out.append((cur, start, "\n".join(buf)))
            cur, start, buf = l[len(level):].strip(), i + 1, []
        else:
            buf.append(l)
    return out + [(cur, start, "\n".join(buf))]


def safe(name):
    return re.sub(r'[\\/:*?"<>|#^\[\]`]', "", name)[:80].strip(" .") or "untitled"


def first_words(text, n=10):
    return " ".join(re.sub(r"[`*\[\]]", "", text).split()[:n])


def one_line(text):
    return " ".join((text or "").split())


def clip(text, n=90):
    """One line, cut on a word boundary near n characters."""
    t = one_line(text)
    if len(t) <= n:
        return t
    cut = t[:n].rsplit(" ", 1)[0].rstrip(",;:")
    return (cut or t[:n]) + "…"


def first_sentence(text):
    """The first sentence: up to a `.`, `!` or `?` followed by a space, outside backticks."""
    tick = False
    for i, ch in enumerate(text):
        tick ^= ch == "`"
        if not tick and ch in ".!?" and (i + 1 == len(text) or text[i + 1] == " "):
            return text[:i + 1]
    return text


def stem(bid):
    return re.sub(r"-\d+[a-z]?$", "", bid)


def ids(text):
    """Backticked ids in order; a bare `-N` means the previous id's stem plus `-N` (`connectors-1`, `-2`)."""
    out = []
    for i in TICK_ID.findall(text):
        if i.startswith("-"):
            if not out:
                continue
            i = stem(out[-1]) + i
        out.append(i)
    return out


def history_key(path):
    """A spec is its id wherever it sits (docs/specs, docs/specs/done); any other file is its path."""
    if path.startswith("docs/specs/") and path.endswith(".md"):
        return "spec:" + path.rsplit("/", 1)[-1][:-3]
    return path


def noted(path, folder):
    """A path of the project, as the notes have it: the docs' folder reads as `docs/`."""
    return "docs/" + path[len(folder):] if path.startswith(folder) else path


def norm(h: str) -> str:
    """A heading as a link names it: Obsidian drops `# | ^ : [ ] %` from the link."""
    return re.sub(r"\s+", " ", re.sub(r"[#|^:\[\]%]", " ", h)).strip()


def dangling(out: dict) -> list[str]:
    """`<note>: [[link]]` for each link in `out` (rel path -> bytes) that names nothing, in note order."""
    md = {r: d.decode("utf-8", errors="replace") for r, d in out.items() if r.endswith(".md")}
    heads = {r: {norm(h) for h in HEAD.findall(t)} for r, t in md.items()}
    idx = {}                                                  # every name a link may use -> the note
    for r in out:
        parts = r.split("/")
        for i in range(len(parts)):
            suf = "/".join(parts[i:]).lower()
            idx.setdefault(suf, r)
            if r.endswith(".md"):
                idx.setdefault(suf[:-3], r)
    for name, r in OUTSIDE.items():
        idx.setdefault(name, r)
    bad = []
    for r, t in md.items():
        for name in WIKI.findall(TICKS.sub("", CODE.sub("", t))):
            nm, _, sub = name.split("|", 1)[0].partition("#")
            hit = idx.get(nm.strip().lower())
            if not hit or sub and (
                    hit.endswith(".base") and f"name: {sub}\n" not in out[hit].decode("utf-8", errors="replace")
                    or hit.endswith(".md") and norm(sub) not in heads.get(hit, ())):
                bad.append(f"{r}: [[{name}]]")
    return bad
