"""The answers: a topic found (never a guess between two), what belongs to it in order, and where to read it."""
import collections
import itertools
import math
import posixpath
import re

from relate import lines
from relate.graph import KINDS

DECAY, LEAST = 0.7, 0.01  # each step away counts less; a share under LEAST stops
WEAK = 0.05  # a way between two under this is probably no relation; an area whose best is under it is a list
KEPT = ("tested-by", "imported-by", "bound-by")  # a third of the lines about a file is for these: old plans would fill them all
DAMPED = ("file", "dec", "area", "q")  # what many things name says less about each
ROLES = {  # what a role needs counts more
    "product": {"depends-on": 1.5, "same-files-as": 1.2, "cites": 1.5, "binds": 1.2, "mentions": 1.3, "part-of": 1.3, "conflicts": 2.0,
                "in-feature": 1.5, "asks-about": 1.3, "implemented-in": 0.6, "imports": 0.3, "co-changes": 0.5},
    "architect": {"imports": 1.5, "co-changes": 1.5, "maps": 1.3, "binds": 1.3, "implemented-in": 1.2, "depends-on": 1.2},
    "plan-review": {"depends-on": 1.5, "cites": 1.5, "binds": 1.3, "conflicts": 2.0, "mentions": 1.2, "maps": 1.2, "asks-about": 1.3},
    "builder": {"implemented-in": 1.5, "touches-file": 1.5, "tested-by": 1.5, "imports": 1.2, "binds": 1.2},
    "reviewer": {"binds": 1.5, "tested-by": 1.5, "imports": 1.2, "cites": 1.2},
    "librarian": {"mentions": 1.5, "cites": 1.5, "binds": 1.3, "supersedes": 1.3, "amends": 1.3, "asks-about": 1.5},
    "designer": {"part-of": 1.5, "shares-ui": 2.0, "touches-file": 1.3, "maps": 1.2, "imports": 0.6}}


def resolve(g, topic):
    """[the one id], [several it could be], or []."""
    t = topic.strip().replace("\\", "/")
    if t.partition(":")[0] in KINDS and ":" in t:
        hit = t if t in g.nodes else g.alias.get(t)
        return [hit] if hit in g.nodes else nearest(g, t.partition(":")[2])
    exact = [f"{k}:{t}" for k in ("mod", "spec", "job", "dec", "area") if f"{k}:{t}" in g.nodes]
    files = [f"file:{f}" for f in g.by_name.get(t.rsplit("/", 1)[-1], ()) if f == t or f.endswith("/" + t)]
    if whole := [f for f in files if f == f"file:{t}"]:
        files = whole
    exact += files if len(files) == 1 or not exact else []
    if not exact:
        exact = [i for i in (g.alias.get(f"spec:{t}"), g.alias.get(f"file:{t}")) if i in g.nodes][:1]
    return exact or nearest(g, t)


def nearest(g, words, most=10):
    """The nodes that hold every one of the words, in their id first."""
    ws, hits = [w for w in re.split(r"[\s/:._-]+", words.lower()) if w], []
    for nid, n in g.nodes.items() if ws else ():
        if n["kind"] != "q" and all(w in f"{nid} {n['l0']}".lower() for w in ws):
            hits.append((-sum(w in nid.lower() for w in ws), len(nid), nid))
    return [nid for *_, nid in sorted(hits)[:most]]


def damp(g, nid):
    links = len(g.near.get(nid, ()))
    return 1 / (1 + math.log(links)) if links > 1 and nid.split(":", 1)[0] in DAMPED else 1.0


def flow(g, seed, depth=2, role=None, kinds=()):
    """A flow from the topic over its links, each step split among them -> ([(id, score)] in order, {id: (from, link, how)})."""
    more, wall = ROLES.get(role, {}), set(g.nodes[seed].get("not", ()))
    wall |= {o for w in list(wall) if w.startswith("mod:") for o in g.linked(w, "has")}
    score, via, best, front, met = {seed: 1.0}, {}, {}, [seed], {seed}
    for _ in range(depth):
        after = []
        for n in front:
            near = g.near.get(n, ())
            split = DECAY * score[n] / math.sqrt(len(near)) if near else 0.0
            for o, kind, reads, weight, how in near if split >= LEAST * DECAY else ():
                got = split * weight * more.get(kind, 1.0) * damp(g, o)
                if o in wall or o == seed or kinds and kind not in kinds or got < LEAST:
                    continue
                score[o] = score.get(o, 0.0) + got
                if got > best.get(o, 0.0):
                    best[o], via[o] = got, (n, reads, how)
                if o not in met:
                    met.add(o)
                    after.append(o)
        front = after
    return sorted(((n, s) for n, s in score.items() if n != seed), key=lambda x: (-x[1], x[0])), via


