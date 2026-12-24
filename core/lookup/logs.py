"""What a saved log holds beside the summaries of pytest and unittest (`why.py`): those of vitest and of node's test runner,
and what no summary answers for. Pure: lines in, words out.

**Each run that began needs an end of its own.** A log is read from top to bottom: what shows that a run is on stays open
until a summary of its kind closes it, and only as many tests as that summary counts. What is open at the end broke off."""
import re

from lookup.why import BANG, PROGRESS, judged

HEADS = re.compile(r"^=+ test session starts |^\s*RUN\s+v\d|^TAP version \d")  # each opens a new run
VITEST = re.compile(r"^\s*(Test Files|Tests|Type Errors|Errors)\s+(no \w+|\d+ [^|(]+(?:\| \d+ [^|(]+)*)(?:\((\d+)\))?$")
VITEST_FINE = {"passed", "skipped", "todo", "expected fail"}
NODE = re.compile(r"^\s*[ℹ#] (tests|suites|pass|fail|cancelled|skipped|todo|duration_ms) ([\d.]+)$")
NODE_FINE = {"pass", "skipped", "todo"}
NODE_LEFT = re.compile(r"^TAP |# (?:SKIP|TODO)\b")  # a line of no test that ran

BEGINS = {"pytest": re.compile(r"^=+ test session starts "), "dots": PROGRESS,  # dots: pytest -q, unittest, node's
          "verbose": re.compile(r"^test\w* \([\w.<>]+\)(?: \.\.\..*)?$"),  # unittest -v
          "vitest": re.compile(r"^\s*RUN\s+v\d|^\s*Test Files\s+\d"),
          "node": re.compile(r"^TAP version \d+$|^\s*(?:✔ .* \([\d.]+ms\)|ok \d+ - .*)$")}
NAMED = re.compile(r"^\s*(?:FAIL\s|✖ (?!failing tests)|not ok \d)")  # a red of vitest, jest, node, TAP
RED = re.compile("|".join((
    NAMED.pattern, r"^--- FAIL|^# fail [1-9]", r" \.\.\. (?:FAIL|ERROR)$", r"::.* (?:FAILED|ERROR)\s+\[\s*\d+%\]$",  # unittest -v, pytest -v
    r"^Error: No tests found|^No test files found",  # Playwright and vitest: a run that ran nothing
    r"Fatal Python error: |fatal exception: access violation")))
BROKE = re.compile(r"^INTERNALERROR>\s*(\S.*)")
OTHERS = re.compile(r"^\s*(?:Tests|Test Suites|Tests run):\s+\d|^ERROR: Coverage")  # jest, maven, a coverage limit


def vitest_runs(lines):
    """Each `Tests ...` line, with the `Test Files` line before it and the error lines behind it."""
    out = []
    for n, line in enumerate(lines):
        if not (found := VITEST.match(line)) or found[1] != "Tests":
            continue
        around = [m for one in lines[max(0, n - 1):n] if (m := VITEST.match(one)) and m[1] == "Test Files"] + [found]
        around += [m for one in lines[n + 1:n + 3] if (m := VITEST.match(one)) and "Errors" in m[1]]
        words, own, lost, said = [], {}, 0, []
        for one in around:
            parts = [] if one[2].startswith("no ") else [part.strip().split(" ", 1) for part in one[2].split("|")]
            words += parts
            own = {word: int(k) for k, word in parts} if one is found else own
            lost += int(one[3]) - sum(int(k) for k, _ in parts) if one[3] else 0
            red = any(word not in VITEST_FINE for _, word in parts)
            if one is found or red and not (one[1] == "Test Files" and "failed" in found[2]):
                said.append(" ".join(one[0].split()))
        skipped = own.get("skipped", 0) + own.get("todo", 0)
        run = judged("vitest", n, ", ".join(said), words, sum(own.values()) - skipped, skipped, VITEST_FINE)
        out.append(whole(run, lost, any(one.lstrip().startswith("Start at") for one in lines[n + 1:n + 4])))
    return out


