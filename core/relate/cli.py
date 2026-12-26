"""`kit relate`: what belongs to what in this project, and where to read it. Read from docs, code and git; it asks no model."""
import argparse
import json
import os
import re
import sys
from pathlib import Path

import common
from relate import answer, check, learn, lines, past, sources, store

HELP = """kit relate <topic>: what belongs to it, the closest first, each with where to read it.

  <topic>: a job or spec, a path or its end, a module, an area, a decision's number, or words
  --role <r>   what that role needs first: architect, builder, designer, librarian, plan-review, product, reviewer
  -n <count>   lines (15)          --more  facts: rules, names, text      --why   how strong each is
  --depth 1-3  steps away (2)      --types <link,..>  only these links    --json  for a program

kit relate list <area, module or folder> [--kind file|test|spec|symbol] [--group] [--names]   all that is in it
kit relate impact <topic>            what needs it or names it
kit relate path <a> <b>              how two belong together
kit relate near "<words>"            names that fit
kit relate miss <topic> <found> [--why ".."]   it lacked this; one merge that changed both makes it a link
kit relate check [--all]             faults, and the questions of kmap/golden.md; exit 1 on a fault
kit relate check --last <count>      how much of the last merges it had named before, for who changes the map
kit relate learn <commit> [--batch <id>]       after a merge: how much of it the map had named before
kit relate review [--undo <pair> [--why ".."]] what it learned by itself and what it put off; take one back
kit relate export <folder> [--rev <commit>]    notes for the vault
kit relate stats | build             numbers | anew

At the end of a line: ! written by hand, * counted, ~ learned."""
HOW = "kit relate <topic>, or kit relate --help"
SHOWN, NAMES = 15, 12
TODAY = "The docs were read as they are today: this project's git has no older ones. What was written into them since that commit counts as if it stood there then."
OPTIONS = {"list": ("--kind", "--group", "--names"), "path": (), "impact": ("-n",), "near": (), "miss": ("--why",), "check": ("--all", "--last"),
           "learn": ("--batch",), "review": ("--undo", "--why", "-n"), "stats": (), "build": (), "export": ("--rev",)}
WANTS = {"list": 1, "path": 2, "impact": 1, "near": 1, "miss": 2, "check": 0, "learn": 1, "review": 0, "stats": 0, "build": 0, "export": 1}
FLAGS = ("--group", "--names", "--all", "--more", "--json")


class Args(argparse.ArgumentParser):
    def error(self, message):
        common.refuse(message, HOW, 2)


def options(command):
    args = Args(prog="kit relate", add_help=False, allow_abbrev=False)
    if WANTS.get(command, 1):
        args.add_argument("words", nargs=WANTS.get(command, "+"))
    known = OPTIONS.get(command, ("-n", "--more", "--why", "--json", "--role", "--types", "--depth"))
    for name in known:
        if name in FLAGS or name == "--why" and command not in ("miss", "review"):
            args.add_argument(name, action="store_true")
        elif name in ("-n", "--depth", "--last"):
            args.add_argument(name, type=int, default={"--depth": 2, "--last": 0}.get(name, SHOWN))
        else:
            args.add_argument(name, default="", choices={"--kind": ("file", "test", "spec", "symbol"), "--role": (*answer.ROLES, "")}.get(name))
    return args


def one(g, topic):
    got = answer.resolve(g, topic)
    if len(got) != 1:
        common.refuse(f"{topic!r} could be " + ", ".join(got) if got else f"nothing here is called {topic!r}",
                      "ask with one of these" if got else 'kit relate near "<one word of it>", or kit find "<words>"')
    return got[0]


