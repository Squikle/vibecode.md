"""What stands still is told to the coordinator once, all that is new in one message, and again only as a new case.

The looking is `watch/look.py`. It writes the watch's own files, so this rule writes, unlike the others. A finding that is over or quiet
is not named here, so the tick forgets its key (`:page`), and it is told anew when it is back."""
from tick import facts, run
from watch import look as watch

RULE = "watch"
QUIET = 'What you know of: kit watch quiet <key> --until <date> --why "<reason>"'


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
    fresh = [key for key in due if key not in told and key not in again and key not in riding]
    out = [{"key": key, "what": due[key]["what"], "act": None} for key in told]
    out += [{"key": key, "what": act["what"], "act": ("tell", act["text"])} for key, act in again.items()]
    if not fresh or batches.away or nobody:  # nobody can hear it now: it waits
        return out
    lines = [f"[{due[key]['key']}] {due[key]['what']}" for key in fresh]
    text = "The watch found:\n" + "\n".join(f"- {x}" for x in lines) + f"\n{QUIET}"
    first, *others = fresh  # the first one carries the message for all of them
    return [*out, {"key": first, "what": "; ".join(lines), "act": ("tell", text), "with": others}]
