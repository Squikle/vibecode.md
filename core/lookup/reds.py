"""`kit test --log <file>...`: the reds of a run somebody saved, a row each.

- A `.xml` file is a JUnit report, read as the gate reads it. A Playwright log is that of its list or line reporter. For
  both: the id, known or NEW, the title, the first error line, the retries.
- Any other is the output of pytest or unittest: a red and its reason; `--why`: the first one's lines. Of vitest and of
  node's test runner: the counts and the reds they name.
- One log may hold several runs, of several of these: all are read. It ends green only when each run that began has its
  own summary, a test ran or was skipped in each, and no word in it means anything but passed or skipped (a pass on a
  retry too). A word nobody here knows is red, and shown. A log of another tool is red: "cannot tell, look at <log>".

Known is what `.kit/known-reds.json` of the main checkout lists, by the gate's own rule (`gate_core.listed`). The part is the
file name's first word (`e2e-1.xml`: e2e), the machine this one's name for the gate, the renderer `any`."""
import platform
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import common
from lookup import logs, texts, why
from lookup.texts import ERROR_CHARS, clip

TITLE_CHARS = 80
LIMIT = "(green for the runs shown; one that broke off can leave no trace in a log)"
MANGLED = re.compile("[Γ┐╤][Çö£êä]")  # UTF-8's E2 lead byte read as cp437: `Γ`
# Playwright's list and line reporters: a numbered failure head, its retries, the summary's counts and lists. A project's
# name in brackets, which may hold a space, is not there when the config names none.
TEST = r"(?:\[[^\]]+\] [›>] )?(\S[^›>]*?):(\d+):\d+ [›>] "
HEAD = re.compile(rf"^\s+\d+\) {TEST}(.*?)[\s─]*$")
LISTED = re.compile(rf"^\s+{TEST}")
RESULT = re.compile(r"^\s+[✓✘×·-]\s+\d+ (?:\[|\S+:\d+:\d+ )")
RETRY = re.compile(r"^\s+Retry #(\d+)")
COUNT = re.compile(r"^(\s+)(\d+) (passed|failed|flaky|skipped|interrupted|did not run|"
                   r"errors? (?:was|were) not a part of any test)\b")
FINE = {"passed", "flaky", "skipped"}  # a word of COUNT beside these is red
SOME = re.compile(r"^(\s+)\d+ [A-Za-z]")
RUNNING = re.compile(r"^\s*Running (\d+) tests? using \d+ worker")
# A JUnit report's own words. The last four are Maven's, for a retry: the test has a `failure` too when it stayed red.
SUITE = {"testsuite", "testcase", "properties", "system-out", "system-err"}
CASE = {"failure", "error", "skipped", "properties", "system-out", "system-err",
        "flakyFailure", "flakyError", "rerunFailure", "rerunError"}
TAGS = re.compile(r"(?: @[\w-]+)+$")  # the log puts a test's tags behind its title, a JUnit report leaves them out
WORD = re.compile(r"[A-Za-z0-9]+")


def gate():
    """The gate's own judge: `gate_core` and `gate_part`. Its files import each other by their bare names."""
    folder = str(common.HERE / "gate")
    sys.path.insert(0, folder)
    try:
        import gate_core
        import gate_part
        return gate_core, gate_part
    except ImportError as error:
        texts.bad(f"the gate cannot be read, so no red can be judged: {error}", "tell the coordinator: the kit here has to be renewed, kit deploy <the project's folder>")
    finally:
        sys.path.remove(folder)


def mended(line):
    """A line whose UTF-8 came through a cp437 pipe (`›` as `ΓÇ║`) read back as UTF-8."""
    if not MANGLED.search(line):
        return line
    try:
        return line.encode("cp437").decode("utf-8")
    except UnicodeError:
        return line


