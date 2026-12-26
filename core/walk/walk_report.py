"""What one file of browser steps did: a row for each step, by the JSON report of Playwright, with the reason of a broken one in plain
words. It imports nothing of the kit.

A PASS IS: the report belongs to this attempt, and proves that something was looked at and held. Every test in the file ran, and every
step in it, without an error (one that went well when it was repeated counts). Each step has at least one `expect` that ran, and none in
the whole file failed, also none that the file swallowed. No test expects to fail; the browser of each test was seen at the copy.
Whatever else happened is no pass. A row says which it is: `ok` True; False: broken; None: not walked; None with `unsure`: nobody could
judge it."""
import collections
import datetime
import re
from pathlib import Path

from walk_copy import hide

LINES = 5  # of a failed step's message, kept beside its reason
NO_BROWSER = re.compile(r"Executable doesn't exist|browserType\.launch.*(?:not found|is not supported)")
NO_RUNNER = re.compile(r"npm (?:error|ERR!)|could not determine executable|is not recognized as|command not found|: not found$")
NAME = r"\s*\(\s*(?P<{0}_>['\"`])(?P<{0}>(?:\\.|(?!(?P={0}_)).)*)(?P={0}_)\s*,"
SAYS = re.compile(r"\btest(?:\.(?:only|skip|fixme|fail))*" + NAME.format("test") + r"|\.step(?:\.skip)?" + NAME.format("step"), re.S)
REMARK = re.compile(r"(?ms)^[ \t]*(?://[^\n]*|/\*.*?\*/)|(?<=;)[ \t]+//[^\n]*")
NOT_THERE = "nobody saw its browser at the copy; it has to open a page of WALK_URL itself, with Chromium by Playwright (another runner: see WALK_RULES)"
MADE = r"\(\s*(?:(?!['\"`\s)])|(['\"`])(?:\\.|(?!\1).)*\1\s*\+)"  # a name that the file puts together
LISTED = {"test": re.compile(r"(?<![\w.$])test" + MADE, re.S), "step": re.compile(r"\btest\.step" + MADE, re.S)}
SEE = "end it with an expect for what one sees then"
NO_WORD = "the runner did not say what it checked (see WALK_CHECKS), so nobody knows whether it looked at anything"
PICTURES = (".png", ".jpg", ".jpeg", ".webp")
CAUSE = re.compile(r"\b[A-Z]{2,} ERROR\b")  # the project's own watcher of the app: what broke it, before the wait that broke with it
FAULT = re.compile(r"(?:E\s+)?(?:[\w.]*(?:Error|Exception)\b|Test timeout of )")

# How the command that walks a file ended. `report`: Playwright's, or None. `checks`: the lines of walk_steps.cjs. `code`, `said`: its exit
# code, and all it printed. `out`: its folder. `came`: when the browser asked the copy for something.
Did = collections.namedtuple("Did", "report checks code said out came")


