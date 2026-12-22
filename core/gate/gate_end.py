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

KILL_ON_CLOSE, EXTENDED_LIMITS = 0x2000, 9
JOB = []  # the job's handle, open as long as this process lives


def tie() -> None:
    if not core.WINDOWS:
        atexit.register(core.end_left)
        for name in (signal.SIGTERM, signal.SIGHUP):
            if signal.getsignal(name) == signal.SIG_DFL:  # `nohup` ignores the second: it stays so
                signal.signal(name, signal.default_int_handler)
    elif not JOB and not job():
        print(f"gate: no job object (error {ctypes.get_last_error()}): killed by its pid, this gate would leave its "
              "commands running; end it with `kit gate cancel`", file=sys.stderr)


def job() -> bool:
    class Limits(ctypes.Structure):  # JOBOBJECT_EXTENDED_LIMIT_INFORMATION
        _fields_ = [("times", ctypes.c_int64 * 2), ("flags", ctypes.c_uint32), ("set", ctypes.c_size_t * 2),
                    ("count", ctypes.c_uint32), ("affinity", ctypes.c_size_t), ("classes", ctypes.c_uint32 * 2),
                    ("io", ctypes.c_uint64 * 6), ("memory", ctypes.c_size_t * 4)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateJobObjectW.restype = k32.GetCurrentProcess.restype = ctypes.c_void_p
    limits, handle = Limits(flags=KILL_ON_CLOSE), ctypes.c_void_p(k32.CreateJobObjectW(None, None))
    JOB.append(handle)
    return bool(handle and k32.SetInformationJobObject(handle, EXTENDED_LIMITS, ctypes.byref(limits), ctypes.sizeof(limits))
                and k32.AssignProcessToJobObject(handle, ctypes.c_void_p(k32.GetCurrentProcess())))