def playwright(lines):
    """A log's counts (summed over its runs), its failed tests, each `{id, file, title, error, at, retries, flaky}`, and what
    else in it is no green. The error is the first line after the head, `at` the last stack line in the test's own file, as
    the gate takes it."""
    counts, tests, block, flaky, listing = {}, [], None, set(), False
    lines = [mended(line) for line in lines]
    for line in lines:
        if found := COUNT.match(line):
            word = "errors outside a test" if found[3].startswith("error") else found[3]
            counts[word] = counts.get(word, 0) + int(found[2])
            block, listing = None, word == "flaky"
            continue
        if listing:
            if found := LISTED.match(line):
                flaky.add(f"{found[1].replace(chr(92), '/')}:{found[2]}")
                continue
            listing = False
        if found := HEAD.match(line):
            file = found[1].replace("\\", "/")
            own = file.rsplit("/", 1)[-1]
            block = {"id": f"{file}:{found[2]}", "file": file, "title": found[3], "error": "", "at": "", "retries": 0,
                     "where": re.compile(rf"(?:^|[/\\ (]){re.escape(own)}:(\d+):\d+")}
            tests.append(block)
        elif block is None:
            continue
        elif (line.strip() and not line[0].isspace()) or RESULT.match(line):
            block = None
        elif retry := RETRY.match(line):
            block["retries"] = max(block["retries"], int(retry[1]))
        elif line.strip():
            block["error"] = block["error"] or line.strip()
            if at := block["where"].search(line):
                block["at"] = f"{own}:{at[1]}"
    for test in tests:
        del test["where"]
        test["flaky"] = test["id"] in flaky
    odd = [f"not known as a pass: {word}" for word in unknown(lines)]
    left = begun = 0  # of the run that is on
    for line in [*lines, "Running 0 tests using 1 worker"]:
        if found := RUNNING.match(line):
            odd += [f"{left} of {begun} tests are in no summary, so a run broke off"] * (left > 0)
            left = begun = int(found[1])
        elif (found := COUNT.match(line)) and not found[3].startswith("error"):
            left -= int(found[2])
    return counts, tests, odd


def unknown(lines):
    """The counts of a Playwright summary with a word that is not in COUNT: they stand at the depth of one that is."""
    out, near = [], []
    for line in [*lines, ""]:
        if line.strip() and line[0].isspace():
            near.append(line)
            continue
        depth = next((found[1] for one in near if (found := COUNT.match(one))), None)
        out += [one.strip() for one in near if (found := SOME.match(one)) and found[1] == depth and not COUNT.match(one)]
        near = []
    return out


def ids(test):
    """The JUnit ids a Playwright red may have in the gate: the file from any folder above it, the title without tags."""
    parts = test["file"].split("/")
    return [f"{'/'.join(parts[n:])}::{title}" for n in range(len(parts))
            for title in dict.fromkeys((test["title"], TAGS.sub("", test["title"])))]


def junit(path):
    """A JUnit report in `playwright`'s shape (no retries, none flaky): the gate counts it. What the gate does not look at is
    `odd`: an error outside a test, a suite that counts a failure no test has, a word that is not JUnit's."""
    got = gate()[1].parse_junit([path])
    if got.get("errors"):
        texts.bad(f"bad JUnit file: {got['errors'][0]}", "name a whole report")
    tests = [{"id": r["id"], "title": r["name"], "error": r["error"], "at": r.get("at", ""), "retries": 0, "flaky": False,
              "ids": [r["id"]], "times": r.get("tests", 1)} for r in got["reds"]]
    odd, suites = [], [one for one in ET.parse(path).getroot().iter() if one.tag in ("testsuites", "testsuite")]
    for parents, known in ((suites, SUITE), (ET.parse(path).getroot().iter("testcase"), CASE)):
        strange = {child.tag: child for parent in parents for child in parent if child.tag not in known}
        odd += [f"<{tag}> {clip((one.get('message') or one.text or '').strip(), ERROR_CHARS)}".strip()
                for tag, one in strange.items()]
    said = max((sum(int(n) for k in ("failures", "errors") if (n := one.get(k) or "0").isdigit()) for one in suites), default=0)
    if said and not got["failed"]:
        odd.append(f"a suite counts {said} failed, and no test in the report is")
    return {k: got[k] for k in ("passed", "failed", "skipped")}, tests, odd


def compared(tests, known, part):
    """Each red marked `known` or `NEW`."""
    listed = gate()[0].listed
    for test in tests:
        entry = next((e for i in test.get("ids") or ids(test) if (e := listed({"id": i, "at": test["at"]}, part, known))), None)
        test["known"] = "NEW" if entry is None else "known" if entry.get("kind", "red") == "red" else f"known {entry['kind']}"
    return tests


def counted(counts):
    first = ("passed", "failed", "flaky")
    return ", ".join([f"{counts.get(k, 0)} {k}" for k in first] + [f"{n} {k}" for k, n in counts.items() if k not in first and n])


