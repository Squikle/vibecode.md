"""`kit find`: what was already said, decided or reported in this project. On demand only; it asks no model."""
import argparse
import re
import sys
from datetime import datetime, timedelta

import common
from find import index, rank
from find.mask import mask

HELP = """kit find: what was already said, decided or reported in this project's chats, docs and reports.

  {}

Hidden as <masked> before anything is stored: the known forms of keys; what stands on the same line behind password,
passwd, pwd, pw, pass, secret, token or key and a `:`, `=`, `->` or `is`; a long random-looking word near such a name;
the whole answer to a question that names one. Hiding by pattern misses some: a password written without its name stays,
and so does a short value on the line below `token:`, `key:`, `secret:` or `pass:`. It also hides harmless lines. A part
removed from an older message stays findable; once the owner has deleted .work/kit/find.sqlite, the next call reads everything anew."""
HOW = 'kit find "<words>" [--in chats,docs,reports] [--since <days>] [-n <count>], or kit find --show <hit id>'
MOST = 5000  # bytes of an answer, about 1,500 tokens
TARGET, BESIDE = 2400, 450  # characters of a shown message, and of each one around it


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def main(argv):
    args = Args(prog="kit find", add_help=False, allow_abbrev=False)
    args.add_argument("words", nargs="*")
    args.add_argument("--in", dest="kinds")
    args.add_argument("--since", type=float)
    args.add_argument("-n", type=int, default=8)
    args.add_argument("--show")
    args.add_argument("-h", "--help", action="store_true")
    got = args.parse_args(argv[1:])
    if got.help:
        print(HELP.format(HOW))
        return 0
    words, kinds = " ".join(got.words), list(dict.fromkeys((got.kinds or ",".join(index.SOURCES)).split(",")))
    if bad := [k for k in kinds if k not in index.SOURCES]:
        common.refuse(f"no source {bad[0]!r}", HOW, 2)
    if got.show:
        if words:
            common.refuse("words and --show together", HOW, 2)
        return _show(got.show)
    if not rank.terms(words):
        common.refuse("no words", HOW, 2)
    if not 1 <= got.n <= 50 or got.since is not None and not 0 < got.since < 36500:
        common.refuse("-n takes 1 to 50, --since a number of days above 0", HOW, 2)
    return _find(words, kinds, got.since, got.n)


def _search(kinds, ask):
    if not index.place().is_file():
        print("kit find: building the index, once; this may take a minute", file=sys.stderr)
    return index.search(kinds, ask)


def _find(words, kinds, days, count):
    now = datetime.now()
    since = (now - timedelta(days=days)).isoformat(timespec="seconds") if days else None

    def ask(db):
        size = dict(db.execute("select kind, count(*) from source group by kind"))
        return (*rank.find(db, words, kinds, since, now, count), size)
    (hits, held, again, size), notes, blind = _search(kinds, ask)
    tail = "".join(f"{mask(note)[:400]}\n" for note in notes)
    where = ", ".join(f"{size.get(kind, 0)} {kind}" for kind in kinds if kind not in blind)
    if not hits and blind:
        common.refuse(f"nothing in {where}; " * bool(where) + " ".join(notes), "try again, or read that source yourself", 2)
    none = "NO HIT, but not all was read (see above)," if any(n.startswith("NOT ") for n in notes) else "NOTHING FOUND"
    span = f" of the last {days:g} days" if days else ""
    left, lines = MOST - len(tail.encode()) - 200, []
    for n, hit in enumerate(hits, 1):
        text = (f"{n}. {_age(hit['at'], now)} | {_who(hit['who'], hit['role'])} | {_where(hit)} | {hit['id']}\n"
                f"   {hit['text']}\n")
        left -= len(text.encode())
        if left < 0:
            tail = f"{len(hits) - n + 1} more hits cut: name more words, or a smaller -n\n" + tail
            break
        lines.append(text)
    same = f", {again} repeat{'s' * (again != 1)} of the same text left out" if again else ""
    print("".join(lines) + tail + (f"searched {where}{span}: {held} places hold a word{same}; more of a hit: "
                                   "kit find --show <id>" if hits else f"{none} in {where}{span}"))
    return 0


def _age(at, now):
    s = max(0, (now - datetime.fromisoformat(at)).total_seconds())
    age = f"{s / 60:.0f} min" if s < 3600 else f"{s / 3600:.0f} h" if s < 86400 else f"{s / 86400:.0f} d"
    return f"{at[:16].replace('T', ' ')}, {age} ago"


def _who(who, role):
    return {"agent": f"agent {role or '?'}", "code": f"code, to {role or 'an agent'}", "file": "written"}.get(who, who)


def _where(hit):
    if hit["kind"] != "chats":
        return hit["kind"][:-1]
    title = " ".join((hit["name"] or "no title").split())
    return f'"{title[:60]}{"..." * (len(title) > 60)}" {hit["key"]}'


def _show(name):
    name = name.strip()
    kinds = ["chats"] if ":" not in name else ["reports"] if name.startswith(".work/") else ["docs"]
    found, notes, _ = _search(kinds, lambda db: rank.show(db, name))
    if not found:
        common.refuse(f"no hit {name!r} {' '.join(notes)}", "take the id at the end of a hit's first line", 2)
    now, out = datetime.now(), [_where(found) if found["kind"] == "chats" else found["key"]]
    room = {}  # of one message, with all its questions and answers
    for it, who, role, at, other, text in found["texts"]:
        most = room.get(other, TARGET if it else BESIDE)
        text = re.sub(r"\n{2,}", "\n", text.strip())
        room[other] = max(0, most - len(text))
        if not most:
            continue
        cut = f" ... [{len(text) - most} characters more]" * (len(text) > most)
        out.append(f"{'>>' if it else '--'} {_age(at, now)} | {_who(who, role)} | {other}\n{text[:most]}{cut}")
    print("\n".join([*out, *map(mask, notes)]))
    return 0
