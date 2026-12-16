"""Text helpers of the vault script: table cells, sections, ids, names, hashes. Stdlib only."""
import hashlib, json, re

STATE = {"📋": "ready", "🧹": "grooming", "⏸": "owner", "🔨": "building", "🔀": "review", "✅": "done", "🔴": "blocked"}
LABELS = ("1 Needs planning", "2 Planned, waits", "3 Planned, can start", "4 Building", "5 In review", "Parked", "Merged")
WIKI = re.compile(r"\[\[([^\[\]\n]+?)\]\]")
VOLATILE = re.compile(rb"^(?:rev: .*|> \[!info\] rev .*)$", re.M)   # changes every build: never a reason to rewrite
BAD_HEAD = re.compile(r"[|#^\[\]:%]")
TICK_ID = re.compile(r"`(-?[A-Za-z0-9][A-Za-z0-9-]*)`")  # either case: ids like `B04-pivot-and-fonts`


def h12(x):
    return hashlib.sha256(x if isinstance(x, bytes) else x.encode("utf-8")).hexdigest()[:12]


def yv(v):
    return json.dumps(v, ensure_ascii=False)       # a JSON scalar is a valid YAML scalar


def cells(line):
    """Split a table row on `|` outside backticks."""
    out, cur, tick = [], "", False
    for ch in line.strip().strip("|"):
        tick ^= ch == "`"
        if ch == "|" and not tick:
            out.append(cur.strip()); cur = ""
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


def stable(data):
    return VOLATILE.sub(b"", data)
