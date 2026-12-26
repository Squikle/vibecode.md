"""Runs the named tests of one file in a copy and says of each: `green`, `red: <why>` or `not run: <why>`. How a file is run is read
from the project: pytest or unittest in its own `.venv`, vitest from its `node_modules`."""
import json
import re
import sys
from pathlib import Path

import common
from pack import reading

RUN_S = 300  # for the tests of one file, on one side
WHY = 200
CASE = Path(__file__).with_name("case.py")
PYTHON_HOME = ("pyproject.toml", "pytest.ini", "setup.cfg", "setup.py", "tox.ini")
CONFIG = {"pytest.ini": "", "conftest.py": "", "pyproject.toml": "[tool.pytest", "setup.cfg": "[tool:pytest]", "tox.ini": "[pytest]"}
# How a reason begins where a check of the test failed in its own body. That alone is a proof, whatever else is new or odd stands as itself
CHECK = re.compile(r"AssertionError\b|assert |Failed: DID NOT RAISE")
ANSI = re.compile(r"\x1b\[[0-9;]*m")


class Runner:
    def __init__(self, copies, lane):
        self.copies = copies
        self.homes = [Path(x).resolve() for x in (lane, common.main_checkout(), common.main_tree()) if x and Path(x).is_dir()]  # where `.venv` and `node_modules` stand
        self.has_pytest, self.count = {}, 0

    def of(self, tree, file, names):
        """{name: outcome} of the tests `names` of `file` in the copy `tree`."""
        if not re.search(r"\.(py|[cm]?[jt]sx?)$", file):
            got = "not run: `kit prove` runs Python tests and vitest"
        else:
            text = (tree / file).read_text(encoding="utf-8", errors="replace")
            got = self.python(tree, file, names, text) if file.endswith(".py") else self.vitest(tree, file, text)
        return {name: got if isinstance(got, str) else got(name) for name in names}

    def own(self, name):
        """A file for one run. Not deleted and used again: Windows deletes none that a program holds, and one that was just ended lets go a moment later."""
        self.count += 1
        return self.copies.temp / f"{self.count}-{name}"

    # ---- Python
    def python(self, tree, file, names, text):
        up = _up(file)
        run = next((d for d in up if any((tree / d / x).is_file() for x in PYTHON_HOME)), "")
        python = next((str(p) for d in up if not run or d.startswith(run) or run.startswith(d) for home in self.homes for v in (".venv", "venv")
                       if (p := home / d / v / ("Scripts/python.exe" if common.WIN else "bin/python")).is_file()), sys.executable)
        src = tree / run / "src"
        more = {"PYTHONPATH": str(src)} if src.is_dir() else {}
        wants = bool(re.search(r"^\s*(?:import|from) pytest\b", text, re.M)) or any("." not in name for name in names) or any(
            (tree / d / x).is_file() and key in (tree / d / x).read_text(encoding="utf-8", errors="replace") for d in up for x, key in CONFIG.items())
        how = "pytest" if wants and self.pytest(python) else "unittest"
        if wants and how == "unittest" and any("." not in name for name in names):
            return f"not run: pytest is not installed in {python}"
        ask, out = self.own("ask.json"), self.own("case.jsonl")
        ask.write_text(json.dumps([how, str(tree / run), str(tree / file), names]), encoding="utf-8")
        code, said = self.copies.run([python, "-X", "utf8", CASE, ask, out], tree / run, RUN_S, more)
        got, at, done = {}, None, False
        for name, word, why in map(json.loads, out.read_text(encoding="utf-8").splitlines() if out.is_file() else ()):
            if word in ("began", "ended"):
                at, done = name if word == "began" else None, name == "*"
            else:
                got.setdefault(name, []).append((word, why))
        if at or code is None and not done:  # whatever it said before: a test, or what is around them, that was cut off shows nothing
            got[at or "*"] = [("red", f"no end in {RUN_S} s" if code is None else f"the run ended in it, exit {code}")]

        def of(name):
            if hits := [x for key in (name, name.rpartition(".")[0] + ".*", "*") for x in got.get(key, ())]:
                return _said(hits)
            return "not run: the run ended before it" if at else f"not run: {how} does not find it" if done else f"red: it did not begin: {_error(said, code)}"
        return of

    def pytest(self, python):
        if python not in self.has_pytest:
            self.has_pytest[python] = common.run([python, "-c", "import pytest"], 60, env=self.copies.env).returncode == 0
        return self.has_pytest[python]

    # ---- JavaScript
    def vitest(self, tree, file, text):
        if re.search(r"""from\s+["']@playwright/test["']""", text):
            return "not run: a browser test, it needs the running app"
        folders = [(d, real) for d in _up(file) if (tree / d / "package.json").is_file()
                   for real in [next((home / d / "node_modules" for home in self.homes if (home / d / "node_modules").is_dir()), None)] if real]
        run = next((d for d, real in folders if (real / "vitest/vitest.mjs").is_file()), None)
        if run is None:
            return "not run: no vitest in node_modules"
        for d, real in folders:
            self.copies.modules(tree, d, real.resolve(), self.homes)
        out = self.own("vitest.json")
        rel = file[len(run) + 1:] if run else file
        code, said = self.copies.run(["node", tree / run / "node_modules/vitest/vitest.mjs", "run", rel, "--reporter=json", f"--outputFile={out}"],
                                     tree / run, RUN_S, {"NO_COLOR": "1"})
        try:
            found = [x for x in json.loads(out.read_text(encoding="utf-8"))["testResults"] if Path(x.get("name") or tree / file) == tree / file]
        except (OSError, ValueError, KeyError):
            found = []
        if not found:
            return (f"not run: no end in {RUN_S} s" if code is None else "not run: vitest does not take this file" if "No test files found" in said
                    else f"red: it did not begin: {_error(said, code)}")
        spans, often = reading.test_spans(file, text), reading.test_names(text)
        parts = {name: HOLE.split(_plain(name))[::2] for name in spans}  # what of a title stands there as it is
        got, unsure, whole = {}, {name for name in spans if often[name] > 1}, ""
        for one in found:
            cases = one.get("assertionResults", [])
            if one.get("status") == "failed" and not any(x["status"] == "failed" for x in cases) or one.get("message"):
                whole = one.get("message") or "the file failed, none of its tests did"
            for case in cases:
                fits = {name: len("".join(x)) for name, x in parts.items() if re.fullmatch(".*".join(map(re.escape, x)), case.get("title", ""), re.S)}
                best = [name for name in fits if fits[name] == max(fits.values())]
                unsure.update(best[1:] and best)
                for name in best:
                    got.setdefault(name, []).extend(_case(case, file, *spans[name]))

        def of(name):
            if name in unsure:
                return "not run: two tests have this title"
            if name not in got:
                return f"red: it did not begin: {_cut(whole)}" if whole else "not run: vitest names no such test"
            return _said(got[name] + [("red", f"outside its body: {_cut(whole)}")] * bool(whole))
        return of


