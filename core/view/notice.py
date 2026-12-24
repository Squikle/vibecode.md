"""A notice of the system when something new waits on the owner: once for each thing, one notice for all of a page. Off with the
setting `notice`."""
import os
import shutil
import sys
from datetime import datetime, timedelta

import common
from view.now import stamp, unmarked, waits

FEW = 3
LONGEST = timedelta(days=1)           # a silence that ends later than this was written by mistake
OFF = ("off", False)
MAC = ["-e", "on run argv", "-e", "display notification (item 2 of argv) with title (item 1 of argv)", "-e", "end run"]
# Words come from the environment: nothing in them can become a command. The name is that of a program every Windows has.
WINDOWS = """$t = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]
$x = $t::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02); $s = $x.GetElementsByTagName('text')
$null = $s.Item(0).AppendChild($x.CreateTextNode($env:KIT_TITLE)); $null = $s.Item(1).AppendChild($x.CreateTextNode($env:KIT_TEXT))
$t::CreateToastNotifier('{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe').Show([Windows.UI.Notifications.ToastNotification]::new($x))"""


def update(f, name, send=None):
    """Tells what waits and was not told before. With the setting off it is only noted down, so that switching it on tells no old things."""
    path = common.work() / "kit" / "noticed.json"
    told, now = common.read(path) or [], {key: unmarked(text) for key, _, text in waits(f)}
    until, clock = stamp(common.window()["quiet"]), datetime.now()
    silent = until and clock < until <= clock + LONGEST     # the owner's window tells it. Not noted down: what still waits after it is told then
    new = [key for key in now if key not in told and not silent]
    keep = [*(key for key in told if key in now or f["partial"]), *new]         # what cannot be read now is not told again tomorrow
    if keep != told:
        common.write(path, keep)                            # first: a notice that fails is not tried at every tick
    if new and common.owner("notice") not in OFF:
        more = [f"and {len(new) - FEW} more, see the page"] if len(new) > FEW else []
        (send or show)(f"{name}: waits on you", "\n".join([*(now[key] for key in new[:FEW]), *more]))


def show(title, text):
    if common.WIN:
        import base64
        code = base64.b64encode(WINDOWS.encode("utf-16-le")).decode()
        done = common.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", code], 30, env={**os.environ, "KIT_TITLE": title, "KIT_TEXT": text})
    elif sys.platform == "darwin":
        done = common.run(["osascript", *MAC, title, text], 30)
    elif shutil.which("notify-send"):
        done = common.run(["notify-send", "--", title, text], 30)
    else:
        return
    if done.returncode:
        raise OSError((done.stderr or done.stdout).strip()[-200:] or f"exit {done.returncode}")
