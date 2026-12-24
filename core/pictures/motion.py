"""The motion lens: the animations a surface ran (`getAnimations()`), checked against the project's own times and curves.

A run is `{"surface", "anims": [{"phase": "open" | "close", "target", "prop", "ms", "delay", "ease", "loop", "step"}]}`; `ease`
is the effect's easing, or its first keyframe's for a CSS animation (whose effect easing is `linear`).
"""
import re

LOOPS = ("spin", "pulse", "sweep", "busy", "bar", "shimmer", "blink", "caret")  # names that may run linear or long
LONG_MS = 400  # the ceiling for a large move; beyond it a surface feels slow
SEV = {"S1": 0, "S2": 1, "S3": 2}
PAIR = re.compile(r"""["']?--([\w-]+)["']?\s*:\s*(?:"([^"]+)"|'([^']+)'|([^;"'}\n]+))""")
TIME, CURVE = re.compile(r"(\d*\.?\d+)(ms|s)"), re.compile(r"cubic-bezier\([^)]*\)|linear\(.+\)|steps\([^)]*\)|linear|ease(?:-in)?(?:-out)?")


def tokens(said, times=(), eases=()):
    """The motion tokens: `{"times": {ms: [names]}, "eases": {normalised curve: name}}`. `said`: the text of a file that names
    them, as `--quick: 100ms` or `"--quick": "100ms"`, or a dict of the page's own. `times`, `eases`: how their names begin."""
    pairs = said.items() if isinstance(said, dict) else ((f"--{m[1]}", m[2] or m[3] or m[4]) for m in PAIR.finditer(said))
    out = {"times": {}, "eases": {}}
    for name, value in pairs:
        value, short = value.strip(), name[2:]
        if (time := TIME.fullmatch(value)) and (not times or short.startswith(tuple(times))):
            out["times"].setdefault(float(time[1]) * (1000 if time[2] == "s" else 1), []).append(name)
        elif CURVE.fullmatch(value) and (not eases or short.startswith(tuple(eases))):
            out["eases"][norm(value)] = name
    return out


def norm(ease: str) -> str:
    """One spelling per curve: no spaces, numbers as floats, the keywords as their cubic-bezier."""
    named = {"ease": "cubic-bezier(0.25,0.1,0.25,1)", "ease-in": "cubic-bezier(0.42,0,1,1)", "ease-out": "cubic-bezier(0,0,0.58,1)",
             "ease-in-out": "cubic-bezier(0.42,0,0.58,1)"}
    s = re.sub(r"\s+", "", (ease or "").strip().lower())
    s = named.get(s, s)
    return re.sub(r"-?\d*\.?\d+", lambda m: repr(float(m.group())).rstrip("0").rstrip("."), s)


def _loop(a: dict) -> bool:
    return bool(a.get("loop")) or any(w in (a.get("prop") or "").lower() or w in (a.get("target") or "").lower() for w in LOOPS)


def check(run: dict, tok: dict) -> dict:
    """Each animation: off-token time or curve, linear or overlong outside a loop, a bounce, a close slower than its open. A
    project that names no times, or no curves, is not measured by them. One that lasts 0 ms is seen by nobody. A curve is one
    finding however many places use it."""
    out, steps, curves = [], {}, {}
    for a in run["anims"]:
        ms, ease, key = a.get("ms") or 0, norm(a.get("ease") or ""), f"{a.get('phase')} {a.get('target')} {a.get('prop')}"
        if not ms:
            continue
        if a.get("step"):
            steps.setdefault(key, []).append(a["step"])
        if tok["times"] and not any(abs(ms - t) < 0.5 for t in tok["times"]):
            near = min(tok["times"], key=lambda t: abs(t - ms))
            out.append({"sev": "S2", "what": "off-token time", "key": key, "worst": ms, "unit": "ms",
                        "detail": f"nearest {tok['times'][near][0]} {near:g} ms"})
        if ease == "linear" and not _loop(a):
            curves.setdefault(("S2", "linear outside a loop", "linear"), []).append((ms, key))
        elif ease and ease != "linear" and tok["eases"] and ease not in tok["eases"]:
            curves.setdefault(("S2", "off-token curve", a["ease"]), []).append((ms, key))
        if ms > LONG_MS and not _loop(a):
            out.append({"sev": "S2", "what": "overlong", "key": key, "worst": ms, "unit": "ms", "detail": f"> {LONG_MS} ms"})
        m = re.match(r"cubic-bezier\(([^)]+)\)", ease)
        if m and any(float(v) > 1 or float(v) < 0 for v in m.group(1).split(",")[1::2]):
            curves.setdefault(("S3", "bounce", a["ease"]), []).append((ms, key))
    opens = {(a.get("target"), a.get("prop")): a.get("ms") or 0 for a in run["anims"] if a.get("phase") == "open"}
    for a in run["anims"]:
        o = opens.get((a.get("target"), a.get("prop")))
        if a.get("phase") == "close" and o and (a.get("ms") or 0) > o:
            out.append({"sev": "S3", "what": "close slower than open", "key": f"{a.get('target')} {a.get('prop')}",
                        "worst": a.get("ms"), "unit": "ms", "detail": f"open {o:g} ms"})
    for (sev, what, ease), used in curves.items():
        places = list(dict.fromkeys(key for _, key in used))
        out.append({"sev": sev, "what": what, "key": ease, "n": len(places), "places": places, "worst": max(used)[0], "unit": "ms", "detail": "; ".join(places[:3])})
        steps[ease] = [step for key in places for step in steps.get(key, [])]
    if any(steps.values()):  # every control was tried: the same animation again is no second finding
        out = [dict(f, steps=steps.get(f["key"], [])) for f in {(f["what"], f["key"]): f for f in out}.values()]
    out.sort(key=lambda f: (SEV[f["sev"]], -(f["worst"] or 0)))
    return {"lens": "motion", "surface": run.get("surface"), "anims": len(run["anims"]), "findings": out}
