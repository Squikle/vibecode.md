"""What stands still is told to the coordinator, all that is new in one message. What still stands `REPEAT_S` later is told again, all of
it in one message, until it is over or somebody marked it as seen to (`kit watch quiet`).

The looking is `watch/look.py`. It writes the watch's own files, so this rule writes, unlike the others. A finding that is over or quiet
is not named here, so the tick forgets its key (`:page`), and it is told anew when it is back."""
from tick import facts, run
from watch import look as watch
from watch.eyes import REPEAT_S, stood

RULE = "watch"


def look(batches, engine, now):
    due = {f"watch:{x['key']}:{x['mark']}:page": x for x in watch.look(batches, now) if x["tell"] and not x["quiet"]}
    told = [key for key in due if (batches.acts.get(key) or {}).get("done")]
    # A message that did not go out goes as it was, for others stand in it too (`with`), also when its own finding is over by now. Given
    # up, it holds them back no longer: they go into the next one. With no coordinator it is dropped, for the tick would count it as told:
    # what still stands is told anew to the next one.
    nobody = not batches.away and facts.coordinator(batches) is None
    again = {} if nobody else {key: act for key, act in batches.acts.items() if key.startswith(f"{RULE}:") and act.get("text") and not act["done"]
             and (key in due or act["tries"] < run.TRIES)}
    riding = run.riding(batches.acts, RULE)
    # When each was told last; one that was given up counts from its first try. While a message is on its way, no second one goes out beside it.
    heard = {key: x["told"] for key, x in due.items() if "told" in x}
    heard |= {key: facts.seconds(act["at"]) for key in due if (act := batches.acts.get(key)) and (act["done"] or act["tries"] >= run.TRIES)}
    fresh = [key for key in due if key not in heard and key not in again and key not in riding]
    late = any(stood(at, now, due[key]["awake"]) >= REPEAT_S for key, at in heard.items())
    still = list(heard) if late and all(act["tries"] >= run.TRIES for act in again.values()) else []
    out = [{"key": key, "what": due[key]["what"], "act": None} for key in told]
    out += [{"key": key, "what": act["what"], "act": ("tell", act["text"])} for key, act in again.items()]
    if not fresh and not still or batches.away or nobody:  # nobody can hear it now: it waits
        return out
    lines = [f"[{due[key]['key']}] {'still: ' * (key in still)}{due[key]['what']}" for key in [*fresh, *still]]
    text = "The watch found:\n" + "\n".join(f"- {x}" for x in lines) + f"\n{facts.QUIET}"
    # The first one carries the message for all of them. What was told has its key already, so a key of these two hours does it.
    first, *others = [*(fresh or [f"{RULE}:again:{int(now // REPEAT_S)}:page"]), *still]
    return [*out, {"key": first, "what": "; ".join(lines), "act": ("tell", text), "with": others}]
