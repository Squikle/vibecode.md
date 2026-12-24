"""The contrast lens: `{"items": [{"key", "text", "px", "bold", "computed", "ink", "off"}]}`. A page's text by its computed colour
over the ground measured in the picture (WCAG AA: 4.5, large text 3). Text drawn on a canvas has no computed colour: its ink is
measured in a crop of the picture, against its ground. A control that is switched off is let be.
"""
SEV = {"S1": 0, "S2": 1, "S3": 2}


def analyse(run: dict) -> dict:
    out = []
    for it in run["items"]:
        large = it.get("px", 0) >= 24 or (it.get("bold") and it.get("px", 0) >= 18.66)
        floor = 3.0 if large else 4.5
        value = it.get("computed") if it.get("computed") is not None else it.get("ink")
        if value is None or value >= floor or it.get("off"):
            continue
        if it.get("computed") is None:   # canvas text: only its ink, measured off the pixels (no computed colour)
            sev = "S2" if value < 3.0 else "S3"
        else:
            sev = "S1" if value < 3.0 and not large else "S2"
        out.append({"sev": sev, "what": "low contrast", "key": it["key"], "worst": round(value, 2), "unit": ":1",
                    "detail": f"'{(it.get('text') or '')[:24]}' {it.get('px')}px {'computed' if it.get('computed') is not None else 'ink'}"
                              f" {it.get('fg', '')} on {it.get('bg', '')}, needs {floor:g}", "boxes": [it["box"]] if it.get("box") else []})
    same = {}  # one style is one finding, however many texts wear it
    for f in out:
        old = same.setdefault((f["key"], f["worst"], f["sev"]), dict(f, n=0, boxes=[]))
        old["n"] += 1
        old["boxes"] += f["boxes"]
    return {"lens": "contrast", "items": len(run["items"]), "findings": sorted(same.values(), key=lambda f: (SEV[f["sev"]], f["worst"]))}
