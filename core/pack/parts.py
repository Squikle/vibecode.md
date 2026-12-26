"""What stands in the pack beside the diffs, a function for each part: lines out. A part whose record is missing says so and stops
nothing."""
import contextlib
import re
from pathlib import Path

import common
from branch import books, ready, records, shared
from pack import change, reading

REPORT_CHARS = 4_000
SPEC_CHARS = 3_000
ROW_CHARS = 400


def cut(text, chars):
    return text if len(text) <= chars else text[:chars - 30].rstrip() + "\n... (cut)"


def report_of(folder):
    try:
        return common.read(folder / "report.md") or ""
    except (common.Refused, OSError, ValueError):
        return ""


# ---- the tests, from level.json and the report
def level(folder, head):
    """level.json of this very commit, or None."""
    rec = records.whole(folder / "level.json", "level")
    return rec if rec and rec["head"] == head else None


def says(report, test):
    """The report's line that names a test: whole, without its file, or by its last word."""
    lines = [x.strip() for x in report.splitlines()]
    for name in dict.fromkeys((test, test.split("::")[-1], re.split(r"::|\.", test)[-1])):
        if hit := next((x for x in lines if re.search(rf"(?<![\w.]){re.escape(name)}(?!\w)", x)), None):
            return cut(hit.lstrip("-* "), ROW_CHARS)
    return "the report says nothing of it"


def skipped(rec, report, again):
    """The tests that ran before and do not now, each with the report's word."""
    names = rec.get("tests_skipped") if rec else None
    if not isinstance(names, list):
        return [f"not known: {'level.json does not say it' if rec else f'there is no level of this commit; {again}'}"]
    return [f"- `{name}`: {says(report, str(name))}" for name in names] or ["none"]


def gone(rec, report, again):
    if not rec or not isinstance(rec.get("tests_gone"), list):
        return [f"- tests gone: not known: there is no level of this commit; {again}"]
    said = ready.removed(report)
    return [f"- test gone: `{name}`: {cut(said[name], ROW_CHARS) if name in said else says(report, name)}" for name in rec["tests_gone"]]


# ---- kit prove, the gate
def proved(folder, batch, head):
    from prove import cli as prove
    how = f"`kit prove {batch}`, then `kit pack {batch}`"
    try:
        rec = common.read(folder / "prove.json")
        if rec is None:
            return [f"not known: it did not run; {how}"]
        if rec["head"] != head:
            return [f"not known for this commit: it ran for {rec['head'][:8]}; {how}"]
        return [x if x.startswith("  ") else f"- {x}" for x in prove.said(batch, rec)]
    except records.UNREADABLE as e:
        return [f"not known: prove.json cannot be read ({type(e).__name__}); {how}"]


def gate(head):
    """The newest gate of this commit: its line, then each red with its reason."""
    h8, ci = head[:8], common.work() / "ci"
    found = [p for p in (ci / f"{h8}.json", ci / f"{h8}.only.json") if p.is_file()]
    if not found:
        return [f"no gate ran on {h8}: `kit gate run {h8}`"]
    path = max(found, key=lambda p: p.stat().st_mtime)
    try:
        rec = records.read(path)
        if str(rec.get("sha", head)) != head:
            return [f"no gate ran on {h8}: {path.name} is of another commit"]
        out = [str(rec.get("line") or f"GATE {h8} {rec['verdict']}"), f"({path.as_posix()})"]
        for part in rec.get("parts") or []:
            where = part["name"] + (f"/{part['machine']}" if part.get("machine") else "")
            if part.get("error"):
                out.append(f"  ERROR {where}: {cut(str(part['error']), 160)} (log {part.get('log', '?')})")
            for red in part.get("reds") or []:
                error = str(red.get("error") or "").strip().splitlines()
                out.append(f"  red {where} {' '.join(str(x) for x in (red.get('id', '?'), red.get('why', 'new'), red.get('alone')) if x)}{f': {cut(error[0], 120)}' if error else ''}")
        return out
    except records.UNREADABLE as e:
        return [f"{path.as_posix()} cannot be read: {e}"]


# ---- the report, the spec, the rows that name the batch
def report(text):
    """What changed and what to try; a report without those headings: its text after the title."""
    blocks = re.split(r"(?m)^(?=#{2,4} |\*\*[A-Z])", text)
    keep = [x.strip() for x in blocks if re.match(r"(#{2,4} |\*\*)(what|try)", x, re.I)]
    said = "\n\n".join(keep) if keep else "\n".join(text.strip().splitlines()[1:]).strip()
    return [cut(re.sub(r"(?m)^#{1,4} +(.*?)\s*$", r"**\1**", said), REPORT_CHARS) or "(none)"]  # its headings are none of the pack's


def docs():
    return str(common.settings()["docs_folder"]).strip("/")


