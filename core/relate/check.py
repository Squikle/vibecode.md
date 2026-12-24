"""`kit relate check`: is the map sound, and does it still find what `kmap/golden.md` asks for? And the notes for the vault."""
import collections
import json
import statistics
import time

from relate import answer, past
from relate.graph import TICK

ASKED = 20  # a golden question looks at the first 20
TOP = 20  # files a merge is held against
HUB = 30  # links, and more than 99 of 100 nodes have


def golden(g, text, where):
    """`- `topic` has `a` `b`; not `c`` or `- `topic` via `link` `a``; `(git)` at the end: it needs the history -> faults."""
    asked = 0
    for number, line in enumerate(text.splitlines(), 1):
        if not line.lstrip().startswith(("- `", "* `")) or line.rstrip().endswith("(git)") and not g.about.get("past"):
            continue
        asked, at = asked + 1, f"{where}:{number}"
        head, via, rest = line.partition(" via ") if " has " not in line else (line, "", "")
        if not via:
            head, _, rest = line.partition(" has ") if " has " in line else line.partition(" not ")
        must, _, never = rest.partition(" not ") if via or " has " in line else ("", "", rest)
        topic, want = TICK.findall(head), TICK.findall(must)
        link = want.pop(0) if via and want else None
        got = answer.resolve(g, topic[0]) if topic else []
        if len(got) != 1:
            yield f"{at} `{topic[0] if topic else line[:40]}` is {'several things' if got else 'nothing'}"
            continue
        ranked, how = answer.flow(g, got[0])
        top = {n for n, _ in ranked[:ASKED]}
        for token, wanted in [(t, True) for t in want] + [(t, False) for t in TICK.findall(never)]:
            hit = answer.resolve(g, token)
            if len(hit) != 1:
                yield f"{at} `{token}` is {'several things' if hit else 'nothing'}"
            elif (hit[0] in top) != wanted:
                yield f"{at} `{topic[0]}` {'misses' if wanted else 'reaches'} `{token}`"
            elif link and how[hit[0]][:2] != (got[0], link):
                yield f"{at} `{topic[0]}` reaches `{token}` by `{how[hit[0]][1]}`, not `{link}`"
    g.about["asked"] = asked


def faults(g, questions, where):
    """([what is wrong], [what to look at])"""
    red = [t for level, t in g.issues if level == "red"] + [f"golden: {t}" for t in golden(g, questions, where)]
    look = [t for level, t in g.issues if level == "warn"]
    links = {n: len(v) for n, v in g.near.items()}
    most = max(HUB, sorted(links.values())[int(len(links) * 0.99)]) if links else HUB
    look += [f"{answer.short(g, n)} has {k} links, so it says little" for n, k in sorted(links.items(), key=lambda x: -x[1]) if k > most][:10]
    mods = [n for n in g.nodes if n.startswith("mod:")]
    for nid, n in sorted(g.nodes.items()):
        if n["kind"] == "spec" and n["path"] and not n["status"].startswith(("done", "merged")):
            look += [f"open spec {nid[5:]} names no code file"] if not g.linked(nid, "touches-file") else []
            look += [f"open spec {nid[5:]} is in no module"] if mods and not any(o in mods for o in g.linked(nid, "part-of")) else []
    return red, look + [f"module {m[4:]} is empty" for m in mods if not g.linked(m, "has")]


def stats(g):
    kinds, links = collections.Counter(n["kind"] for n in g.nodes.values()), collections.Counter(k for _, k, _ in g.edges)
    return [f"{len(g.nodes)} things: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common()),
            f"{len(g.edges)} links: " + ", ".join(f"{k} {n}" for k, n in links.most_common())]


def export(g, folder):
    """Notes with links for Obsidian in `<folder>/mesh/`, made anew: a changed one is written, one of a thing that is gone goes."""
    out, notes, head = folder.resolve() / "mesh", {}, g.about["head"][:8]
    for nid, n in sorted(g.nodes.items()):
        if n["kind"] not in ("mod", "spec", "area", "job"):
            continue
        near = sorted(g.near.get(nid, ()), key=lambda e: (-e[3], e[0]))
        named = [f"- {r} [[mesh/{o.replace('/', '__').replace(':', '/', 1)}|{o.partition(':')[2]}]]" for o, _, r, *_ in near if o.startswith(("mod:", "spec:", "area:", "job:"))]
        code = [f"- {r} `{o[5:]}`" for o, _, r, *_ in near if o.startswith("file:")][:40]
        notes[nid.replace("/", "__").replace(":", "/", 1) + ".md"] = "\n".join(
            ["---", f"kind: {n['kind']}", f"status: {json.dumps(n['status'])}", f"source: {json.dumps(n['path'] or '')}", "---",
             "> made by `kit relate export`; edit the source, not this note", "", f"# {nid.partition(':')[2]}", "", n["l0"], "",
             "## Links", *(dict.fromkeys(named) or ["- none"]), "", "## Files", *(code or ["- none"]), ""])
    notes["index.md"] = "\n".join(["# What belongs to what", "", *(f"- [[mesh/{p[:-3]}|{p[:-3]}]]" for p in notes), ""])
    wrote = 0
    for name, text in notes.items():
        at = out / name
        if at.resolve().is_relative_to(out) and not (at.is_file() and at.read_text(encoding="utf-8", errors="replace") == text):
            at.parent.mkdir(parents=True, exist_ok=True)
            at.write_text(text, encoding="utf-8", newline="\n")
            wrote += 1
    gone = [p for p in out.rglob("*.md") if p.relative_to(out).as_posix() not in notes]
    for p in gone:
        p.unlink()
    return f"{len(notes)} notes at {head}: {wrote} written, {len(gone)} removed, in {out}"


def measure(graph, topic, commit):
    """How many of the code files that a merge changed the map had named before it."""
    code = [(letter, old or p) for letter, p, old in commit["files"] if past.is_code(p) and not p.startswith(graph.about["docs"])]
    were, new = {p for letter, p in code if letter != "A" and p in graph.files}, sum(letter == "A" for letter, _ in code)
    if len(commit["files"]) > past.WHOLE:
        return {"why": f"it changed over {past.WHOLE} files: it moved a tree"}
    if not were:
        return {"why": "it changed no code file that was there before"}
    order = answer.files(graph, topic)
    top = order[:TOP]
    return {"found": len(were & set(top)), "of": len(were), "new": new, "shown": len(top), "missed": sorted(were - set(top)),
            **{f"at{k}": round(len(were & set(order[:k])) / len(were), 3) for k in (5, 10, 15, TOP)}}


def line(batch, r):
    if "why" in r:
        return f"{batch}: not measured, {r['why']}"
    more = f"; missed {', '.join(r['missed'][:3])}" + (f" +{len(r['missed']) - 3}" if len(r["missed"]) > 3 else "") if r["missed"] else ""
    return f"{batch}: the map named {r['found']} of the {r['of']} files it changed ({r['new']} new){more}"


def means(rows):
    got = [r for r in rows if "why" not in r]
    return f"{len(got)} of {len(rows)} jobs measured; of the files they changed the map had named " + (", ".join(
        f"{statistics.mean(r[f'at{k}'] for r in got):.3f} in the first {k}" for k in (5, 10, 15, TOP)) if got else "none")


def log(path, batch, sha, r):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps({"batch": batch, "sha": sha[:8], "at": int(time.time()), **r}) + "\n")