def add_job(g, name, only=("brief.md", "report.md")):
    """A job's own texts: read when it is asked for, as they change every minute."""
    here = common.work() / name
    if len(only) > 1:  # and the newest review: 10 comes after 9
        found = [int(m[1]) for p in here.glob("review-*.md") if (m := re.fullmatch(r"review-(\d+)\.md", p.name))]
        only += (f"review-{max(found)}.md",) if found else ()
    texts = {f: (here / f).read_text(encoding="utf-8", errors="replace") for f in only if (here / f).is_file()} if re.fullmatch(r"[\w-]+", name) else {}
    if texts and not name.isdigit() and not f"mod:{name}" in g.nodes:
        sources.job(g, name, texts, g.about["docs"])


def main(argv):
    rest = argv[1:]
    if not rest or rest[0] in ("-h", "--help"):
        print(HELP)
        return 0 if rest else 2
    command = rest[0] if rest[0] in WANTS else None
    a, root = options(command).parse_args(rest[1:] if command else rest), common.root()
    if common.place() and root == common.home():  # it holds the docs; the code they speak of is the project's
        root = common.project()
    if getattr(a, "n", 1) < 1 or getattr(a, "depth", 1) not in (1, 2, 3):
        common.refuse("-n takes 1 or more, --depth 1 to 3", HOW, 2)
    if command == "learn" or getattr(a, "last", 0):
        said = _learn(root, a)
    else:
        if getattr(a, "rev", ""):
            sha = store.git_at(root)("rev-parse", "--verify", "-q", a.rev + "^{commit}").strip()
            g = store.graph_at(root, sha or common.refuse(f"no commit {a.rev!r}", "name one that git knows", 2), store.Kept(store.place()))
        else:
            g = store.graph(root, force=command == "build")
        said = COMMANDS[command](g, root, a)
    for line in [said] if isinstance(said, str) else said:
        print(line)
    if (command == "learn" or getattr(a, "last", 0) or getattr(a, "rev", "")) and store.docs_folder(root)[1]:
        print(TODAY)
    return int(command == "check" and not a.last and bool(g.about["faults"]))


def _topic(g, root, a):
    topic = " ".join(a.words)
    add_job(g, topic.removeprefix("job:").removeprefix("spec:"))
    if len(answer.resolve(g, topic)) != 1 and answer.folder(g, topic):
        common.refuse(f"{topic!r} is a folder", f"kit relate list {topic}")
    seed, a.types = one(g, topic), [t for t in a.types.split(",") if t]
    if a.json:
        top, _, via = answer.best(g, seed, a)
        return json.dumps({"id": seed, **g.nodes[seed], "belongs": [{"id": n, "score": round(s, 3), "path": g.nodes[n]["path"],
                                                                     "from": via[n][0], "link": via[n][1]} for n, s in top]})
    chat, kept = os.environ.get("OPENCODE_SESSION_ID", ""), store.Kept(store.place())
    seen = kept.many("seen", [chat]).get(chat) if chat else None
    seen = seen or {"asked": {}, "shown": {}}
    out, shown = answer.answer(g, seed, root, a, seen["shown"])
    if chat:
        times = seen["asked"][seed] = seen["asked"].get(seed, 0) + 1
        kept.keep("seen", {chat: {"asked": seen["asked"], "shown": {**seen["shown"], **shown}}})
        if times >= 3:
            out.append(f"asked {times} times in this chat: read what it names, or tell it what is missing: kit relate miss {seed} <path>")
    return out


def _list(g, root, a):
    return answer.inside(g, a.words[0], root, a.kind or None, a.group, a.names) or common.refuse(
        f"{a.words[0]!r} is no area, module or folder", "kit relate <topic> for one thing")


def _path(g, root, a):
    if not (got := answer.path(g, *(one(g, w) for w in a.words))):
        return "they do not belong together"
    score, ids, links = got
    return answer.short(g, ids[0]) + "".join(f" -{how}-> {answer.short(g, n)}" for how, n in zip(links, ids[1:])) + (
        " (weak: probably no relation)" if score < answer.WEAK else "")