def named(head, batch):
    """The files that the `Spec` cell of the batch's own row in the backlog names; a row that only waits for the batch is not its own."""
    heads = []
    for line in _doc(head, f"{docs()}/BACKLOG.md").splitlines():
        if not line.startswith("|"):
            heads = []
            continue
        cells = [x.strip() for x in re.split(r"(?<!\\)\|", line.strip())[1:]]
        low = [x.lower() for x in cells]
        if "batch" in low and "spec" in low:
            heads = low
        elif heads and len(cells) > max(heads.index("batch"), heads.index("spec")) and re.findall(r"`([^`]+)`", cells[heads.index("batch")])[:1] == [batch]:
            return [x.replace("\\", "/").removeprefix("./") for x in re.findall(r"[\w./\\-]+\.md\b", cells[heads.index("spec")])]
    return []


def spec(head, batch, brief):
    """(where, the rules): the spec of the batch's own name, else the one that its row names, as a link from the docs too; each also in
    `done/`. Without one the brief is what was asked."""
    names = named(head, batch)
    own = f"{docs()}/specs/{batch}.md"
    paths = [own, *(p for x in names for p in ([x] if x.startswith((f"{docs()}/", ".work/")) else [x, f"{docs()}/{x}"]))]
    paths = list(dict.fromkeys(p for x in paths for p in (x, re.sub(r"(?<!done)/([^/]+)$", r"/done/\1", x))))
    for path in paths:
        if text := _doc(head, path):
            m = re.search(r"(?ms)^(#{2,4}) [^\n]*What must be true[^\n]*\n(.*?)(?=^#{1,4} |\Z)", text)
            return path, [cut(m[2].strip(), SPEC_CHARS)] if m else ['(it has no "What must be true")']
    return "not found", [f"looked for: {', '.join(paths)}" + ("" if names else f"; no row of {docs()}/BACKLOG.md names one"),
                         f"what was asked is {brief.as_posix()}" if brief.is_file() else "(and no brief.md)"]


def _doc(head, path):
    """A text as the commit has it. `.work/` and the docs of a hidden folder, which no commit of the project holds, as they are now; a doc
    that is not there may be one of the project's own."""
    ours = next((x for x in (".work", docs()) if path.startswith(f"{x}/")), None)
    if ours and (ours == ".work" or not books.within(head)):
        at = (common.home() / path).resolve()
        with contextlib.suppress(OSError, ValueError):
            if (common.home() / ours).resolve() in at.parents:
                return at.read_text(encoding="utf-8")
    return change.text(head, path)


def rows(head, batch):
    out = []
    for name in ("ROADMAP.md", "roadmap-themes.md", "BACKLOG.md"):
        path = f"{docs()}/{name}"
        out += [f"{path}:{n}: {cut(line, ROW_CHARS)}" for n, line in enumerate(_doc(head, path).splitlines(), 1) if line.startswith("|") and f"`{batch}`" in line]
    return out


# ---- the map of the touched files
def jobs(head):
    """{file: its job}, from the rows `| area | `path` | job |` of the architecture pages."""
    out = {}
    pages = [x for x in shared.git("ls-tree", "-r", "--name-only", "-z", head, "--", f"{docs()}/ARCHITECTURE.md", f"{docs()}/architecture").stdout.split("\0") if x.endswith(".md")]
    for page in pages:
        for line in change.text(head, page).splitlines():
            cells = [x.strip() for x in line.strip().strip("|").split("|")]
            if line.startswith("|") and len(cells) >= 3 and re.fullmatch(r"`[^`]+`", cells[1]):
                out.setdefault(cells[1].strip("`"), cut(cells[2], 200))
    return out


def outline(path, lines):
    """The declarations as `kit map` reads them: (line, depth, `kind name`, exported). None: it does not read this one, or is not here."""
    try:
        from lookup import outline as there
        return there.outline(Path(path), lines) if path.endswith(there.SOURCES) else None
    except (ImportError, SyntaxError, ValueError, RecursionError):
        return None


def touched(found, lines, count):
    """The declarations that hold the changed lines, a method as `Class.name`; `(module)` for a line in none."""
    spans, owner, out = [], "", []
    for n, (line, depth, what, _) in enumerate(found):
        name = what.split()[-1]
        owner = name if depth == 0 else owner
        end = next((later[0] - 1 for later in found[n + 1:] if later[1] <= depth), count)
        spans.append((line, end, depth, name if depth == 0 else f"{owner}.{name}"))
    for n in lines:
        inside = [s for s in spans if s[0] <= n <= s[1]]
        name = max(inside, key=lambda s: s[2])[3] if inside else "(module)"
        if name not in out:
            out.append(name)
    return out


def map_row(head, path, hunks, job):
    if not reading.CODE.search(path):
        return f"- `{path}`: {job}" if job else None
    lines = change.text(head, path).splitlines()
    if not lines:
        return f"- `{path}`: gone"
    row = f"- `{path}`, {len(lines)} lines"
    if found := outline(path, lines):
        given = [w.split()[-1] for _, depth, w, out in found if out and depth == 0]
        changed = [n for gone, came in hunks for n in ([n for n, _ in came] or [min(gone[0][0], len(lines))])]
        hit = touched(found, changed, len(lines))
        row += f"; exports {some(given, 25)}" * bool(given) + f"; touched: {some(hit, 15)}"
    return row + (f"; {job}" if job else "")


def some(names, most):
    return ", ".join(names[:most]) + (f" and {len(names) - most} more" if len(names) > most else "")