def node_runs(lines):
    """Each block of `ℹ tests 2`, `ℹ pass 2`, ... (`#` in place of the sign: its TAP)."""
    out, n = [], 0
    while n < len(lines):
        at, words = n, {}
        while n < len(lines) and (found := NODE.match(lines[n])) and found[1] not in words:
            words[found[1]] = float(found[2])
            n += 1
        if "tests" not in words:
            n = max(n, at + 1)
            continue
        told = {word: int(k) for word, k in words.items() if word not in ("tests", "suites", "duration_ms")}
        skipped = told.get("skipped", 0) + told.get("todo", 0)
        run = judged("node", at, f"{int(words['tests'])} tests: " + ", ".join(f"{k} {word}" for word, k in told.items() if k),
                     [(k, word) for word, k in told.items() if k], sum(told.values()) - skipped, skipped, NODE_FINE)
        run = whole(run, int(words["tests"]) - sum(told.values()), "duration_ms" in words)
        out.append(run._replace(total=int(words["tests"] + words.get("suites", 0))))
    return out


def whole(run, lost, ended):
    """`run`, red too when its counts do not add up or its last line is not there."""
    odd = [f"{lost} tests that it does not count"] * bool(lost) + ["its counts break off"] * (not ended)
    return run._replace(red=run.red or bool(odd), odd=run.odd + odd)


def open_ends(lines, runs):
    """The runs that began and have no end of their own."""
    ends, began, out = {run.at: run for run in runs}, {}, []

    def broke_off(kind):
        out.append(f"a run that began has no end of its own: {began.pop(kind)[-1].strip()}")

    for n, line in enumerate(lines):
        if run := ends.get(n):
            mine = {"short": ("dots",), "pytest": ("dots", "pytest"), "unittest": ("dots", "verbose")}.get(run.kind, (run.kind,))
            seen = {kind: began.pop(kind, []) for kind in mine}
            if not run.red and too_many(run, seen):
                out.append("more tests ran than the summary after them counts, so a run before it broke off: "
                           + next(have for have in seen.values() if have)[0].strip())
        for kind in (kind for kind, begins in BEGINS.items() if begins.match(line)):
            if kind in began and HEADS.match(line):
                broke_off(kind)
            if kind == "pytest" and "dots" in began:
                broke_off("dots")
            began.setdefault(kind, []).append(line)
    for kind in list(began):
        broke_off(kind)
    return out


def too_many(run, seen):
    """What ran is held against what ran, without the skipped: behind those a run that broke off could hide. unittest does
    not say how many of its `s` are whole tests, so there it still can."""
    dots = "".join(line.split()[0] for line in seen.get("dots", []))
    if run.kind == "unittest":  # it writes a skipped part of a test and a skipped class as an `s` too, and counts neither
        verbose = len(seen["verbose"])
        return verbose > run.total or bool(verbose and dots) or len(dots) > run.total + run.skipped \
            or len(dots.replace("s", "")) > run.total
    if run.kind == "node":
        return sum(not NODE_LEFT.search(line) for line in seen["node"]) > run.total - run.skipped
    return sum(dots.count(sign) for sign in ".FExX") > run.ran or dots.count("s") > run.skipped


def leftovers(lines, runs):
    """What in a log is no green, beside the reds that `runs`, its summaries, count themselves."""
    out = [found[1] for line in lines if (found := BANG.match(line))]
    out += [f"pytest itself broke: {found[1]}" for line in lines if (found := BROKE.match(line))][-1:]
    out += open_ends(lines, runs)
    if not any(run.red for run in runs):
        out += [f"a red that no summary counts: {line.strip()}" for line in lines
                if RED.search(line) or PROGRESS.match(line) and set("FE") & set(line)][:1]
    return out


def unread(lines):
    """The results of tools that are not read here."""
    return [line.strip() for line in lines if OTHERS.match(line)]


def named(lines):
    """The reds that vitest and node name."""
    return list(dict.fromkeys("  " + " ".join(line.split()) for line in lines if NAMED.match(line)))
