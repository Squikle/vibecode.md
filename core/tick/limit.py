"""How much of the usage limit is gone. The number comes from the pacer, a program beside the coding tool's own plugins: the
tick asks it every ten minutes at most and never waits for its answer. No pacer, or no answer for an hour: no number, and
work goes on. Only a window that was full stays full until it begins anew, for in between its percent cannot fall. The rule `open`
asks here whether something new may start; what runs goes on to its end."""
import contextlib
import json
import os
import re
import sys
import time
from pathlib import Path

import common

ASK_S, OLD_S = 10 * 60, 60 * 60
WAIT_S = 60  # so long nothing starts while the first number after a gap is on its way
LONGEST_S = 7 * 86400  # no window lasts longer
ONCE_S = 86400  # so long the page says that there is no number
SLOW = ("SLOW", "HOLD", "LIMITED")  # the pacer's words for "slow down"
SPANS = (("h5", "5-hour"), ("d7", "weekly"))
UNKNOWN = "How much of the usage limit is gone is not known here, so work goes on and does not stop before it"
WRONG = "If your account shows that the limit is free again, delete .work/kit/limit.txt, and work goes on"  # at 100 % no `stop_at` lets anything through


def pacer():
    """Where it stands, or None: another coding tool has none, and a copy in the temp folder leaves it alone, for it asks the owner's OpenCode."""
    if common.settings()["engine"] != "opencode":
        return None
    try:
        common.engine().refuse_from_temp()
    except common.Refused:
        return None
    own = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "opencode"
    at = own / "plugins" / "pacer" / "pacer.py"
    return at if at.is_file() else None


def ask(now):
    """Asks for a new number when it is time, in the background: True when it did."""
    at = _file()
    if not pacer() or at.is_file() and 0 <= now - at.stat().st_mtime < ASK_S:
        return False
    had = _said()
    try:
        common.write(at, json.dumps(had) + "\n" if had else "")  # the newest answer stays until the next one is there
    except common.Refused:  # Windows: the one asked before hangs and still holds it. No second one beside it
        return False
    common.detach([sys.executable, "-I", "-X", "utf8", pacer(), "status", "--json"], log=at)
    return True


def known(now):
    return bool(_spans(now))


def stops(now=None):
    """Why nothing new starts, and until when; None: it may."""
    now = time.time() if now is None else now
    spans, most = _spans(now), common.owner("stop_at")
    if not spans and pacer() and _file().is_file() and 0 <= now - _file().stat().st_mtime < WAIT_S:
        return "how much of the usage limit is gone is being asked just now, so nothing new starts for a minute"
    if full := [x for x in spans if x[0] >= most]:
        gone, reset, name = max(full, key=lambda x: x[1] or float("inf"))
        at = _said()["at"]
        old, out = ("", "") if 0 <= now - at < OLD_S else (f" (the newest number is of {_clock(at, now)})", f". {WRONG}")
        return f"{int(gone)} % of the {name} usage limit is gone{old}, so nothing new starts until {_clock(reset, now)}; what runs goes on to its end{out}"
    if spans and common.owner("pace") == "on" and (said := _said()).get("mode") in SLOW:
        which = SPANS[str(said.get("why")).startswith("week")][1]
        return f"the usage limit goes too fast ({said.get('why')}), so nothing new starts until the pacer allows it again, at the latest " \
               f"{_clock(next((x[1] for x in spans if x[2] == which), None), now)}; what runs goes on to its end"
    return None


def _spans(now):
    """[(percent, when it begins anew, its name)]; [] without a number. A window that has begun anew since is empty. The limit of
    one model counts when the builders run on it; when that one begins anew the pacer does not say."""
    said, out = _said(), []
    if not said:
        return out
    for key, name in SPANS:
        if isinstance(one := said["usage"].get(key), dict) and _number(one.get("pct")):
            reset = one.get("reset") if _number(one.get("reset")) else None
            out.append((0, None, name) if reset and reset <= now else (one["pct"], reset, name))
    if not 0 <= now - said["at"] < OLD_S:
        most = common.owner("stop_at")
        return [x for x in out if x[0] >= most and x[1] and x[1] - now <= LONGEST_S]
    alone = said["usage"].get("scoped")
    return out + [(gone, None, f"weekly {name}") for name, gone in (alone.items() if isinstance(alone, dict) else ()) if _number(gone) and _builds(name)]


def _builds(name):
    """Do the builders run on the model that the plan calls by this name, as `Opus`?"""
    from roles import roles
    with contextlib.suppress(common.Refused, KeyError):
        model = roles.table(common.home())["builder"]["model"]
        return (re.match("[a-z]+", name.lower()) or [""])[0] == re.match("[a-z]*", model)[0]
    return False


def _number(x):
    return type(x) in (int, float)


def _said():
    """The pacer's newest good answer, or None."""
    for line in reversed((common.read(_file()) or "").splitlines()):
        with contextlib.suppress(ValueError, KeyError, TypeError):
            said = json.loads(line)
            if said["ok"] and _number(said["at"]) and isinstance(said["usage"], dict):
                return said
    return None


def _file():
    return common.work() / "kit" / "limit.txt"


def _clock(at, now):
    if not at:
        return "its window begins anew"
    day, today = (time.localtime(round(x / 60) * 60) for x in (at, now))
    return time.strftime("%H:%M" if day[:3] == today[:3] else "%Y-%m-%d %H:%M", day)
