"""The end of a gate ends every process it started (`gate.py run`), however it ends: done, Ctrl+C, killed by its pid.

- Windows: this process joins a job object, and so does each process it starts. The system ends the job's processes
  when the last handle to the job closes, which is with this process, so also after a kill that lets it run no code.
- Elsewhere: a stop signal (`kill <pid>`, a closed terminal) counts as Ctrl+C, which `gate_core.run` answers by ending
  its command's process group; `gate_core.end_left` ends the groups of the commands before it. Two things stay: a
  process that left its group (a daemon with a session of its own), and all of them after `kill -9`, when no code runs:
  `kit gate cancel` asks the gate to end first."""
import atexit
import ctypes
import signal
import sys

import gate_core as core
from common import one_job


def tie() -> None:
    if not core.WINDOWS:
        atexit.register(core.end_left)
        for name in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(name) == signal.SIG_DFL:  # `nohup` ignores the second: it stays so
                signal.signal(name, signal.default_int_handler)
    elif not one_job():
        print(f"gate: no job object (error {ctypes.get_last_error()}): killed by its pid, this gate would leave its "
              "commands running; end it with `kit gate cancel`", file=sys.stderr)
