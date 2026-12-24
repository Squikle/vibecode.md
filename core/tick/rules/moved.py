"""`main` moved, also without `kit merge` (a commit of docs, a pull): the notes and the owner's app follow. Each only where it
is set up, and only when what it was built from is not `main`. After a merge both are on their way already, and each of the
two commands then finds nothing to do. A build of the notes that broke off is said once, and so is what it left for somebody: nobody
sees it."""
import hashlib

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
        text = f"The notes of the project are not up to date, their build broke off: {error}. Once that is mended: kit vault build"
        out.append({"key": f"{RULE}:-:{hashlib.sha256(error.encode()).hexdigest()[:8]}:error", "what": text, "act": ("tell", text)})
    if left := sorted(map(str, [*(notes.get("conflicts") or []), *(notes.get("misses") or [])])):
        text = f"The last build of the project's notes left {len(left)} for somebody: {facts.some(left)}. Which, why and what to do: kit vault status"
        out.append({"key": f"{RULE}:-:{hashlib.sha256(repr(left).encode()).hexdigest()[:8]}:left", "what": text, "act": ("tell", text)})
    if facts.has("app") and (common.home() / ".kit" / "app.json").is_file():
        app = facts.record("app/state.json")
        if head not in (app.get("head"), app.get("failed")):
            out.append({"key": f"{RULE}:-:{head[:12]}:app:{turn}", "what": "the owner's app follows main", "act": ("kit", "app", "kick")})
    return out
