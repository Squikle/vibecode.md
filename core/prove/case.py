"""Runs some tests of one file by unittest or pytest, in the project's own Python, and writes down at once what became of each: what ends
the run half way takes no finished test along. It imports nothing of the kit.

  case.py <ask.json: ["unittest" | "pytest", <folder to run in>, <test file>, ["<Class.test>" | "<test>", ...]]> <out.jsonl>

A line of out: ["<test>", "began" | "green" | "red" | "skipped" | "ended", "<why>"]; "<Class>.*" stands for what is around the tests of a
class, "*" for the file, and its "ended" says that the run came to its end. A `why` begins as `runs.CHECK` wants it only where a check
failed in the test's own body."""
import importlib
import importlib.util
import json
import os
import sys
import unittest

LATE = "it did not begin: "


def why(error, test=None):
    """How it failed. `test`: the name of the test's own function; it is on the way to the error if that came out of the body."""
    way, at = set(), error.__traceback__
    while at:
        way.add(at.tb_frame.f_code.co_name)
        at = at.tb_next
    said, *more = str(error).strip().splitlines() or [""]
    if said.endswith("Traceback (most recent call last):"):  # what a program printed: its error says more
        said += " " + next((x for x in more if x[:1].strip()), "")
    own, check, kind = test in way, isinstance(error, AssertionError), type(error).__name__
    if own and check:
        kind = "" if said.startswith("assert ") else "AssertionError"  # pytest's words need no name
    return "outside its body: " * (not own and bool(test or check)) + ": ".join(x for x in (kind, said) if x)


def by_unittest(note, file, names):
    def name(test):
        if not isinstance(test, unittest.TestCase):  # `setUpClass (test_m.T)`, `tearDownModule (test_m)`
            step, _, at = test.id().partition(" (")
            return at.rstrip(")")[len(module) + 1:] + ".*" if step.endswith("Class") else "*"
        test = getattr(test, "test_case", test)  # that of a subtest
        return f"{type(test).__qualname__}.{test._testMethodName}"

    class Seen(unittest.TestResult):
        def startTest(self, test):
            note(name(test), "began")

        def stopTest(self, test):
            note(name(test), "ended")

        def addSuccess(self, test):
            note(name(test), "green")

        def addError(self, test, err):
            own = name(test).rpartition(".")[2] if isinstance(test, unittest.TestCase) else None
            note(name(test), "red", LATE * test.id().startswith("setUp") + why(err[1], own))

        addFailure = addError

        def addSubTest(self, test, subtest, err):
            if err is not None:
                self.addError(test, err)

        def addSkip(self, test, reason):
            note(name(test), "skipped", reason)

        def addExpectedFailure(self, test, err):
            note(name(test), "skipped", "it is expected to fail")

        def addUnexpectedSuccess(self, test):
            note(name(test), "red", "it was expected to fail")

    top, module = os.path.split(os.path.abspath(file)[:-3])
    while os.path.isfile(os.path.join(top, "__init__.py")):
        top, up = os.path.split(top)
        module = up + "." + module
    sys.path.insert(0, top)
    suite = unittest.TestSuite()
    try:
        held = importlib.import_module(module)
    except unittest.SkipTest as e:
        note("*", "skipped", str(e))
    except BaseException as e:
        note("*", "red", LATE + why(e))
    else:
        for one in names:
            try:
                suite.addTest(unittest.defaultTestLoader.loadTestsFromName(one, held))
            except Exception as e:  # a class that is no test of its own
                note(one, "red", LATE + why(e))
        suite.run(Seen())
    note("*", "ended")


def by_pytest(note, file, names, temp):
    import pytest

    def name(item):
        own = getattr(item, "originalname", None) or item.name
        return f"{item.cls.__qualname__}.{own}" if getattr(item, "cls", None) else own

    class Seen:
        @pytest.hookimpl(trylast=True)
        def pytest_collection_modifyitems(self, items):
            items[:] = [x for x in items if name(x) in names]

        @pytest.hookimpl(tryfirst=True)
        def pytest_runtest_protocol(self, item):
            note(name(item), "began")

        @pytest.hookimpl(hookwrapper=True, tryfirst=True)
        def pytest_runtest_makereport(self, item, call):  # also for each subtest
            report, error = (yield).get_result(), call.excinfo and call.excinfo.value
            if hasattr(report, "wasxfail"):
                note(name(item), "skipped", "it is expected to fail")
            elif not report.passed:
                note(name(item), "red" if report.failed else "skipped", "it was expected to fail" if not error else why(error, name(item).rpartition(".")[2]) if report.failed else str(error))
            elif report.when == "teardown":
                note(name(item), "green")
            if report.when == "teardown":
                note(name(item), "ended")

    alone = ["-n", "0"] if importlib.util.find_spec("xdist") else []
    if pytest.main([file, "-q", "--maxfail=0", "-p", "no:cacheprovider", "--basetemp", temp, *alone], plugins=[Seen()]) in (0, 1, 5):
        note("*", "ended")


if __name__ == "__main__":
    here = os.path.dirname(os.path.abspath(__file__))
    sys.path[:] = [p for p in sys.path if os.path.abspath(p or ".") != here]  # `found`, `runs` are names a project may have too
    with open(sys.argv[1], encoding="utf-8") as ask, open(sys.argv[2], "a", encoding="utf-8", buffering=1) as out:
        how, folder, *rest = json.load(ask)
        sys.path.insert(0, folder)
        say = lambda name, word, why="": out.write(json.dumps([name, word, why]) + "\n")
        by_pytest(say, *rest, sys.argv[2] + ".tmp") if how == "pytest" else by_unittest(say, *rest)
