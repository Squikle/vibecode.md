"""The spawn gate's `memory` rule (`role_gate.py`): no fresh agent while this machine is short of free memory. A file of
its own: an upgrade keeps a file the project edited, and a gate that imports a name such a file lacks runs no rule."""
import ctypes
import subprocess
import sys


class MemoryStatus(ctypes.Structure):  # Windows' MEMORYSTATUSEX; `commit_free`: the commit limit minus the committed
    _fields_ = [("size", ctypes.c_uint32), ("load", ctypes.c_uint32)] + [(n, ctypes.c_uint64) for n in (
        "ram", "ram_free", "commit", "commit_free", "virtual", "virtual_free", "extended")]


def free_gb():
    """The memory this machine can still give, in GB; None: it did not say. Windows: free commit memory. macOS: its own
    free percentage (what `memory_pressure` prints and the system acts on) of all memory."""
    try:
        if sys.platform == "darwin":
            whole, percent = subprocess.run(["/usr/sbin/sysctl", "-n", "hw.memsize", "kern.memorystatus_level"],
                                            capture_output=True, text=True, timeout=1).stdout.split()
            return int(whole) * int(percent) / 100 / 2**30
        m = MemoryStatus(size=ctypes.sizeof(MemoryStatus))
        return m.commit_free / 2**30 if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)) else None
    except (AttributeError, OSError, ValueError, subprocess.SubprocessError):
        return None


MIN_FREE_GB = 5  # roles.json `min_free_gb` sets another, 0 none


def r_memory(reg, c, facts, seen):
    """No fresh agent under MIN_FREE_GB of free memory: each is a process more, and a machine out of memory stands still.
    A machine that does not say its number: no rule."""
    least = reg.get("min_free_gb", MIN_FREE_GB)
    if c["session"] or not least or (free := facts.free_gb()) is None:
        return None
    seen["free_gb"] = [int(free * 10) / 10, least]  # cut, not rounded: 4.99 never reads "5.0, under 5"
    if free >= least:
        return None
    return (f"{seen['free_gb'][0]} GB of memory free, under {least}",
            "start nothing new, wait for an agent to end or stop one (the owner's limit: `min_free_gb` in roles.json)")
