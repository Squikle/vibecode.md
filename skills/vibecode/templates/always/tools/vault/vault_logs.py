"""The vault's logs (vaultify `--logs`, README "Logs"): one line per event, `- YYYY-MM-DD [hh:mm] [TYPE] text key=value`,
each a note under `log/<log>/` with its fields as properties, and the log's index note `log/<log>.md`. Stdlib only."""
import datetime, re

from vault_merge import h12

ID = re.compile(r"`([\w.-]+)`")
LOG_DIR = "docs/log"                        # the committed logs; the local ones come by --logs
LOCAL_LOGS = (".work/coordinator-log.md", ".work/log")      # the default local ones, under the main tree
LOG_KEEP = 2000                             # notes per log, the newest; its index note counts them all
LOG_NEWEST = 30                             # events listed on a log's index note
LOG_START = re.compile(r"^(?:[-*] +)?\d{4}-\d\d-\d\d")      # a line that means to be an event
LOG_LINE = re.compile(r"^(?:[-*] +)?(\d{4}-\d\d-\d\d)(?:[ T](\d\d):(\d\d)(?::\d\d)?)?(?:\s+(.*?))?\s*$")
LOG_TYPE = re.compile(r"([A-Z][A-Z0-9_-]+)(?!\w)(?:\s*:)?\s*")  # the first word in capitals is the type; none: `note`
KV = re.compile(r'(?<![^\s(])([a-z][a-z0-9_]*)=("[^"]*"|[^\s"]+)')
TAG = re.compile(r"(?<![\w&/#])#([A-Za-z][\w/-]*)")
NUMBER = re.compile(r"-?(?:0|[1-9]\d{0,11})(?:\.\d+)?")
TEXT_KEYS = {"sha", "id", "rev", "commit", "batch", "version"}   # digits there are a name, not a number
OWN_KEYS = {"type", "date", "day", "log", "tags", "source", "rev", "batches"}  # the build's; such a key stays in the text
FENCE = re.compile(r"^\s*(```|~~~)")


def slug(text: str) -> str:
    return re.sub(r"[^\w-]+", "-", text.lower()).strip("-")[:60] or "x"


def alias(text: str, n: int = 90) -> str:
    text = re.sub(r"[\[\]|]", " ", " ".join(text.split()))
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def value(key: str, raw: str):
    if raw.startswith('"'):
        return raw[1:-1]
    raw = raw.rstrip(".,;)")
    if key in TEXT_KEYS:
        return raw
    if raw in ("true", "false"):
        return raw == "true"
    if NUMBER.fullmatch(raw):
        return float(raw) if "." in raw else int(raw)
    return raw


def parse_log(text: str):
    """A log's events and misses. An event is a line `[- ]YYYY-MM-DD [hh:mm[:ss]] [TYPE[:]] text`; the text's
    `key=value` / `key="a value"` are its properties (numbers and true/false typed), `#tag`s its tags, backticked ids
    its batches; indented lines under it are its body. A line that starts with a date and is none of that is a miss;
    any other line (headings, prose, fenced code) is not an event."""
    events, misses, fence, last = [], [], False, None
    for n, raw in enumerate(text.splitlines(), 1):
        if FENCE.match(raw):
            fence, last = not fence, None
            continue
        line = raw.strip()
        if fence:
            continue
        if not line:
            last = None
            continue
        if last is not None and raw[:1] in (" ", "\t") and not LOG_START.match(line):
            last["more"].append(line)
            continue
        last = None
        if not LOG_START.match(line):
            continue
        m = LOG_LINE.match(line)
        if not m:
            misses.append((n, "not `YYYY-MM-DD [hh:mm] TYPE text`"))
            continue
        day, hh, mm, rest = m[1], m[2], m[3], m[4] or ""
        try:
            datetime.date.fromisoformat(day)
            if hh and (int(hh) > 23 or int(mm) > 59):
                raise ValueError
        except ValueError:
            misses.append((n, f"no such date or time: {line[:16]!r}"))
            continue
        t = LOG_TYPE.match(rest)
        text_ = rest[t.end():] if t else rest
        if not t and not text_:
            misses.append((n, "a date and nothing else"))
            continue
        props = {}
        for k, v in KV.findall(text_):
            if k not in OWN_KEYS:
                props.setdefault(k, value(k, v))
        last = {"line": n, "raw": line, "day": day, "time": f"{hh}:{mm}" if hh else "", "word": t[1] if t else "",
                "type": t[1].lower() if t else "note", "text": text_, "props": props,
                "tags": sorted(set(TAG.findall(text_))), "ids": list(dict.fromkeys(ID.findall(text_))), "more": []}
        events.append(last)
    return events, misses


