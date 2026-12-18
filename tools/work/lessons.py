"""The project's lessons, read at the act they govern: a lesson read only at a session's start was broken the same day,
so each one names its acts and the tool of that act prints it (`roles.py may <role>` before a spawn, `integrate.py`
before a merge); the spawn gate's `lessons` rule refuses a coordinator's spawn whose prompt does not name them.

python3 -I -X utf8 tools/work/lessons.py for <act>[:<role>]
    the lessons of that act, each with its id, then one line `Lessons: <ids>` (`none` when none). A coordinator's
    spawn or follow-up carries that line of `for spawn:<role>` (the `lessons` gate rule).
python3 -I -X utf8 tools/work/lessons.py add "<rule>" --act <act>[:<role>] [--act ...] [--guard "<guard>"]
    [--from "<who, when, their words>"]
    files it in docs/LESSONS.md under the next id `L<n>` (the highest read just before it is taken): the one way a
    lesson is filed (`flow.py note LESSON` refuses and points here)
python3 -I -X utf8 tools/work/lessons.py decline "<the candidate's text>" "<why>"
    a LESSON line or a `lesson candidate:` you do not file, kept under `## Declined`: `check` counts it settled
python3 -I -X utf8 tools/work/lessons.py check
    exit 1 with a line each: a tag with no act of ACTS, a LESSON line of `.work/coordinator-log.md` or a
    `lesson candidate:` of a report (`.work/*/report*.md`, the last RECENT_DAYS days) docs/LESSONS.md does not hold

Acts (ACTS): `spawn` (a fresh spawn or a follow-up: its brief, role, model), `merge`, `answer` (a reply to the owner),
`plan` (an order, a row, a routed ask), `pace` (how many run at once, a wait, a usage limit). A tag is a bracket at
the start of a lesson: its acts, each optionally for one role, `[spawn:designer merge]`.

The lessons and their ids:
- `docs/LESSONS.md`, the project's (`state`: an upgrade never opens it; searched, never a start read, so it has no
  cap): a heading `## L<n>. [<tags>] <rule>` and its lines (`- Guard: ...`, `- From: ...`); id `L<n>`.
- `docs/workflow/<x>-mistakes.md`, the kit's start reads: a bullet `- [<tags>] ...` of `## Known mistakes`; id
  `<x>#<n>`, n its place among the bullets.
- the main tree's `.work/coordinator-now.md`: a bullet `- [<tags>] ...` of `## Rules`; id `now#<n>`.
An untagged bullet of the last two is no act's: it is read at the start, as before.
"""
import sys
if sys.version_info < (3, 10):
    print(f"needs Python 3.10 or later, found {sys.version.split()[0]}: run it with python3", file=sys.stderr)
    sys.exit(2)

import argparse
import pathlib
import re
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))  # isolated mode (-I) leaves it off
import role_data  # noqa: E402  (main_work)

ROOT = HERE.parents[1]
REGISTER = "docs/LESSONS.md"
ACTS = ("spawn", "merge", "answer", "plan", "pace")
RECENT_DAYS = 14  # a report's `lesson candidate:` older than this is no longer counted unfiled
FILED_CHARS = 60  # a LESSON line or a candidate is filed when its first this many letters are in docs/LESSONS.md
SHORT = 80  # characters of a lesson's text in a gate refusal
HEAD = re.compile(r"^## (L\d+)\.[ \t]*(?:\[([^\]\r\n]*)\](?!\())?[ \t]*(.*?)\s*$")
BULLET = re.compile(r"^- (?:\[([^\]\r\n]*)\](?!\()[ \t]*)?(.*?)\s*$")
TOKEN = re.compile(r"([a-z]+)(?::([a-z][a-z-]*|\*))?")
NAMED = re.compile(r"(?m)^[ \t]*Lessons:[ \t]*(.*?)[ \t]*\r?$")
ID = re.compile(r"(?<![\w#])(?:L\d+|[a-z][a-z-]*#\d+)(?![\w#])")
LOGGED = re.compile(r"^(\d{4}-\d\d-\d\d \d\d:\d\d) LESSON[ \t]+(.*\S)")
CANDIDATE = re.compile(r"(?i)\blesson candidate:[ \t]*(.*\S)")
DECLINED = "## Declined"
SEED = ("# Lessons\n\nThe project's own lessons, each read at the act it governs (`tools/work/lessons.py`). Filed by "
        "`lessons.py add`, never by hand; searched, never a start read.\n")


def tags_of(raw):
    """(tags, bad) of a bracket's text: each token as (act, role or None); a token no act of ACTS names is bad."""
    tags, bad = [], []
    for tok in re.split(r"[\s,]+", (raw or "").strip()):
        m = TOKEN.fullmatch(tok)
        if m and m[1] in ACTS:
            tags.append((m[1], None if m[2] in (None, "*") else m[2]))
        elif tok:
            bad.append(tok)
    return tags, bad


