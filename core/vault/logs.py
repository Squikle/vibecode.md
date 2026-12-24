"""The lines of a log as notes: `- 2026-11-26 18:49 GATE verdict=red sha=c389b513 #ci`, each a note under `log/<log>/` with
its `key=value` as properties, and `log/<log>.md`, which counts them. Logs: `docs/log/`, and the main checkout's `.work/log/`."""
import datetime
import re
from pathlib import Path

from vault.text import h12

KEEP, NEWEST = 2000, 30                     # notes of a log; events its own note lists
LINE = re.compile(r"^(?:[-*] +)?(\d{4}-\d\d-\d\d)(?:[ T](\d\d:\d\d)(?::\d\d)?)?(?:\s+(.*?))?\s*$")
START = re.compile(r"^(?:[-*] +)?\d{4}-\d\d-\d\d")          # a line that means to be an event
TYPE = re.compile(r"([A-Z][A-Z0-9_-]+)(?!\w)(?:\s*:)?\s*")   # the first word in capitals; none: `note`
PAIR = re.compile(r'(?<![^\s(])([a-z][a-z0-9_]*)=("[^"]*"|[^\s"]+)')
WORDS = re.compile(r"(?<![\w&/#])#([A-Za-z][\w/-]*)")
NUMBER = re.compile(r"-?(?:0|[1-9]\d{0,11})(?:\.\d+)?")
AS_TEXT = {"sha", "id", "commit", "batch", "version"}       # digits there are a name, no number
OWN = {"type", "date", "day", "log", "tags", "source", "rev", "batches"}


def value(key, raw):
    if raw.startswith('"'):
        return raw[1:-1]
    raw = raw.rstrip(".,;)")
    if key in AS_TEXT or not (raw in ("true", "false") or NUMBER.fullmatch(raw)):
        return raw
    return raw == "true" if raw in ("true", "false") else float(raw) if "." in raw else int(raw)


def read(text):
    """(events, [(line, why)] of the lines that start with a date and are no event). Indented lines belong to the event
    above; headings, prose and fenced code are none."""
    events, misses, fence, last = [], [], False, None
    for n, raw in enumerate(text.splitlines(), 1):
        line, above = raw.strip(), last
        last = None
        if re.match(r"\s*(```|~~~)", raw):
            fence = not fence
        elif not fence and line and above and raw[:1] in " \t" and not START.match(line):
            above["more"].append(line)
            last = above
        elif not fence and START.match(line):
            m = LINE.match(line)
            try:
                datetime.datetime.fromisoformat(f"{m[1]}T{m[2] or '00:00'}")
            except (TypeError, ValueError):                     # no match, or no such day or time
                misses.append((n, "not `YYYY-MM-DD [hh:mm] TYPE text`"))
                continue
            kind = TYPE.match(m[3] or "")
            words = (m[3] or "")[kind.end() if kind else 0:]
            if not kind and not words:
                misses.append((n, "a date and nothing else"))
                continue
            found = {}
            for k, v in PAIR.findall(words):
                if k not in OWN:
                    found.setdefault(k, value(k, v))
            last = {"raw": line, "day": m[1], "date": f"{m[1]} {m[2] or ''}".strip(), "word": kind[1] if kind else "Note", "text": words,
                    "props": found, "tags": sorted(set(WORDS.findall(words))), "ids": re.findall(r"`([\w.-]+)`", words), "more": []}
            events.append(last)
    return events, misses


def slug(text):
    return re.sub(r"[^\w-]+", "-", text.lower()).strip("-").replace("_", "-")[:60] or "log"


def notes(b):
    """The logs of Build `b`. A bad line of one in git is a miss; of a local one it is only counted and listed."""
    found = {}
    for where, rows, bad in (("docs/log/", [(p, b.text[p]) for p in b.docs if p.startswith("docs/log/")], b.miss),
                             (".work/log/", b.local, b.log_miss)):
        for path, text in rows:
            events, misses = read(text)
            log = found.setdefault(slug(path.removeprefix(where)[:-3]), {"events": [], "from": [], "misses": []})
            log["from"].append(b.real(path))
            log["events"] += [{**e, "source": b.real(path)} for e in events]
            log["misses"] += (faults := [f"{b.real(path)}:{n}: {why}" for n, why in misses])
            bad += faults
    for name, log in sorted(found.items()):
        events, used, rows, kinds = sorted(log["events"], key=lambda e: e["date"]), {}, [], {}
        for e in events:
            stem = f"{e['date'].replace(' ', '-').replace(':', '')}-{slug(e['word'])[:24]}-{h12(e['raw'])[:6]}"
            used[stem] = used.get(stem, 0) + 1
            rows.append((stem if used[stem] == 1 else f"{stem}-{used[stem]}", e))
            kinds.setdefault(e["word"].lower(), []).append(e["date"])
        for stem, e in rows[-KEEP:]:
            named = [i for i in dict.fromkeys(e["ids"]) if i in b.batches]
            body = [f"# {e['word']} {e['date']}", "", b.linkify(e["text"]) or "(no text)", *([""] + e["more"] if e["more"] else []), "",
                    f"- Log: [[log/{name}]]"]
            b.add(f"log/{name}/{stem}.md", {"type": e["word"].lower(), "date": e["date"], "day": e["day"], "log": name, "tags": e["tags"] or None,
                                            "source": e["source"], "batches": named or None, **e["props"]}, "\n".join(body))
        if events or log["misses"]:
            b.log_count[name] = len(events)
            body = [f"# Log: {name}", "", f"{len(events)} events, from " + ", ".join(f"`{x}`" for x in log["from"]), "", "Every view: [[Logs.base]]", "",
                    "| Type | Events | Last |", "|---|---|---|",
                    *(f"| {k} | {len(v)} | {v[-1]} |" for k, v in sorted(kinds.items(), key=lambda kv: (-len(kv[1]), kv[0]))),
                    "", "## Newest", "", *(f"- {e['date']} **{e['word']}** [[log/{name}/{stem}]]" for stem, e in reversed(rows[-NEWEST:]))]
            if log["misses"]:
                body += ["", f"## Not events ({len(log['misses'])})", "", *(f"- `{x}`" for x in log["misses"][:20])]
            b.add(f"log/{name}.md", {"log": name, "events": len(events), "first": events[0]["date"] if events else None,
                                     "last": events[-1]["date"] if events else None, "sources": log["from"]}, "\n".join(body))