def _miss(g, root, a):
    topic, found = one(g, a.words[0]), g.ref(a.words[1]) or common.refuse(f"nothing here is called {a.words[1]!r}", "name a path or an id")
    learn.note(learn.place(), topic, found, os.environ.get("OPENCODE_SESSION_ID") or "no chat", a.why)
    return f"noted: {topic} and {found}. A merge that changed both makes it a link."


def _check(g, root, a):
    questions = f"{g.about['docs']}kmap/golden.md"
    red, look = check.faults(g, lines.read(root, questions), questions)
    g.about["faults"] = red
    return [*(f"FAULT {t}" for t in red), *(f"look  {t}" for t in look if a.all),
            f"{len(red)} faults, {len(look)} to look at{'' if a.all or not look else ' (--all)'}; {g.about.get('asked', 0)} golden questions"]


def _learn(root, a):
    """The map as it was at a merge's first parent, against what the merge changed. Of a job only the brief counts: a report
    already says what was changed. `--last`: the same for past merges, and the mean."""
    git, kept, last, rows = store.git_at(root), store.Kept(store.place()), getattr(a, "last", 0), []
    sha = git("rev-parse", "--verify", "-q", ("HEAD" if last else a.words[0]) + "^{commit}").strip()
    history = past.commits(git, sha, kept) if sha else []
    if len(history) < 2:
        common.refuse("there is no commit with a parent" + ("" if last else f" called {a.words[0]!r}"), "name a merge on main", 2)
    for commit, parent in list(zip(history, history[1:]))[:None if last else 1]:
        names = past.jobs(commit) if last else [a.batch] if a.batch else past.jobs(commit) or [commit["sha"][:8]]
        g = store.graph_at(root, parent["sha"], kept) if names else None
        for name in names:
            add_job(g, name, ("brief.md",))
            topic = next((t for t in (f"spec:{name}", f"job:{name}", g.alias.get(f"spec:{name}")) if t in g.nodes), None)
            rows.append(check.measure(g, topic, commit) if topic else {"why": "it had no spec, row or brief"})
            yield check.line(name, rows[-1])
            if not last:
                check.log(store.place().with_name("relate-recall.jsonl"), name, commit["sha"], rows[-1])
        if last and (sum("of" in r for r in rows) >= last or len(rows) >= 3 * last):  # many have no topic
            break
    if last:
        yield check.means(rows)


def _review(g, root, a):
    got = g.about["learned"]
    if not a.undo:
        return [x for title, rows in ((f"taken: {got['taken']}", got["last"]), (f"put off: {got['off_all']}", got["off"]))
                for x in (title, *(f"  {i} {x} and {y}: {why}" for i, x, y, why, _ in rows[:a.n]))]
    hits = [r for r in got["last"] + got["off"] if r[0].startswith(a.undo)] if len(a.undo) >= 6 else []
    if len(hits) != 1:
        common.refuse(f"{a.undo!r} names {len(hits)} pairs", "kit relate review shows them", 2)
    name = g.about["docs"] + learn.REVIEWED
    file = lines.at(root, name)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(learn.undo(lines.read(root, name), *hits[0][1:3], a.why).encode())
    return f"taken back for good: {hits[0][1]} and {hits[0][2]}. It stands in {name}: commit it."


COMMANDS = {
    None: _topic, "list": _list, "path": _path, "miss": _miss, "check": _check, "review": _review,
    "impact": lambda g, root, a: answer.impact(g, one(g, a.words[0]), a.n),
    "near": lambda g, root, a: [answer.told(g, n) for n in answer.nearest(g, a.words[0])] or "nothing fits",
    "stats": lambda g, root, a: check.stats(g),
    "build": lambda g, root, a: f"{len(g.nodes)} things, {len(g.edges)} links, {g.about['seconds']} s",
    "export": lambda g, root, a: check.export(g, Path(a.words[0]))}


if __name__ == "__main__":
    sys.exit(main(["relate", *sys.argv[1:]]))
