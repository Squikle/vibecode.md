"""Which pieces fit the words best, and how a hit looks."""
import heapq
import math
import re

POOL, CLOSE = 3000, 400  # pieces of the second and of the third look
NEAR, SHORT = 0.3, 0.1  # what the words standing close together adds, and a short text
APART = 0.8  # what a word of two parts, `core-find`, still weighs where the parts stand apart
PER_SOURCE = 3  # hits of one chat or file, before the others had their turn
SHOWN = 300  # characters of a hit
AROUND = 2  # messages before and after, in `show`
WHO = {"owner": 1.4, "code": 0.6}  # the owner's oldest word still stands above an agent's newest
FADE = 0.25  # so much of a hit's weight goes with its age
HALF_DAYS = 21
STOP = set("""a an and any are as asked at be been but by can could did do does for from had has have how i if in into is
it its me my of on or our said say says so than that the their them then there these they this those to was we were what
when where which who why will with would you your about""".split())


def terms(text):
    """The words that count, as FTS5 phrases: `core-find` is one word of two parts."""
    found = [w.strip("'\".,;:!?()[]{}`").lower() for w in text.split()]
    found = [w for w in dict.fromkeys(found) if re.search(r"[^\W_]", w)]
    return [w for w in found if w not in STOP] or found


def _phrase(term):
    return '"' + term.replace('"', '""') + '"'


def _keys(words):
    """What marks a word in a text: its first five letters stand in for its stem."""
    parts = dict.fromkeys(p[:5] if len(p) > 5 else p for w in words for p in re.findall(r"[^\W_]+", w))
    return [re.compile(rf"(?<![^\W_]){re.escape(p)}", re.I) for p in parts]


def snippet(text, words, width=SHOWN):
    """(the `width` characters that hold the most of the words, which part of the words they hold)."""
    text, keys = " ".join(text.split()), _keys(words)
    room = width - 6 if len(text) > width else width
    spots = sorted((m.start(), n) for n, key in enumerate(keys) for m in key.finditer(text))
    best, at = 0, 0
    for i, (start, _) in enumerate(spots):
        held = len({n for spot, n in spots[i:i + 60] if spot < start + room - 60})
        if held > best:
            best, at = held, start
    if len(text) <= width:
        return text, best / len(keys)
    at = max(0, min(at - 40, len(text) - room))
    return "..." * (at > 0) + text[at:at + room] + "..." * (at + room < len(text)), best / len(keys)


def _again(shown, text):
    """The same words were shown already: a report comes back to its parent, and is quoted."""
    middle = " ".join(text.split()).strip(".")
    middle = middle[len(middle) // 4:][:80]
    return any(middle in other for other in shown)


def _held(db, words, kinds, since):
    """{piece: the weight of the words it holds, 1 for all of them}. A rare word weighs more."""
    total = db.execute("select max(id) from piece").fetchone()[0] or 1
    allowed = None
    if since or len(kinds) < 3:
        allowed = {i for i, in db.execute(
            f"select p.id from piece p join source s on s.id = p.source where s.kind in ({','.join('?' * len(kinds))}) "
            "and p.at >= ?", (*kinds, since or ""))}
    held, whole = {}, 0

    def holding(query):
        ids = {i for i, in db.execute("select rowid from words where words match ?", (query,))}
        return ids if allowed is None else ids & allowed
    for word in words:
        parts = [_phrase(part) for part in re.findall(r"[^\W_]+", word)]
        ids = holding(_phrase(word))
        apart = holding(" AND ".join(parts)) - ids if len(parts) > 1 else ()  # "short and long term" for `short-term`
        weight = math.log((total - len(ids) + 0.5) / (len(ids) + 0.5) + 1)
        whole += weight
        for i in ids:
            held[i] = held.get(i, 0) + weight
        for i in apart:
            held[i] = held.get(i, 0) + APART * weight
    return {i: weight / whole for i, weight in held.items()}


def find(db, text, kinds, since, now, count):
    """The best `count` hits, as dicts, and how many pieces hold a word at all.

    Three looks, each at fewer pieces: the words a piece holds; who said it and when; how close the words stand.
    FTS5's own `bm25` took 15 s for four common words in 200,000 pieces."""
    words, first = terms(text), []
    held = _held(db, words, kinds, since)
    for start in range(0, len(pool := heapq.nlargest(POOL, held, key=lambda i: (held[i], i))), 500):
        some = pool[start:start + 500]
        for i, ref, n, who, at, source, kind, key, name, role in db.execute(
                "select p.id, p.ref, p.n, p.who, p.at, s.id, s.kind, s.key, s.name, s.role from piece p join source s on "
                f"s.id = p.source where p.id in ({','.join(map(str, some))})"):
            days = max(0, (now - now.fromisoformat(at)).total_seconds() / 86400)
            weight = WHO.get(who, 1) * (1 - FADE + FADE * 0.5 ** (days / HALF_DAYS))
            first.append((held[i] * weight, at, i, weight, {
                "id": _name(kind, key, ref, n), "kind": kind, "key": key, "name": name, "at": at, "who": who, "role": role,
                "source": source, "ref": ref}))
    close = []
    for _, at, i, weight, hit in heapq.nlargest(CLOSE, first, key=lambda f: f[:3]):
        body = db.execute("select body from words where rowid = ?", (i,)).fetchone()[0]
        hit["text"], near = snippet(body, words)
        hit["body"] = " ".join(body.split())
        close.append(((held[i] + NEAR * near + SHORT / (1 + len(body) / 1200)) * weight, at, i, hit))
    out, more, shown, per, refs = [], [], [], {}, set()
    for *_, hit in sorted(close, key=lambda s: s[:3], reverse=True):
        if (hit["source"], hit["ref"]) in refs or _again(shown, hit["text"]):
            continue
        shown.append(hit.pop("body"))
        refs.add((hit["source"], hit["ref"]))
        per[hit["source"]] = per.get(hit["source"], 0) + 1
        (out if per[hit["source"]] <= PER_SOURCE else more).append(hit)
        if len(out) == count:
            break
    return (out + more)[:count], len(held)


def _name(kind, key, ref, n):
    return (ref if kind == "chats" else f"{key}:{ref}") + (f".{n}" if n and kind == "chats" else "")


def show(db, name):
    """The message or paragraph of a hit id with those around it: [(is it the one, who, role, at, id, text)], or None."""
    key, _, ref = name.rpartition(":")
    kind, n = "", 0
    if not key:
        found = re.fullmatch(r"(.+?)(?:\.(\d+))?", name)
        ref, n, kind = found[1], int(found[2] or 0), "chats"
    row = db.execute("select s.id, s.kind, s.key, s.name, s.role from piece p join source s on s.id = p.source where "
                     "p.ref = ? and (s.kind = ? or s.key = ?) limit 1", (ref, kind, key)).fetchone()
    if not row:
        return None
    source, kind, key, title, role = row
    refs = [r for r, in db.execute("select ref from piece where source = ? group by ref order by min(id)", (source,))]
    at = refs.index(ref)
    out = []
    for other in refs[max(0, at - AROUND):at + AROUND + 1]:
        parts = db.execute("select p.who, p.at, w.body from piece p join words w on w.rowid = p.id where p.source = ? and "
                           "p.ref = ? and p.n >= ? order by p.n", (source, other, n if other == ref else 0)).fetchall()
        if parts:
            out.append((other == ref, parts[0][0], role, parts[0][1], _name(kind, key, other, 0),
                        "\n".join(p[2] for p in parts)))
    return {"kind": kind, "key": key, "name": title, "texts": out}