def lesson(lid, raw, text, where):
    tags, bad = tags_of(raw)
    return {"id": lid, "tags": tags, "bad": bad if raw is not None else ["(no tag)"], "text": text, "where": where}


def lines_of(path):
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def register(root):
    """The lessons of docs/LESSONS.md: a heading each, its text the rule and its `Guard:` line."""
    rows, out = lines_of(pathlib.Path(root) / REGISTER), []
    for k, line in enumerate(rows):
        m = HEAD.match(line)
        if not m:
            continue
        body = []
        for nxt in rows[k + 1:]:
            if nxt.startswith("## "):
                break
            if re.match(r"^- Guard:", nxt):
                body.append(nxt[2:].strip())
        out.append(lesson(m[1], m[2], " ".join([m[3], *body]).strip(), f"{REGISTER}:{k + 1}"))
    return out


def bullets(path, section, prefix, where):
    """The tagged bullets of `## <section>` in `path`, id `<prefix>#<n>` (n its place among that section's bullets)."""
    out, n, inside = [], 0, False
    for k, line in enumerate(lines_of(path), 1):
        if line.startswith("## "):
            inside = line[3:].strip() == section
            continue
        if not inside or not line.startswith("- "):
            continue
        n += 1
        m = BULLET.match(line)
        if m and m[1] is not None:
            out.append(lesson(f"{prefix}#{n}", m[1], m[2], f"{where}:{k}"))
    return out


def lessons(root, work=None):
    """Every lesson: the register's, each `docs/workflow/*-mistakes.md`'s tagged bullets, the checkpoint's."""
    root = pathlib.Path(root)
    work = pathlib.Path(work) if work else role_data.main_work(root)
    out = register(root)
    for p in sorted((root / "docs" / "workflow").glob("*-mistakes.md")):
        out += bullets(p, "Known mistakes", p.stem.removesuffix("-mistakes"), f"docs/workflow/{p.name}")
    return out + bullets(work / "coordinator-now.md", "Rules", "now", ".work/coordinator-now.md")


def of_act(root, act, role=None, work=None):
    """[(id, text)] of the lessons tagged for `act`; with `role`, a tag for another role is not its own."""
    return [(x["id"], x["text"]) for x in lessons(root, work)
            if any(a == act and (r is None or role is None or r == role) for a, r in x["tags"])]


def named(prompt):
    """The ids a prompt's `Lessons:` lines name."""
    return {i for m in NAMED.finditer(prompt or "") for i in ID.findall(m[1])}


def short(text):
    return text if len(text) <= SHORT else text[:SHORT - 3].rstrip() + "..."


def for_text(root, act, role=None, work=None):
    got = of_act(root, act, role, work)
    head = f"lessons for {act}{':' + role if role else ''}: " + (f"{len(got)}, apply each" if got else "none")
    return "\n".join([head, *(f"- {i}: {t}" for i, t in got), f"Lessons: {', '.join(i for i, _t in got) or 'none'}"])


def r_lessons(reg, c, facts, seen):
    """The coordinator's spawn or follow-up names each lesson of `for spawn:<its role>` on a line `Lessons: <ids>`, so
    each one is read at the spawn it governs; the refusal quotes the ones it lacks. A child's spawn passes."""
    from role_gate import by_coordinator, role_of_call  # the gate imports this module, so at call time
    if not by_coordinator(c, facts):
        return None
    role = role_of_call(c, facts)
    want = facts.lessons("spawn", role)
    if not want:
        return None
    have = named(c["prompt"])
    seen["lessons"] = [[i for i, _t in want], sorted(have)]
    miss = [(i, t) for i, t in want if i not in have]
    if not miss:
        return None
    return (f"the prompt names {len(want) - len(miss)} of the {len(want)} lessons of a {role} spawn; missing: "
            + "; ".join(f'{i} "{short(t)}"' for i, t in miss),
            f"apply each to the brief, then a line `Lessons: {', '.join(i for i, _t in want)}` "
            f"(`roles.py may {role}` prints them)")


def j_lessons(agent, kind, f):
    return bool(set(f["lessons"][0]) - set(f["lessons"][1])) if "lessons" in f else None


def norm(text):
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def add(root, rule, acts, guard=None, source=None, now=None):
    """Files a lesson under the next id; returns its id. Raises ValueError on an act ACTS lacks or an empty rule."""
    tags, bad = tags_of(" ".join(acts))
    if bad or not tags:
        raise ValueError(f"an act is one of {', '.join(ACTS)}, optionally `:<role>` (got {' '.join(bad) or 'none'})")
    rule = " ".join((rule or "").split())
    if not rule or rule.startswith("<"):
        raise ValueError("the rule is the lesson's own words")
    p = pathlib.Path(root) / REGISTER
    text = p.read_text(encoding="utf-8") if p.is_file() else SEED
    n = 1 + max((int(m[1]) for m in re.finditer(r"(?m)^## L(\d+)\.", text)), default=0)
    stamp = time.strftime("%Y-%m-%d %H:%M", time.localtime(now))
    block = [f"## L{n}. [{' '.join(acts)}] {rule}", *([f"- Guard: {guard}"] if guard else []),
             *([f"- From: {source}"] if source else []), f"- Filed: {stamp}"]
    head, mark, tail = text.partition(DECLINED)
    text = head.rstrip("\n") + "\n\n" + "\n".join(block) + "\n" + (f"\n{mark}{tail}" if mark else "")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8", newline="\n")
    return f"L{n}"


