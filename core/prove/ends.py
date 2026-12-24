"""A program and all that it starts, ended as a whole. On macOS and Linux that is its process group. Windows knows a parent only by its
number, so there it runs in a job object, which holds each process begun in it and ends them when its last handle closes: also when
`kit prove` itself is cut off. Nothing is ever looked for by a program's name."""
import contextlib
import os
import subprocess

import common

SLEEPS = 0x4  # CREATE_SUSPENDED: it starts nothing before it is in the job


class Whole:
    def __init__(self, args, **more):
        self.job = None
        if not common.WIN:
            self.proc = subprocess.Popen(args, start_new_session=True, **more)
            return
        self.proc = subprocess.Popen(args, creationflags=common.FLAGS | SLEEPS, **more)
        k32, ntdll, limits = _windows()
        self.job = k32.CreateJobObjectW(None, None)
        k32.SetInformationJobObject(self.job, 9, limits, 144)
        handle = k32.OpenProcess(0x0901, False, self.proc.pid)  # end it, put it into a job, let it go on
        k32.AssignProcessToJobObject(self.job, handle)
        ntdll.NtResumeProcess(handle)
        k32.CloseHandle(handle)

    def end(self):
        """Once: also what it left running."""
        if self.job:
            _windows()[0].CloseHandle(self.job)
        else:
            group(self.proc.pid)
        self.proc.kill(), self.proc.wait()


def group(pid):
    """Ends a program and what it started, by its number; Windows has done it by itself."""
    if not common.WIN:
        with contextlib.suppress(ProcessLookupError, PermissionError):  # refused: only ended ones are left in the group
            os.killpg(pid, 9)


def _windows():
    import ctypes
    k32, ntdll, handle = ctypes.WinDLL("kernel32"), ctypes.WinDLL("ntdll"), ctypes.c_void_p
    k32.CreateJobObjectW.restype = k32.OpenProcess.restype = handle
    k32.CreateJobObjectW.argtypes = handle, ctypes.c_wchar_p
    k32.SetInformationJobObject.argtypes = handle, ctypes.c_int, handle, ctypes.c_uint32
    k32.AssignProcessToJobObject.argtypes = handle, handle
    k32.CloseHandle.argtypes = ntdll.NtResumeProcess.argtypes = handle,
    return k32, ntdll, (ctypes.c_uint32 * 36)(0, 0, 0, 0, 0x2000)  # its extended limits: end all when the last handle closes