def best(g, seed, a):
    """([(id, score)] to show, in order; how many there are; {id: (from, link, how)})"""
    ranked, via = flow(g, seed, a.depth, a.role, a.types)
    direct = collections.defaultdict(dict)
    for o, _, reads, _, how in g.near.get(seed, ()) if seed.startswith("file:") and not a.types else ():
        if reads in KEPT:
            direct[reads][o] = (seed, reads, how)
    score = dict(ranked)
    ranked += [(o, 0.0) for o in sorted({o for of in direct.values() for o in of} - score.keys())]  # too weak for the flow
    turns = itertools.zip_longest(*([o for o, _ in ranked if o in direct[reads]] for reads in KEPT))  # one of each in turn
    keep = list(dict.fromkeys(o for turn in turns for o in turn if o))[:a.n // 3]
    for o in keep:
        via[o] = next(direct[reads][o] for reads in KEPT if o in direct[reads])
    show = {*keep, *[o for o, _ in ranked if o not in keep][:a.n - len(keep)]}
    return [x for x in ranked if x[0] in show], len(ranked), via


def files(g, topic, role=None):
    return [g.nodes[n]["path"] for n, _ in flow(g, topic, 2, role)[0] if n.startswith("file:")]


def short(g, nid):
    return f"{g.nodes[nid]['kind']} {nid.partition(':')[2]}"


def told(g, nid, most=90):
    n = g.nodes[nid]
    return " · ".join(filter(None, (short(g, nid), n["l0"][:most], n["status"][:40] if n["kind"] in ("spec", "job", "feat") else "")))


def where(g, nid, root, words):
    """Where to read a node: a path, with the lines that fit the topic."""
    n = g.nodes[nid]
    if n["kind"] in ("file", "test"):
        return n["path"] + lines.ranges(lines.read(root, n["path"]), n["path"], words)
    if n["kind"] == "spec" and n["path"]:
        keep = [(a, b) for title, a, b in lines.sections(lines.read(root, n["path"]))
                if title.lower().startswith(("what must be true", "how to build"))]
        return n["path"] + (":" + ", ".join(f"{a}-{b}" for a, b in keep) if keep else "")
    return f"{n['path']}:{n['line']}" if n.get("line") and n["path"] else n["path"] or ""


def facts(g, nid, root):
    """What `--more` adds: a spec's rules, a file's names, a decision's text, who is in a module."""
    n, text = g.nodes[nid], lines.read(root, g.nodes[nid]["path"])
    if n["kind"] in ("spec", "job"):
        yield from (f"try: {t[:160]}" for t in re.findall(r"^\W*Try[^:\n]{0,30}:\W*(.+)$", text, re.M)[:1])
        part = re.search(r"^## What must be true.*?$(.*?)(?=^## |\Z)", text, re.M | re.S | re.I)
        yield from (f"rule {i}: {r[:140]}" for i, r in enumerate(re.findall(r"^\s*\d+\.\s+\*\*(.+?)\*\*", part[1] if part else "", re.M)[:12], 1))
        yield from (f"{n['path']}:{a}-{b} {title}" for title, a, b in lines.sections(text)[:15])
    elif n["kind"] in ("file", "test"):
        names = [f"{name} {a}-{b}" for name, a, b in lines.symbols(n["path"], text) if "." not in name]
        yield ", ".join(names[:15]) + (f" +{len(names) - 15}" if len(names) > 15 else "")
    elif n["kind"] == "dec":
        yield " | ".join(c.strip() for c in text.splitlines()[n["line"] - 1].strip("| ").split("|")[1:])[:600]
    elif n["kind"] in ("mod", "feat", "area"):
        got = [o for reads in ("has", "has-batch", "maps") for o in g.linked(nid, reads)]
        yield f"{len(got)} members: " + ", ".join(short(g, o) for o in got[:8])


def answer(g, seed, root, a, shown):
    """-> (lines, {id: the place they name}). `shown`: {id: the place told in this chat before}; if it is still there, its name alone."""
    top, count, via = best(g, seed, a)
    words, n = lines.words(g, seed, root), g.nodes[seed]
    out = [told(g, seed, 160)]
    out += [f"  read {p}" for p in [where(g, seed, root, words), *n.get("reads", ())] if p]
    out += [f"  not {', '.join(n['not'])}"] if n.get("not") else []
    out += [f"  {x}" for x in facts(g, seed, root) if x] if a.more else []
    if seed.startswith(("area:", "mod:")) and (not top or top[0][1] < WEAK):
        out.append(f"  what is in it: kit relate list {seed.partition(':')[2]}")
    now, old = {}, set()
    for nid, score in top:
        step, reads, how = via[nid]
        at = now[nid] = where(g, nid, root, words)
        old |= {nid} if not a.more and shown.get(nid) == at else set()
        name = short(g, nid) if nid in old else at if nid.startswith("file:") else told(g, nid)
        at = "" if nid.startswith("file:") or nid in old else at
        out.append(f"{name}{' · ' + at if at else ''} · {reads}{how}" + (f" {short(g, step)}" if step != seed else "") + (f" · {score:.3f}" if a.why else ""))
        out += [f"    {x}" for x in facts(g, nid, root) if x] if a.more else []
    out += [f"{len(old)} by name alone: told in this chat, unchanged (--more tells all again)"] if old else []
    none = [what for what, reads in (("test", "tested-by"), ("file that imports it", "imported-by")) if n["kind"] == "file" and not g.linked(seed, reads)]
    out += [f"no {' and no '.join(none)} found: one that starts it by its path is not seen"] if none else []
    unread = [p for p in g.about.get("unread", ()) if seed.endswith(".py") or f"file:{p}" in {seed, *now}]
    out += [f"not known: what {', '.join(unread[:3])}{f' +{len(unread) - 3}' * (len(unread) > 3)} imports, it is no Python that can be parsed here"] if unread else []
    if not top:
        out.append("nothing else belongs to it")
    elif count > len(top):
        out.append(f"{count - len(top)} more: -n {count}")
    return out, now


def path(g, a, b, hops=4):
    """The strongest way between two -> (score, [ids], [links]) or None."""
    best, front = {a: (1.0, [a], [])}, [a]
    for _ in range(hops):
        after = []
        for n in front:
            score, ids, links = best[n]
            for o, _, reads, weight, how in g.near.get(n, ()):
                got = DECAY * score / math.sqrt(len(g.near[n])) * weight * damp(g, o)
                if got > best.get(o, (0.0,))[0]:
                    best[o] = got, ids + [o], links + [reads + how]
                    after.append(o)
        front = after
    return best.get(b)


def impact(g, nid, most):
    """What names it or needs it, by kind of link."""
    got = collections.defaultdict(list)
    for o, kind, reads, *_ in g.near.get(nid, ()):
        if reads != kind or kind in ("tested-by", "co-changes", "same-files-as", "shares-ui", "conflicts", "learned"):
            got[reads].append(short(g, o))
    out = [told(g, nid, 120)]
    for reads, names in sorted(got.items(), key=lambda x: (-len(x[1]), x[0])):
        out.append(f"  {reads} ({len(names)}): {', '.join(sorted(names)[:most])}" + (f" +{len(names) - most}" if len(names) > most else ""))
    return out if got else [*out, "  nothing needs it"]


def folder(g, topic):
    """The one folder with code that a topic names."""
    t = topic.strip().replace("\\", "/").strip("/")
    hits = {f"/{f}"[1:f"/{f}".index(f"/{t}/") + len(t) + 1] for f in g.files if f"/{t}/" in f"/{f}"} if t else set()
    return hits.pop() if len(hits) == 1 else None


def inside(g, topic, root, kind, group, names):
    """Everything in an area, a module or a folder, nothing cut; None: the topic is none of them."""
    got = resolve(g, topic)
    if len(got) == 1 and got[0].startswith(("area:", "mod:")):
        ids, title = g.linked(got[0], "maps" if got[0].startswith("area:") else "has"), short(g, got[0])
    elif at := folder(g, topic):
        ids, title = [f"file:{f}" for f in sorted(g.files) if f.startswith(at + "/")], f"folder {at}"
    else:
        return None
    groups = collections.defaultdict(list)
    for nid in ids:
        n = g.nodes[nid]
        home = f"{posixpath.dirname(n['path'] or '')}/" if nid.startswith("file:") else next(iter(g.linked(nid, "part-of")), "no module")
        if kind == "symbol":
            rows = [f"{n['path']}:{a}-{b} {name}" for name, a, b in lines.symbols(n["path"], lines.read(root, n["path"]))] if n["kind"] == "file" else []
        else:
            rows = [(n["path"] if nid.startswith("file:") else short(g, nid)) + (f" · {n['l0'][:100]}" if n["l0"] and not names else "")]
        groups[home if group else ""] += rows if kind in (None, "symbol", n["kind"]) else []
    out = [f"{title}: {sum(map(len, groups.values()))}"]
    for home, rows in sorted(groups.items()):
        out += [f"{home} ({len(rows)})"] * bool(home and rows) + ["  " + (r.removeprefix(home) if home else r) for r in rows]
    return out