def decline(root, what, why):
    p = pathlib.Path(root) / REGISTER
    text = p.read_text(encoding="utf-8") if p.is_file() else SEED
    if DECLINED not in text:
        text = text.rstrip("\n") + f"\n\n{DECLINED}\n"
    text = text.rstrip("\n") + f"\n- {' '.join(what.split())} (declined: {' '.join(why.split())})\n"
    p.write_text(text, encoding="utf-8", newline="\n")


def unfiled(root, work, now):
    """[(where, text, from)] of the LESSON lines and recent report candidates docs/LESSONS.md does not hold."""
    held = norm("\n".join(lines_of(pathlib.Path(root) / REGISTER)))
    filed = lambda t: norm(t)[:FILED_CHARS] in held  # noqa: E731
    out = []
    for k, line in enumerate(lines_of(work / "coordinator-log.md"), 1):
        if (m := LOGGED.match(line)) and not filed(m[2]):
            out.append((f".work/coordinator-log.md:{k}", m[2], f"log {m[1]}: {m[2]}"))
    for p in sorted(work.glob("*/report*.md")):
        try:
            if now - p.stat().st_mtime > RECENT_DAYS * 86400:
                continue
        except OSError:
            continue
        where = p.relative_to(work).as_posix()
        for k, line in enumerate(lines_of(p), 1):
            if (m := CANDIDATE.search(line)) and "<" not in m[1][:2] and not filed(m[1]):
                out.append((f".work/{where}:{k}", m[1], f"{where.split('/')[0]} report: {m[1]}"))
    return out


def problems(root, work=None, now=None):
    root, now = pathlib.Path(root), time.time() if now is None else now
    work = pathlib.Path(work) if work else role_data.main_work(root)
    out = [f"{x['where']}: {x['id']} has {' '.join(x['bad'])}: no act of {', '.join(ACTS)} (a tag: "
           "`[spawn:designer merge]`)" for x in lessons(root, work) if x["bad"]]
    out += [f"{where}: not filed: {short(text)}\n  lessons.py add \"<the rule>\" --act <act> --from \"{source}\""
            f" (or `lessons.py decline \"{short(text)}\" \"<why>\"`)" for where, text, source in unfiled(root, work, now)]
    return out


def watch(root, work, now):
    """coord-watch's counted line: the lessons `check` would name."""
    n = len(problems(root, work, now))
    return [f"WATCH[lessons-unfiled]: {n} lessons unfiled or untagged: `lessons.py check` names each and its "
            "add line"] if n else []


def main(argv=None):
    ap = argparse.ArgumentParser(prog="lessons.py", description="The project's lessons, read at the act they govern.")
    sub = ap.add_subparsers(dest="verb", required=True)
    f = sub.add_parser("for", help="the lessons of an act, then the `Lessons:` line")
    f.add_argument("act", help=f"one of {', '.join(ACTS)}, optionally `:<role>`")
    a = sub.add_parser("add", help="file a lesson in docs/LESSONS.md")
    a.add_argument("rule")
    a.add_argument("--act", action="append", required=True)
    a.add_argument("--guard")
    a.add_argument("--from", dest="source")
    d = sub.add_parser("decline", help="settle a candidate you do not file")
    d.add_argument("what")
    d.add_argument("why")
    sub.add_parser("check", help="exit 1 on an untagged or unfiled lesson")
    args = ap.parse_args(argv)
    if args.verb == "for":
        act, _c, role = args.act.partition(":")
        if act not in ACTS:
            print(f"lessons: an act is one of {', '.join(ACTS)}", file=sys.stderr)
            return 2
        print(for_text(ROOT, act, role or None))
        return 0
    if args.verb == "add":
        try:
            lid = add(ROOT, args.rule, args.act, args.guard, args.source)
        except ValueError as e:
            print(f"lessons: {e}", file=sys.stderr)
            return 2
        print(f"lessons: {lid} filed in {REGISTER} [{' '.join(args.act)}]")
        return 0
    if args.verb == "decline":
        decline(ROOT, args.what, args.why)
        print(f"lessons: declined, kept under `{DECLINED}` in {REGISTER}")
        return 0
    bad = problems(ROOT)
    print("\n".join(bad) if bad else "lessons: every lesson tagged and filed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
