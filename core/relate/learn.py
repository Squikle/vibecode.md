"""The map learns from what jobs really changed, by a script: no model and nobody has to review. A pair without a link is
taken in, or put off with the reason, by how often jobs changed both ends; `undo` takes one back for good."""
import collections
import datetime
import hashlib
import itertools
import json
import re

import common
from relate import past
from relate.graph import TICK

REVIEWED = "kmap/reviewed.md"
TIMES, SHARE = 3, 0.25  # a pair is taken: changed together by 3 merges, and by a quarter of those that changed the rarer end
AGAIN = 2  # merges since an old "no" that ask the question anew
OWNER = "owner"


def place():
    return common.work() / "kit" / "relate-found.jsonl"


def read(path):
    """What agents found and the map lacked: {"a", "b", "kind", "evidence", "why", "at"} a line; a broken line is skipped."""
    out = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines() if path.is_file() else ():
        try:
            c = json.loads(line)
            out[c["a"], c["b"], c["kind"], c["evidence"]] = c
        except (ValueError, KeyError, TypeError):
            continue
    return list(out.values())


def reviewed(text):
    """[(yes or no, a, b, date, by whom, why)] of `kmap/reviewed.md`."""
    out, yes = [], None
    for line in text.splitlines():
        if line.startswith("## "):
            yes = {"accepted": True, "rejected": False}.get(line[3:].strip().lower())
        elif yes is not None and line.startswith("| `"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")] + [""] * 5
            if len(ends := TICK.findall(cells[0] + cells[1])) == 2:
                out.append((yes, *ends, cells[2], cells[3], cells[4]))
    return out


def seconds(day):
    """0.0: no date that can be read."""
    try:
        return datetime.datetime.fromisoformat(re.sub(r"[Zz]$", "+00:00", day)).timestamp()
    except ValueError:
        return 0.0


def evidence(graph, history, often, found):
    """(a, b) -> {"at": [when a merge changed both], "of": merges that changed the rarer end, "said": [an agent's words]}"""
    out = collections.defaultdict(lambda: {"at": [], "of": 1, "said": []})
    built = collections.defaultdict(set)
    for sid, sha in {(s, sha) for (s, kind, _), (_, _, sha) in graph.edges.items() if kind == "implemented-in"}:
        built[sha] |= {o for o in graph.linked(sid, "part-of") if o.startswith("mod:")}
    for c in history[:past.RECENT]:
        files = sorted({f"file:{p}" for letter, p, _ in c["files"] if letter != "D" and p in graph.files})
        if not c["merge"] or len(c["files"]) > past.WHOLE:
            continue
        pairs = itertools.combinations(files, 2) if len(files) <= past.CO_MOST else ()
        for pair in itertools.chain(pairs, ((f, m) for f in files for m in built.get(c["sha"][:8], ()))):
            out[pair]["at"].append(c["at"])
            out[pair]["of"] = min(often[x] for x in pair if x in often)
    for c in found:
        a, b = graph.ref(c["a"]), graph.ref(c["b"])
        if a and b and a != b:
            p = out[tuple(sorted((a, b)))]
            p["said" if c["kind"] == "self-report" else "at"].append(c.get("why") or "no words" if c["kind"] == "self-report" else seconds(c.get("at", "")))
    return out


def judge(p):
    """(taken?, why)"""
    n, share = len(p["at"]), len(p["at"]) / max(1, p["of"])
    if n and p["said"]:
        return True, f"an agent missed it, and {n} merge{'s' * (n > 1)} changed both"
    if n >= TIMES and share >= SHARE:
        return True, f"{n} of the {p['of']} merges that changed the rarer one changed both"
    if n < TIMES:
        return False, f"changed together {n} times, {TIMES} are needed" if n else "an agent missed it; no merge changed both yet"
    return False, f"only {n} of {p['of']} merges changed both: most jobs touch it"


def pair_id(pair):
    return hashlib.sha1("\n".join(sorted(pair)).encode()).hexdigest()[:10]


def link(graph, history, often, rows, found):
    """Adds the taken pairs as links. `about["learned"]`: the last 300 taken, and the best 100 that were put off."""
    no = {}
    for yes, a, b, date, who, _ in rows:
        a, b = graph.ref(a), graph.ref(b)
        if a and b and yes:
            graph.edge(a, "accepted", b, f"{graph.about['docs']}{REVIEWED}, {date} by {who}", "!")
        elif a and b:
            pair = tuple(sorted((a, b)))  # None: for good. So is a no without a date: nothing tells what came after it
            no[pair] = None if who == OWNER or not seconds(date) else max(seconds(date), no.get(pair) or 0)
    taken, off = [], []
    held = {tuple(sorted((s, d))) for s, _, d in graph.edges}
    for pair, p in evidence(graph, history, often, found).items():
        if pair in held:
            continue
        ok, why = judge(p)
        if pair in no and (no[pair] is None or sum(at > no[pair] for at in p["at"]) < AGAIN):
            ok, why = False, "taken back by the owner" if no[pair] is None else "an earlier review said no"
        row = [pair_id(pair), *pair, why, max([0, *p["at"]])]
        if ok:
            taken.append(row)
            graph.edge(*(pair[0], "learned", pair[1]), why, "~")
        elif len(p["at"]) >= TIMES or p["said"] or pair in no:
            off.append((len(p["at"]) / p["of"], row))
    graph.about["learned"] = {"taken": len(taken), "last": sorted(taken, key=lambda r: -r[4])[:300],
                              "off": [r for _, r in sorted(off, key=lambda x: (-x[0], x[1]))[:100]], "off_all": len(off)}


def undo(text, a, b, why):
    """The text of `kmap/reviewed.md` with the owner's no to a pair."""
    text = (text or "# Reviewed pairs of the map\n").rstrip("\n") + "\n"
    if re.findall(r"^## (.+?)\s*$", text, re.M)[-1:] != ["Rejected"]:
        text += "\n## Rejected\n\n| a | b | date | reviewer | reason |\n|---|---|---|---|---|\n"
    return text + f"| `{a}` | `{b}` | {datetime.datetime.now():%Y-%m-%dT%H:%M} | {OWNER} | {' '.join(why.replace('|', '/').split()) or '-'} |\n"


def note(path, a, b, who, why):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"a": a, "b": b, "kind": "self-report", "evidence": who, "why": " ".join(why.split())[:300],
                            "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}, ensure_ascii=False) + "\n")