def _lines(text):
    return [x.rstrip() for x in re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", hide(text or "")).splitlines() if x.strip()]


def _place(path, line, top):
    path = Path(path)
    if path.is_absolute() and path.is_relative_to(top):
        path = path.relative_to(top)
    return f"{path.as_posix()}:{line}"


def _said(error, else_, top):
    """The words of an error, and where it is: its own place, else the one of its step."""
    said, at = _lines(error.get("message") or error.get("value")), error.get("location") or {}
    if NO_BROWSER.search(" ".join(said)):  # this machine's fault, not the step's
        return {"ok": None, "unsure": True, "error": "the browser for the steps is not installed here; run `npx playwright install`", "where": else_, "lines": said[:1]}
    return {"error": plain(said) if said else "it failed and gave no reason", "where": _place(at["file"], at.get("line", "?"), top) if at.get("file") else else_, "lines": said[:LINES]}


def _thing(where):
    """A locator as somebody reads it who has only seen the page."""
    where = where.strip()
    if found := re.fullmatch(r"getByRole\('(\w+)'(?:, \{ name: (['\"/].*?['\"/]i?)(?:, .*)? \})?\)", where):
        return f'the {found[1]} "{found[2].strip(chr(39) + chr(34))}"' if found[2] else f"a {found[1]}"
    if found := re.fullmatch(r"getBy(Text|Label|Placeholder|AltText|Title)\((['\"/])(.*?)\2i?(?:, .*)?\)", where):
        return {"Text": "", "Title": ""}.get(found[1], "the field " if found[1] != "AltText" else "the picture ") + f'"{found[3]}"'
    return f"`{where.removeprefix('locator(').removesuffix(')').strip(chr(39) + chr(34))}`" if re.fullmatch(r"locator\('[^']*'\)", where) else f"`{where}`"


def plain(said):
    """The reason in words for somebody who does not know the code. What it does not know keeps its own first line."""
    first, all_ = re.sub(r"^(?:\w*Error: )+", "", said[0].strip()), "\n".join(said)
    got = {k: v.strip() for k, v in re.findall(r"(?m)^\s*(Locator|Expected|Received)[^:\n]*:[ \t]+(.*)$", all_)}
    waits = re.search(r"waiting for (?!expect|\d|navigation|\")(.+)", all_)
    thing = _thing(got.get("Locator") or waits and waits[1] or "") if got.get("Locator") or waits else ""
    seconds = re.search(r"[Tt]imeout (?:of )?(\d+)ms exceeded", all_)
    if broken := re.search(r"net::(ERR_\w+) at (\S+)", first):
        return f"the page {broken[2]} does not open ({broken[1]})"
    if check := re.search(r"\.(not\.)?to(\w+)\(", first):
        no, what = check[1], check[2]
        if "element(s) not found" in all_ and thing and not no:
            return f"{thing} is not on the page"
        if what == "BeVisible" and thing and got.get("Received") == ("visible" if no else "hidden"):
            return f"{thing} is still on the page" if no else f"{thing} is on the page, but hidden"
        if not no and "Expected" in got and got.get("Received", "undefined") != "undefined":
            name = {"HaveTitle": "the page's title", "HaveURL": "the page's address"}.get(what, thing or "a value")
            if what == "HaveCount":
                return f"{name} is there {got['Received']}×, not {got['Expected']}×"
            return f"{name} is {got['Received']}, not {got['Expected']}" if "Contain" not in what and "Match" not in what else f"{name} is {got['Received']}, without {got['Expected']}"
    elif seconds and thing:
        act = re.search(r"(?:locator|page|elementHandle)\.(\w+): ", first)
        return f"waited {int(seconds[1]) / 1000:g} s for {thing}" + (f" to {act[1]} it" if act and act[1] in ("click", "fill", "check", "hover", "press", "tap") else "") + ", in vain"
    elif seconds:
        return f"it was not done in {int(seconds[1]) / 1000:g} s"
    return first


def _errors(test):
    all_ = [e for r in test.get("results", []) for e in (r.get("errors") or ([r["error"]] if r.get("error") else []))]
    first = lambda e: (not CAUSE.search((_lines(e.get("message")) or [""])[0]), (_lines(e.get("message")) or [""])[0].startswith("Test timeout"))
    return sorted(all_, key=first)


def _tests(report):
    """(title, its own title, line, test) of each test in Playwright's report."""
    def walk(suite, titles):
        for spec in suite.get("specs", []):
            for test in spec.get("tests", []):
                yield " › ".join([*titles, spec.get("title", "")]), spec.get("title", ""), spec.get("line", "?"), test
        for inner in suite.get("suites", []):
            yield from walk(inner, [*titles, inner.get("title", "")])
    for suite in report.get("suites", []):
        yield from walk(suite, [])


def _picture(test):
    for r in reversed(test.get("results", [])):
        for a in r.get("attachments", []):
            if str(a.get("contentType", "")).startswith("image/") and a.get("path"):
                return a["path"]


def _fits(name):
    """A title as the file has it, to be found in the report: `${...}` in it is anything."""
    return re.compile(".*".join(re.escape(re.sub(r"\\(.)", r"\1", x)) for x in re.split(r"\$\{.*?\}", name)), re.S)


def _says(text):
    """What the file has, in its order: ("test" or "step", its title)."""
    return [("test", m["test"]) if m["test"] is not None else ("step", m["step"]) for m in SAYS.finditer(REMARK.sub("", text))]


def _flat(steps):
    for s in steps or []:
        yield s
        yield from _flat(s.get("steps"))


def _last_steps(test):
    return (test.get("results") or [{}])[-1].get("steps") or []


def _first(steps, wanted, repeated, above=()):
    """([titles down to it], the step) of the first one that is `wanted`, at any depth. One that was repeated with success is passed over."""
    for s in steps or []:
        if not repeated(s):
            path = [*above, s.get("title", "")]
            if wanted(s):
                return path, s
            if found := _first(s.get("steps"), wanted, repeated, path):
                return found
    return None


def _expects(steps, above=()):
    """(titles of the steps down to it, the `expect`) of each one, by the lines of walk_steps.cjs."""
    for s in steps or []:
        if s["kind"] == "expect":
            yield above, s
        else:
            yield from _expects(s.get("steps"), (*above, s["title"]) if s["kind"] == "step" else above)


def _every(steps, above=()):
    """(titles down to it, the step) of each step at any depth, by the same lines. Not those in an `expect`: it may try them until they hold."""
    for s in steps or []:
        path = (*above, s["title"]) if s["kind"] == "step" else above
        if s["kind"] == "step":
            yield path, s
        if s["kind"] != "expect":
            yield from _every(s.get("steps"), path)


def _bare(steps):
    """The titles down to each step that went well and has no `expect` in it."""
    return [path for path, s in _every(steps) if not s.get("error") and not s.get("skipped") and not list(_expects([s]))]


def _held(expects, what):
    """What a row without an error says by its `expect`s: {} when they prove something."""
    if any(not x["ended"] for x in expects):
        return {"ok": None, "unsure": True, "error": f"{what} began a check and did not wait for it: is an await missing?"}
    return {} if expects else {"ok": None, "unsure": True, "error": f"{what} checks nothing: {SEE}"}


def _rows(title, line, test, file, top, noted):
    """A test is one step, or the `test.step`s in it: then its own row stands only for what broke outside of them, or went well there
    while each step was skipped. `noted`: what walk_steps.cjs says of this try, or None."""
    status, results, steps = test.get("status"), test.get("results", []), _last_steps(test)
    if status == "skipped":
        return [{"step": title, "ok": None, "error": "skipped by the step file itself"}]
    bad, errors, place = status != "expected", _errors(test), f"{file}:{line}"
    seconds = lambda ms: {"s": round((ms or 0) / 1000, 1)}
    rows, red, all_ = [], False, list(_flat(steps))
    at = {id(s): n for n, s in enumerate(all_)}
    repeated = lambda s: bool(s.get("error")) and any(x.get("title") == s.get("title") and not x.get("error") for x in all_[at[id(s)] + 1:])
    own = [s for s in noted or [] if s["kind"] == "step"]
    if [s["title"] for s in own] != [s.get("title") for s in steps]:
        noted = None
    name = lambda path: " › ".join([title, *path])
    for n, step in enumerate(steps):
        checks = list(_expects([own[n]])) if noted is not None else []
        failed = next(((path, x) for path, x in checks if x.get("error")), None)
        if repeated(step) and not failed:
            continue
        row = {"step": name([step.get("title", "")]), "ok": True, **seconds(step.get("duration"))}
        if broken := _first([step], lambda s: s.get("error"), repeated):  # also one whose error the file catches
            row.update({"step": name(broken[0]), "ok": False, **_said(broken[1]["error"] if red else (errors or [broken[1]["error"]])[0], place, top)})  # the first one gets the cause, which may have been noticed later
            red = True
        elif failed:  # an `expect` whose error the file swallows
            row.update({"step": name(failed[0]), "ok": False, **_said(failed[1]["error"], place, top)})
            red = True
        elif noted is None:
            row.update({"ok": None, "unsure": True, "error": NO_WORD})
        elif left_out := _first([own[n]], lambda s: s.get("skipped"), lambda _: False):
            row.update({"step": name(left_out[0]), "ok": None, "error": "skipped by the step file itself"})
        else:
            said = _held([x for _, x in checks], f"step {len(rows) + 1}")
            if not said and (bare := _bare([own[n]])):  # one inside another
                said = {"step": name(bare[0]), **_held([], "it")}
            row.update(said)
        rows.append(row)
    outside = [s for s in noted or [] if s["kind"] != "step"]
    failed = next((x["error"] for _, x in (*_expects(outside), *_every(outside)) if x.get("error")), None)
    checks = [x for x in outside if x["kind"] == "expect"]  # what a hook looks at proves nothing for the test
    fails = test.get("expectedStatus") == "failed"
    row = {"step": title, "ok": True, **seconds(sum(r.get("duration", 0) for r in results))}
    if not red and (bad or fails or failed):
        said = _said((errors or [failed])[0], place, top) if errors or failed else {"error": f"it ended as {status}", "where": place, "lines": []}
        if fails:
            said["error"] = "the file itself says that it breaks (test.fail), so nobody can use it"
        rows.append({**row, "ok": False, **said})
    elif not red and all(r["ok"] is None and not r.get("unsure") for r in rows):
        rows.append({**row, **(_held(checks, "it") if noted is not None else {"ok": None, "unsure": True, "error": NO_WORD})})
    elif any(not x["ended"] for x in checks):
        rows.append({**row, **_held(checks, "it")})
    for path, s in _every(outside):  # the steps of a hook: Playwright's report has none of them
        said = {"ok": None, "error": "skipped by the step file itself"} if s.get("skipped") else {} if s.get("error") else _held([x for _, x in _expects([s])], "it")
        rows += [{"step": name(path), **said}] if said else []
    if picture := _picture(test):
        next((r for r in rows if r["ok"] is False), rows[-1])["picture"] = picture
    return rows


def _began(test):
    """When each try of a test began, the last one at the end. None for one that does not say it."""
    out = []
    for r in test.get("results") or [{}]:
        try:
            out.append(datetime.datetime.fromisoformat(r["startTime"].replace("Z", "+00:00")).timestamp())
        except (KeyError, ValueError, AttributeError):
            out.append(None)
    return out


def _unseen(test, tests, came):
    """Why nobody knows that the browser of this test was at the copy, or None: it was there between the begin of the test and of the
    next one. `came`: when. Playwright's `duration` leaves out what a fixture took, so it does not tell the end."""
    if None in (all_ := [x for t in tests for x in _began(t)]):
        return "the report does not say when it ran"
    if len({r.get("parallelIndex", 0) for t in tests for r in t.get("results") or [{}]}) > 1:
        return "tests of this file ran side by side, so nobody knows whose browser was at the copy; walk with --workers=1"
    began = _began(test)[-1]
    end = min((x for x in all_ if x > began), default=float("inf"))
    return None if any(began <= x < end for x in came) else NOT_THERE


def _silent(says, tests, steps):
    """Rows for what the file has and the report does not: a test that was left out (`test.only`, `--grep`), a step that nobody came to.
    Not for the steps of a test whose own row says already that it did not go well."""
    out, there, had, quiet = [], collections.Counter(steps), collections.Counter(), False
    for kind, name in says:
        fits = _fits(name)
        if kind == "test":
            mine = [t for _, own, _, t in tests if fits.fullmatch(own)]
            quiet = not mine or any(t.get("status") != "expected" for t in mine)
            if not mine:
                out.append({"step": name, "ok": None, "unsure": True, "error": "it is in the file, and the report knows nothing of it; is there a test.only, or a filter in \"walk\"?"})
        elif not quiet:
            had[name] += 1
            if sum(n for x, n in there.items() if fits.fullmatch(x)) < (had[name] if "${" not in name else 1):
                out.append({"step": name, "ok": None, "error": "the report knows nothing of this step, so nobody came to it"})
    return out


def _listed(text, says, tests, steps):
    """Which of "test" and "step" the file makes from a list, while the report has none but those with a plain name: the list was empty."""
    names = {"test": {own for _, own, *_ in tests}, "step": set(steps)}
    plain_ = lambda kind, name: any(_fits(x).fullmatch(name) for k, x in says if k == kind)
    return [kind for kind, found in LISTED.items() if found.search(REMARK.sub("", text)) and all(plain_(kind, x) for x in names[kind])]


def rows(file, top, did):
    """What `file` did, by `did`."""
    report, checks, code, said, out, came = did
    text, tests = (top / file).read_text(encoding="utf-8", errors="replace"), list(_tests(report or {}))
    says, found, noted = _says(text), [], {(x.get("worker", 0), x["start"]): x["steps"] for x in checks}
    steps = []  # the names of all that ran, also in a hook
    for title, _, line, test in tests:
        last = (test.get("results") or [{}])[-1]
        mine = noted.get((last.get("workerIndex", 0), last.get("startTime")))
        steps += [s.get("title", "") for s in _flat(_last_steps(test) if mine is None else mine) if s.get("kind", "step") == "step"]
        some = _rows(title, line, test, file, top, mine)
        if any(r["ok"] for r in some) and (why := _unseen(test, [t for *_, t in tests if t.get("status") != "skipped"], came)):
            some = [{**r, "ok": None, "unsure": True, "error": why} if r["ok"] else r for r in some]
        found += some
    if found:
        found += _silent(says, tests, steps)
    said, name = _lines(said), Path(file).name
    unsure = lambda why: {"step": name, "ok": None, "unsure": True, "error": why}
    if found and re.search(r"\.only\s*\(", REMARK.sub("", text)):
        found.append(unsure("it has an .only, so other tests may have been left out"))
    if found:
        found += [unsure(f"it makes a {kind} from a list, and the report has none of them: was the list empty?") for kind in _listed(text, says, tests, steps)]
    if not text.strip():
        found = [unsure("the file is empty")]
    elif not found and report is not None:
        broken = (report.get("errors") or [None])[0]
        found = [{"step": name, "ok": False, **_said(broken, file, top)} if broken and "No tests found" not in str(broken.get("message")) else unsure("there is no step in the file")]
    elif code and all(r["ok"] is not False for r in found) and not any(NO_BROWSER.search(" ".join(r.get("lines", []))) for r in found):
        at = next((n for n, x in enumerate(said) if FAULT.match(x.strip())), max(0, len(said) - 1))
        if report is None and (missing := next((x for x in said if NO_RUNNER.search(x)), code in (127, 9009))):
            found.append(unsure(f"the program that walks the steps does not start here; is it installed? ({missing if missing is not True else said[at] if said else code})"))
        else:
            why = plain([said[at]]) if said else "it printed nothing"
            found.append({"step": name, "ok": False, "error": why if report is None else f"the command ended with {code}: {why}", "where": file, "lines": [x.strip() for x in said[at:at + LINES]]})
    elif not found:
        found = [unsure("the steps left no report; with Playwright, add --reporter=line,json to \"walk\"")]
    if not any(r.get("picture") for r in found) and (last := max((p for p in Path(out).rglob("*") if p.suffix.lower() in PICTURES), key=lambda p: p.stat().st_mtime_ns, default=None)):
        next((r for r in found if r["ok"] is False), found[-1])["picture"] = str(last)
    return [{"file": file, **row} for row in found]


def verdict(rows):
    """PASS only when each step is ok. PARTLY: some were not walked, the others are ok. FAIL: one is broken. Else nobody could judge it."""
    if any(r["ok"] is False for r in rows):
        return "FAIL"
    if any(r.get("unsure") for r in rows) or not any(r["ok"] for r in rows):
        return "UNJUDGED"
    return "PASS" if all(r["ok"] for r in rows) else "PARTLY"


def why(rows):
    """The one line that goes with the verdict."""
    if verdict(rows) == "PARTLY":
        left = [r for r in rows if r["ok"] is None]
        return "walked, but for: " + "; ".join(f"{r['step']} ({r['error']})" for r in left[:3]) + f"; and {len(left) - 3} more" * (len(left) > 3)
    first = next((r for wanted in (lambda r: r["ok"] is False, lambda r: r.get("unsure"), lambda r: r["ok"] is None) for r in rows if wanted(r)), None)
    return f"{first['step']}: {first['error']}" if first else ""


def text(v):
    """The walk in lines for a person: each step, the reason and the place of a broken one, its picture."""
    out = []
    for r in v["steps"]:
        word = "UNJUDGED" if r.get("unsure") else {True: "ok", False: "BROKEN", None: "not walked"}[r["ok"]]
        out.append(f"  {word}: {r['file']}: {r['step']}" + (f" ({r['s']} s)" if "s" in r else "") + (f": {r['error']}" if r.get("error") else ""))
        out += [f"    at {r['where']}"] if r.get("where") else []
        out += [f"    | {x}" for x in r.get("lines", []) if x.strip() != r.get("error")]
        out += [f"    picture: {r['picture']}"] if r.get("picture") else []
    return out
