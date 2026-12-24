"""What `kit prove` reads out of a change: its new or changed tests, the checks it took out, and other places that still hold a text it
took out. Diffs and texts in, rows out; only `twins` asks git."""
import re
from collections import Counter

from branch import shared
from pack import change, reading

PY = re.compile(r"\b(?:raise|except|assert)\b|\bcheck=\w*|\breturncode\b")
JS = re.compile(r"\b(?:throw|catch|invariant)\b|\bassert\w*(?=\s*[.(])")
LEAVES = re.compile(r"^(?:\}\s*else\s+)?(?:el)?if\b.+?(?::|\)|\{)\s*(?:return|continue|break|raise|throw)\b")  # one line: `if (!x) return`
COMMENT = ("#", "//", "/*", "*", "<!--")
NO_TWIN = re.compile(r"^(?:import|from|export\s+(?:\*|\{)|using|#include|package|use)\b|^#include")
NAMED = re.compile(r"^(?:(?:export\s+)?(?:const|let|var)\s+)?[\w.]+(?:\s*:\s*[\w\[\]<>., |]+)?\s*=\s*(?==)?|^return\s+")
SWEEP = re.compile(r"^[\s>*-]*Sweep:\**\s*`?(.+?)`?\s*$", re.M)
SETS_UP = re.compile(r"(^|/)(pyproject\.toml|setup\.cfg|(vite\.config|vitest\.workspace)\.[cm]?[jt]s)$")  # its runner, among other things
SHORT, WORDS, COMMON = 16, 3, 6  # a text says enough from so many characters and words on; one in more places is just how they write here


def tests(base, head):
    """([`<file>::<test>`] that the change adds to or changes in a test file, a test's decorators being part of it; what it changed
    beside them, a line for each file: that is not run, and nobody shall take it for looked at). A renamed file's tests are not new."""
    out, unread, rows, was = [], [], {}, change.moved(base, head)
    for file, gone, came in change.hunks(change.diff(base, head, renames=True)):
        rows.setdefault(file, ([], []))[0].extend(gone), rows[file][1].extend(came)
    for file, (a, _) in change.files(base, head).items():
        if a == "-" and change.is_test(file):
            rows.setdefault(file, ([], []))  # git shows no lines of a binary one
    for file, (gone, came) in sorted(rows.items()):
        now = change.text(head, file)
        rust = file.endswith(".rs") and "#[test]" in now  # its tests may stand in the code
        if not rust and not change.is_test(file):
            if SETS_UP.search(file):
                unread.append(f"{file}: changed; if it sets up how tests run, they ran on the old code without that")
            continue
        before = change.text(base, was.get(file, file))
        if not reading.TEST_FILE.search(file) and not rust:
            if reading.TEST_WORD.search(file) and reading.CODE.search(file) and not change.HELPER.search(file):
                unread.append(f"{file}: tests that `kit prove` cannot read; not run")
            elif before or reading.RUNNER.search(file) or not (gone or came):
                unread.append(f"{file}: changed, and tests lean on it; those with no change of their own were not run")
            continue
        if not now:
            unread.append(f"{file}: gone; nothing of it was run")
            continue
        spans, old = reading.test_spans(file, now), reading.test_spans(file, before) or {}
        if spans is None:
            unread.append(f"{file}: does not parse")
            continue
        inside = lambda some, lines: {name for name, (a, b) in some.items() if any(a <= n <= b for n, _ in lines)}
        hit = inside(spans, came) | inside(old, gone) & set(spans)
        out += [f"{file}::{name}" for name in sorted(hit, key=spans.get)]
        if (spans and hit == set(spans)) or not reading.TEST_FILE.search(file):
            continue  # each test of the file is run anyway
        beside = [f"{file}:{n}{word}: `{text.strip()[:80]}`" for some, lines, word in ((spans, came, ""), (old, gone, " (before)")) for n, text in lines
                  if text.strip() and not text.strip().startswith(COMMENT) and not any(a <= n <= b for a, b in some.values())]
        if beside:
            unread.append(f"{beside[0]}{f' and {len(beside) - 1} more lines' if beside[1:] else ''} changed, not inside a test that has a name of its own; what uses it was not run")
    return out, unread


def checks(path, text):
    """The checks in a line of code, each by its word."""
    if text.startswith(COMMENT):
        return Counter()
    return Counter((PY if path.endswith(".py") else JS).findall(text)) + Counter(["if"] * bool(LEAVES.search(text)))


def removed(rows):
    """Each line with a check that the change took out of a file that is no test: not one that it put back word for word
    anywhere (a move), nor one whose hunk puts in the same checks (an edit)."""
    back = Counter(text.strip() for _, _, came in rows for _, text in came)
    out = []
    for file, gone, came in rows:
        if not reading.CODE.search(file) or change.is_test(file):
            continue
        kept = sum((checks(file, text.strip()) for _, text in came), Counter())
        for line, text in gone:
            text = text.strip()
            if not (need := checks(file, text)):
                continue
            if back[text]:
                back[text] -= 1
            elif need <= kept:
                kept -= need
            else:
                out.append({"file": file, "line": line, "text": text})
    return out


def needles(rows):
    """{a text that the change took out of the code: `<file>:<line>` where it stood}, without the name it was given to."""
    here = "\n".join(text for _, _, came in rows for _, text in came)
    out = {}
    for file, gone, _ in rows:
        if not reading.CODE.search(file) or change.is_test(file):
            continue
        for line, text in gone:
            text = text.strip()
            if text.startswith(COMMENT) or NO_TWIN.match(text):
                continue
            text = NAMED.sub("", text, count=1).rstrip(";,{ ")
            if len(text) >= SHORT and len(re.findall(r"\w+", text)) >= WORDS and text not in here:
                out.setdefault(text, f"{file}:{line}")
    return out


def twins(rows, head, brief):
    """(the places at `head` that still hold a text that the change took out, or that a `Sweep: <regex>` line of the brief names;
    the sweeps git refused)."""
    out, bad, wanted = [], [], needles(rows)
    if wanted:
        words = list(wanted)
        for file, line, text in (row for n in range(0, len(words), 50) for row in _grep(head, ["-F", *(x for w in words[n:n + 50] for x in ("-e", w[:300]))])[0]):
            if reading.CODE.search(file) and not change.is_test(file) and not text.strip().startswith(COMMENT):
                out += [{"file": file, "line": line, "text": text.strip(), "was": wanted[w]} for w in wanted if w in text][:1]
        often = Counter(x["was"] for x in out)
        out = [x for x in out if often[x["was"]] < COMMON]
    for regex in dict.fromkeys(SWEEP.findall(brief)):
        found, why = _grep(head, ["-P", "-e", regex])
        out += [{"file": file, "line": line, "text": text.strip(), "was": f"Sweep: {regex}"} for file, line, text in found]
        bad += [f"Sweep: {regex}: {why}"] if why else []
    return out, bad


def _grep(head, args):
    done = shared.git(*change.ALONE, "grep", "-n", "-I", "-z", "--no-color", "--no-column", "--full-name", *args, head, "--")
    rows = [x.split("\0", 2) for x in done.stdout.split("\n") if x.count("\0") >= 2]
    return [(file.split(":", 1)[1], int(line), text.rstrip("\r")) for file, line, text in rows], done.stderr.strip()[:120] if done.returncode > 1 else ""