HOLE = re.compile(r"(%[sdifjoO#$%]|\$\{[^}]*\}|\$[\w.]+)")  # what `it.each` and a template fill in


def _plain(name):
    return re.sub(r"\\(.)", r"\1", name)


def _up(file):
    """The folders over a file, the nearest first; "" is the project's."""
    return ["" if p == Path(".") else p.as_posix() for p in Path(file).parents]


def _case(case, file, first, last):
    """What vitest says of one test, as `case.py` would. The trace tells whether an error came through the test's own lines."""
    if case["status"] != "failed":
        return [("green" if case["status"] == "passed" else "skipped", "")]
    out = []
    for said in case.get("failureMessages") or [""]:
        trace = re.findall(r"^\s+at (.*)", said.replace("\\", "/"), re.M)
        own = any(first <= int(n) <= last for x in trace for n in re.findall(re.escape(file) + r"[^\s:)]*:(\d+)", x))
        out.append(("red", "outside its body: " * (not own and bool(trace or CHECK.match(said))) + said))
    return out


def _said(hits):
    """The outcome of a test that ran more than once, as the rows of a table do: the worst; a check that failed before another error."""
    word, why = max(hits, key=lambda x: (("green", "skipped", "red").index(x[0]), bool(CHECK.match(x[1]))))
    return "green" if word == "green" else f"not run: skipped{f', {_cut(why)}' if why else ''}" if word == "skipped" else f"red: {_cut(why)}"


def _cut(text):
    line = next((x.strip() for x in ANSI.sub("", text or "").split("\n") if x.strip()), "no reason given")
    return line if len(line) <= WHY else line[:WHY - 4] + " ..."


def _error(said, code):
    """What a run that gave no result died of."""
    said = ANSI.sub("", said)
    line = re.search(r"^E\s{2,}(\S.*)", said, re.M) or re.search(r"^\s*(\w*(?:Error|Exception)\b.*)", said, re.M) or re.search(r"(\S.*)\s*\Z", said)
    return _cut(line[1]) if line else f"exit {code}"
