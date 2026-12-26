"""`main` moved, also without `kit merge` (a commit of docs, a pull): the notes and the owner's app follow. Each only where it
is set up, and only when what it was built from is not `main`. After a merge both are on their way already, and each of the
two commands then finds nothing to do. A build of the notes that broke off is said here once, and so is what it left for somebody, and a
start of the app that failed: nobody sees it. While it stands, `watch` says it again."""
import hashlib
import re

import common
from tick import facts

RULE = "moved"
TRY_S = 4 * 60 * 60  # one that was killed on its way says nothing and leaves things as they were: asked for once more


def look(batches, engine, now):
    head, out, turn = batches.main_head, [], int(now // TRY_S)
    if not head:
        return out
    notes = facts.record("kit/vault.json") if facts.has("vault") else {}
    if notes.get("rev") and not head.startswith(notes["rev"]):
        out.append({"key": f"{RULE}:-:{head[:12]}:vault:{turn}", "what": "the notes follow main", "act": ("kit", "vault", "build", "--later")})
    if error := notes.get("error"):
        text = f"The notes of the project are not up to date, their build broke off: {facts.plain(error)}. Once that is mended: kit vault build"
        out.append({"key": f"{RULE}:-:{hashlib.sha256(error.encode()).hexdigest()[:8]}:error", "what": text, "act": ("tell", text)})
    if left := sorted(map(str, [*(notes.get("conflicts") or []), *(notes.get("misses") or [])])):
        text = f"The last build of the project's notes left {len(left)} for somebody: {facts.some([*map(facts.plain, left)])}. Which, why and what to do: kit vault status"
        out.append({"key": f"{RULE}:-:{hashlib.sha256(repr(left).encode()).hexdigest()[:8]}:left", "what": text, "act": ("tell", text)})
    if facts.has("app") and (common.home() / ".kit" / "app.json").is_file():
        app = facts.record("app/state.json")
        if head not in (app.get("head"), app.get("failed")):
            out.append({"key": f"{RULE}:-:{head[:12]}:app:{turn}", "what": "the owner's app follows main", "act": ("kit", "app", "kick")})
        if failed := _app_failed():
            why, text = failed
            out.append({"key": f"{RULE}:-:{hashlib.sha256(why.encode()).hexdigest()[:8]}:failed", "what": text, "act": ("tell", text)})
    return out


def _app_failed():
    """(the reason, what to say) when the last start of the app failed, or its settings cannot be read; None: it runs, or it does not follow `main`
    here. The reason names no commit and no number of the app's last line, a time or a port: the next merge that fails so is the same case."""
    from app import follow  # not on top: it adds its folder to the path, and `follow/` has its name
    place = follow.Place(common.project(), common.home() / ".kit" / "app.json", common.work() / "app")
    try:
        conf, last = follow.settings(place), follow.state(place)
    except follow.Wrong as e:
        why = facts.plain(e.why)
        return why, f"The owner's app does not restart after a merge: {why}; fix: {e.fix}. Then: kit app run"
    if not conf or not conf["follows"] or last.get("word") != "fail":
        return None
    why, line = facts.plain(last.get("why") or "no reason noted"), "".join(facts.plain(x)[:160] for x in (last.get("tail") or [])[-1:])
    said = f'{why}, its last line: "{line}"' if line else why
    return f"{why} {re.sub('[0-9]+', '', line)}", (f"The owner's app did not start with {(last.get('head') or '')[:8]}, so what was merged last does not run: {said}. "
            "What runs now: kit app status. Once that is mended: kit app run")
