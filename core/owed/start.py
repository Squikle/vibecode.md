"""How code starts an agent that has no job: what holds a start, and the start itself."""
import common
from tick import facts, limit


def held(now):
    """Why nothing may start now, or ""."""
    from roles import start
    from tick.rules.open import DISK_GB
    if why := limit.stops(now):
        return why
    if (free := facts.free_gb()) < DISK_GB:
        return f"{int(free)} GB of disk free, under {DISK_GB}"
    try:
        start.room()
    except common.Refused as e:
        return e.why
    return ""


def begin(role, name, text):
    """Its chat. The same name again is the same chat, and the same text goes into it once."""
    from roles import roles, spawn
    entry = roles.table(common.home())[role]
    model, _ = spawn._model(role, entry, role, {"id": None}, None)
    return common.engine().start(role, name, text, name, model, entry.get("effort"))
