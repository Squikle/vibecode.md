"""What `kit test` starts in the project's own Python in place of `-m unittest` or `-m pytest`:
`start.py <end file> <module> <its args>`.

The end file is written when Python itself comes to its end. So a run that something stopped in the middle (`os._exit`, a
crash) cannot pass for a finished one, whatever it printed before. In it: how many tests were skipped whole. unittest's own
`skipped=` counts a skipped part of a test and a skipped class too, so it does not say whether a test ran."""
import os
import sys

if sys.path and os.path.realpath(sys.path[0]) == os.path.realpath(os.path.dirname(__file__)):
    sys.path[0] = os.getcwd()  # as `-m` has it: this folder's modules are not the project's

import atexit  # noqa: E402
import runpy  # noqa: E402
import unittest  # noqa: E402

END, MODULE = sys.argv[1:3]
del sys.argv[1:3]
ME, WHOLE, ADD_SKIP = os.getpid(), [], unittest.TestResult.addSkip


def counted(self, test, reason):
    if isinstance(test, unittest.TestCase) and not isinstance(test, unittest.case._SubTest):
        WHOLE.append(test.id())
    ADD_SKIP(self, test, reason)


def ended():
    if os.getpid() == ME:  # a fork of the run ends too
        with open(END, "w", encoding="utf-8") as file:
            file.write(str(len(WHOLE)))


unittest.TestResult.addSkip = counted
atexit.register(ended)
runpy.run_module(MODULE, run_name="__main__", alter_sys=True)
