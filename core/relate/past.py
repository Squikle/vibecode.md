"""What the code and git's history say belongs together: imports, tests, what a job changed, what changes together. A file's
imports and a commit's files never change, so each is read once and kept by its hash (`store.py`)."""
import ast
import collections
import itertools
import math
import posixpath
import re

import common
from branch import records

CODE = {".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".py", ".css", ".html", ".sh", ".ps1", ".sql"}
SCRIPT = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs")
SKIP = {"node_modules", "dist", "build", "__pycache__", ".venv", "venv", ".work", "test-results", "playwright-report", "coverage"}
IMPORT = re.compile(r"""(?:\bfrom\s*|\bimport\s*\(\s*|\brequire\s*\(\s*|^\s*import\s+)['"](\.[^'"\n]+)['"]""", re.M)
JOB = re.compile(r"Merge (?:branch )?'?([\w.-]+(?:, [\w.-]+)*)'?(?::|\s+into\b|\s*$)")  # what a merge brought
FULL = 15  # files of a merge: with more of them each says less, by sqrt(15 / files)
WHOLE = 150  # files: such a commit put a tree back or moved everything; it says nothing about one job
CO_MOST, CO_TIMES, CO_SHARE = 25, 3, 0.5  # files changed together in 3 commits, and in half of the rarer one's
RECENT = 1500  # commits that count for what changes together


def is_code(path):
    return posixpath.splitext(path)[1] in CODE and not SKIP & set(path.split("/")[:-1])


def is_test(path):
    name = path.rsplit("/", 1)[-1]
    return ".test." in name or ".spec." in name or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def imports(path, text):
    """What a file's text asks for, before it is known which files there are: ["./a"] or [[dots, module, names]]. None: it is
    Python that cannot be parsed, so nobody knows."""
    if path.endswith(SCRIPT):
        return IMPORT.findall(text)
    if not path.endswith(".py"):
        return []
    try:
        todo, out = list(ast.parse(text).body), []
    except (SyntaxError, ValueError):
        return None
    while todo:  # statements only: an import stands in the body of a module, class, function, if or try
        node = todo.pop()
        if isinstance(node, ast.Import):
            out += [[0, a.name, []] for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            out.append([node.level, node.module or "", [a.name for a in node.names]])
        for part in ("body", "orelse", "finalbody", "handlers"):
            todo += getattr(node, part, None) or []
    return out


def link_code(graph, asked):
    """`asked`: path -> `imports` of it."""
    dotted = collections.defaultdict(set)
    for p in asked:
        if p.endswith(".py"):
            parts = p[:-3].removesuffix("/__init__").split("/")
            for k in range(len(parts)):
                dotted[".".join(parts[k:])].add(p)

    def python(src, dots, module, names):
        if not dots:
            for name in [module, *(f"{module}.{n}" for n in names)]:
                if len(dotted.get(name, ())) == 1:
                    yield from dotted[name]
            return
        base = posixpath.dirname(src)
        for _ in range(dots - 1):
            base = posixpath.dirname(base)
        base = posixpath.join(base, *filter(None, module.split(".")))
        yield from (c for b in [base, *(posixpath.join(base, n) for n in names)] for c in (b + ".py", b + "/__init__.py"))

    def script(src, name):
        base = posixpath.normpath(posixpath.join(posixpath.dirname(src), name))
        stem = re.sub(r"\.(js|jsx|mjs|cjs)$", "", base)
        tries = [base, *(stem + e for e in (*SCRIPT, ".d.ts")), *(base + "/index" + e for e in SCRIPT)]
        return [c for c in tries if c in graph.files][:1]

    for p, wants in asked.items():
        for want in wants:
            for to in python(p, *want) if isinstance(want, list) else script(p, want):
                if to in graph.files and is_test(p) and not is_test(to):
                    graph.edge(f"file:{to}", "tested-by", f"file:{p}", p)
                elif to in graph.files:
                    graph.edge(f"file:{p}", "imports", f"file:{to}", p)
        if is_test(p):  # and by its name
            stem = re.sub(r"\.(perf\.test|test|spec)\.", ".", p.rsplit("/", 1)[-1]).removeprefix("test_").replace("_test.py", ".py")
            beside = posixpath.join(posixpath.dirname(p), stem)
            hits = [beside] if beside in graph.files else [h for h in graph.by_name.get(stem, ()) if not is_test(h)]
            if len(hits) == 1:
                graph.edge(f"file:{hits[0]}", "tested-by", f"file:{p}", "by name")


def commits(git, rev, kept):
    """The first-parent history of `rev`, newest first: {sha, at, merge, title, files: [[letter, path, old path]]}. `kept`
    holds what was read before."""
    chain = [line.split() for line in git("rev-list", "--first-parent", "--parents", rev).splitlines()]
    name = {sha: sha if parents else f"{sha} first" for sha, *parents in chain}  # a clone cut short: read anew once it has parents
    held = kept.many("commit", name.values())
    known = {sha: held[key] for sha, key in name.items() if key in held}
    if new := [sha for sha, *_ in chain if sha not in known]:
        out, cur = git("log", "--no-walk=unsorted", "--stdin", "--diff-merges=first-parent", "--name-status", "-M",
                       "--format=%x01%H %ct %s", stdin="\n".join(new) + "\n"), None
        for line in out.splitlines():
            if line.startswith("\x01"):
                sha, at, title = line[1:].split(" ", 2)
                cur = known[sha] = {"sha": sha, "at": int(at), "title": title[:300], "files": []}
            elif line.strip() and cur:
                letter, *paths = line.split("\t")
                cur["files"].append([letter[0], paths[-1], paths[0] if len(paths) > 1 else ""])
        kept.keep("commit", {name[sha]: known[sha] for sha in new})
    came = landed()
    return [{**known[sha], "merge": len(parents) > 1 or sha in came, "job": came.get(sha)} for sha, *parents in chain]


def landed():
    """{commit: job}, from the kit's own records: the commit of a job says nothing of it."""
    every = ((path.parent.name, records.whole(path, "merged")) for path in common.work().glob("*/merged.json"))
    return {rec["merge"]: name for name, rec in every if rec}


def jobs(commit):
    if commit.get("job"):
        return [commit["job"]]
    m = JOB.match(commit["title"]) if commit["merge"] else None
    return m[1].split(", ") if m else []


def link_past(graph, past, merged, done):
    """Who built what, old names of files, and what changes together. `merged`: sha[:7] -> ids by the merge log; `done`: the
    folder of finished specs. Returns {file: how many merges changed it}."""
    seen, pairs, often, renamed = collections.Counter(), collections.Counter(), collections.Counter(), {}
    for i, c in enumerate(past):
        files = sorted({f"file:{p}" for letter, p, _ in c["files"] if letter != "D" and p in graph.files})
        for letter, new, old in c["files"]:
            if old and old != new:
                renamed.setdefault(old, renamed.get(new, new))
        built = {f"spec:{p[len(done):-3]}" for letter, p, _ in c["files"] if letter in "RA" and p.startswith(done) and p.endswith(".md")}
        if len(c["files"]) <= WHOLE:
            impl = set(files)
            if built and not c["merge"] and i + 1 < len(past) and past[i + 1]["merge"] and len(past[i + 1]["files"]) <= WHOLE:
                impl |= {f"file:{p}" for letter, p, _ in past[i + 1]["files"] if letter != "D" and p in graph.files}
            for name in jobs(c):  # a job without a spec or a row is a node of its own
                nid = graph.ref(name) if (graph.ref(name) or "").startswith(("spec:", "job:")) else None
                if not nid and name not in ("main", "master") and files:
                    nid = f"job:{name}"
                    graph.node(nid, "job", c["title"].partition(": ")[2], status="merged")
                built |= {nid} if nid else set()
            weight = 0.9 * min(1.0, math.sqrt(FULL / max(1, len(impl))))
            for sid in sorted(built | set(merged.get(c["sha"][:7], ()))):
                for f in sorted(impl):
                    graph.edge(sid, "implemented-in", f, c["sha"][:8], weight=weight)
        if i < RECENT and c["merge"]:
            often.update(files)
        if i < RECENT and 2 <= len(files) <= CO_MOST:
            seen.update(files)
            pairs.update(itertools.combinations(files, 2))
    for old, new in renamed.items():
        if new in graph.files and old not in graph.files:
            graph.alias.setdefault(f"file:{old}", f"file:{new}")
    for (a, b), n in pairs.items():
        if n >= CO_TIMES and n / min(seen[a], seen[b]) >= CO_SHARE:
            graph.edge(a, "co-changes", b, f"{n} commits", "*")
    return often
