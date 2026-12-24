"""`kit pulls close`: the one act here that others see. The reason goes out as the owner read it, once."""
import common
from branch import shared, state
from pulls import book, room, server, yes
from roles import owner


def close(n, reason, words):
    reason = reason.strip()
    if len(reason.split()) < 4:
        common.refuse("the reason is no sentence", "a friendly one: thanks, why not, and what would help", 2)
    if bad := next((c for c in reason if not c.isprintable() and c != "\n"), None):
        common.refuse(f"the reason holds a sign that nobody sees ({ascii(bad)})", "write it without", 2)
    with common.lock(f"pull-{n}"):
        pull = server.one(n, ",comments")
        if pull["state"] != "OPEN":
            print(f"#{n} is {str(pull['state']).lower()} on GitHub already. Nothing was sent")
            return 0
        job = state.of(book.job(n))
        if job and job["below"] not in ("merged", "closed"):
            common.refuse(f"#{n} was taken: {job['id']} is {job['below']}", f"kit drop {job['id']} first, on the owner's word")
        found = yes.need(n, words, pull["head"], reason)
        told = any(c.get("viewerDidAuthor") and yes.flat(str(c.get("body"))) == yes.flat(reason) for c in pull.get("comments") or [])
        server.close(n, reason, told)
        book.keep(n, closed={"head": pull["head"], "reason": reason, "words": found["text"], "at": shared.now()})
        book.settled(n)
        room.forget(n)
    print(f"CLOSED #{n}{' (the reason stood there already)' * told}. Sent, word for word:\n{reason}{owner._whole(found)}")
    return 0