def red_row(test):
    retry = f"retries {test['retries']}" if test["retries"] else "no retry"
    if test["flaky"]:
        retry = f"{retry}, flaky" if test["retries"] else "flaky"
    times = f", failed {test['times']} times" if test.get("times", 1) > 1 else ""
    return (f"  {test['id']}  {test['known']}  {clip(test['title'], TITLE_CHARS)} | "
            f"{clip(test['error'], ERROR_CHARS) or '(no error line)'} | {retry}{times}")


def load_known(path):
    if path:
        texts.a_file(path)
    try:
        path = Path(path) if path else common.home() / ".kit" / "known-reds.json"
        said = common.read(path)
    except common.Refused as error:  # exit 1 would say that a test is red
        texts.bad(error.why, error.fix)
    said = {} if said is None else said
    if not isinstance(said, dict) or not isinstance(said.get("reds", []), list):
        texts.bad(f"{path} has no list `reds`", "correct that file")
    return said.get("reds", [])


def machine():
    """This machine's name for the gate, as `gate_core.load` sets it."""
    own = (common.read(gate()[0].machine_file()) or {}).get("name")
    return own or platform.node().split(".")[0].lower() or "this"


def plain(path, lines, args):
    """(rows, was one red, did a test run in each, what else is no green) of all but Playwright's runs in a log."""
    lines = [mended(line).rstrip() for line in lines if line.strip()]
    others = logs.vitest_runs(lines) + logs.node_runs(lines)
    runs = sorted(why.unit_runs(lines) + why.pytest_runs(lines) + others, key=lambda one: one.at)
    found = why.unit_rows(lines, args.all, args.why) + why.pytest_rows(lines, args.all, args.why)
    found += logs.named(lines) if any(one.red for one in others) else []
    rows = [f"{path}: {one.said}" for one in runs]
    if found and not runs:
        rows = [f"{path}: no summary line, so the run may have broken off"]
    odd = [f"not known as a pass: {word}" for one in runs for word in one.odd] + logs.leftovers(lines, runs)
    odd = [f"{path}: {clip(one)}" for one in odd] + [f"cannot tell, look at {path}: {clip(one)}" for one in logs.unread(lines)]
    ran = not runs or all(one.ran or one.skipped for one in runs) and any(one.ran for one in runs)
    return rows + found, bool(found) or any(one.red for one in runs), ran, odd


def main(args):
    rows, odd, red, none = [], [], False, []
    for name in args.log:
        path, ran = texts.a_file(name), []
        if path.suffix.lower() == ".xml":
            (counts, tests, more), other = junit(path), ([], False, True, [])
        else:
            lines = texts.read_lines(path)
            (counts, tests, more), other = playwright(lines), plain(path, lines, args)
        if counts or tests:
            part = {"name": args.part or (WORD.match(path.name) or [""])[0], "machine": args.machine or machine(),
                    "renderer": args.renderer}
            rows.append(f"{path}: {counted(counts)} ({part['name']}, {part['machine']}, {part['renderer']})")
            tests = compared(tests, load_known(args.known), part)
            rows += map(red_row, tests)
            if args.why and tests:
                rows.append(f"    the first one's line: {tests[0]['at'] or 'none of its own file in the report'}")
            red = red or bool(set(k for k, n in counts.items() if n) - FINE) or any(not t["flaky"] for t in tests)
            ran.append(bool(tests) or any(counts.get(k) for k in ("passed", "failed", "flaky")))
        elif not other[0]:
            other[3].append(f"cannot tell, look at {path}: no test result in it (read: JUnit .xml, Playwright's list and line, "
                            "pytest, unittest, vitest, node)")
        rows += other[0]
        if not more + other[3] and (not all(ran + [other[2]]) or not ran + other[0]):  # else its own words say more
            none.append(str(path))
        red = red or other[1]
        odd += [f"RED: {one}" for one in dict.fromkeys([f"{path}: {clip(one)}" for one in more] + other[3])]
    print("\n".join(texts.capped(rows, args.all) + texts.capped(odd, args.all)))
    if none:
        print(f"RED: no test ran in {', '.join(none)}, or in one of its runs")
    red = red or bool(odd) or bool(none)
    if not red and any(Path(name).suffix.lower() != ".xml" for name in args.log):
        print(LIMIT)
    return int(red)