def log_name(rel: str) -> str:
    """`ops/deploys.md` -> `ops-deploys`: a log's name, its folder under `log/`."""
    return slug(rel[:-3] if rel.endswith(".md") else rel).replace("_", "-") or "log"


def log_files(given):
    """(name, file) for a log file, or each `*.md` under a log folder (named by its path there)."""
    if given.is_file():
        return [(log_name(given.name), given)]
    return [(log_name(p.relative_to(given).as_posix().replace("/", "-")), p) for p in sorted(given.rglob("*.md"))]


def notes(b):
    """Each log of Build `b`: one note per event, the newest LOG_KEEP, under `log/<name>/`, and its index note
    `log/<name>.md` (counts by type, the newest events, the lines that are not events). A bad line of a committed log
    is a miss; of a local one a `log_misses` count, shown on its index note."""
    found = {}
    given = [(b.root / LOG_DIR, True)] if (b.root / LOG_DIR).is_dir() else []
    for top, committed in given + [(p, False) for p in b.local]:
        for name, p in log_files(top):
            rel = p.relative_to(b.root).as_posix() if committed else b.shown(p)
            events, misses = parse_log(p.read_text(encoding="utf-8", errors="replace"))
            lg = found.setdefault(name, {"events": [], "sources": [], "misses": []})
            lg["sources"].append(rel)
            lg["events"] += [{**e, "source": rel} for e in events]
            for n, why in misses:
                (b.miss if committed else b.log_miss).append(f"{rel}:{n}: {why}")
                lg["misses"].append(f"`{rel}:{n}`: {why}")
    for name, lg in sorted(found.items()):
        evs = sorted(lg["events"], key=lambda e: (e["day"], e["time"]))   # stable: a file's order within a minute
        if not evs and not lg["misses"]:
            continue
        named, used = [], set()
        for e in evs:
            when = e["day"] + ("-" + e["time"].replace(":", "") if e["time"] else "")
            stem = f"{when}-{slug(e['type'])[:24]}-{h12(e['raw'].encode('utf-8'))[:6]}"
            k, i = stem, 2
            while k in used:
                k, i = f"{stem}-{i}", i + 1
            used.add(k)
            named.append((k, e))
        for k, e in named[-LOG_KEEP:]:
            bids = [x for x in e["ids"] if x in b.batches]
            date = f"{e['day']} {e['time']}".strip()
            meta = {"type": e["type"], "date": date, "day": e["day"], "log": name, "tags": e["tags"] or None,
                    "source": e["source"], "batches": bids or None, **e["props"]}
            body = [f"# {e['word'] or 'Note'} {date}", "", e["text"] or "(no text)"] + ([""] + e["more"] if e["more"] else [])
            body += ["", f"- Log: [[log/{name}]]"] + (["- Batches: " + ", ".join(f"[[batches/{x}]]" for x in bids)] if bids else [])
            b.add(f"log/{name}/{k}.md", meta, "\n".join(body))
        counts = {}
        for e in evs:
            c = counts.setdefault(e["type"], [0, ""])
            c[0], c[1] = c[0] + 1, max(c[1], f"{e['day']} {e['time']}".strip())
        first = f"{evs[0]['day']} {evs[0]['time']}".strip() if evs else ""
        last = f"{evs[-1]['day']} {evs[-1]['time']}".strip() if evs else ""
        b.log_count[name] = len(evs)
        head = (f"{len(evs)} events, {first or '-'} to {last or '-'}, from " + ", ".join(f"`{s}`" for s in lg["sources"])
                + (f"; a note for each of the newest {LOG_KEEP}" if len(evs) > LOG_KEEP else "") + ".")
        body = [f"# Log: {name}", "", head, "", "Every view: [[Logs.base]]", "", "| Type | Events | Last |", "|---|---|---|"]
        body += [f"| {t} | {c[0]} | {c[1]} |" for t, c in sorted(counts.items(), key=lambda kv: (-kv[1][0], kv[0]))]
        body += ["", "## Newest", ""] + [f"- {e['day']} {e['time']} **{e['word'] or 'note'}** [[log/{name}/{k}|{alias(e['text']) or k}]]"
                                         .replace("  **", " **") for k, e in reversed(named[-LOG_NEWEST:])]
        if lg["misses"]:
            body += ["", f"## Not events ({len(lg['misses'])})", "", "Lines that start with a date but fit no event shape "
                     "(`tools/vault/README.md`, Logs):", ""] + [f"- {m}" for m in lg["misses"][:20]]
        b.add(f"log/{name}.md", {"log": name, "events": len(evs), "first": first, "last": last,
                                 "sources": lg["sources"]}, "\n".join(body))
