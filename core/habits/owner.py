"""What was said to the owner by a number or a short name that they must look up."""
import re

NUMBERED = re.compile(r"\b(?:items?|findings?|rows?|rules?) #?\d+", re.I)
QUOTED = re.compile(r'"[^"\n]{2,}"|\u201c[^\u201d\n]{2,}\u201d')  # the words themselves stand beside it
TICKED = re.compile(r"`([^`\n]+)`")
SLUG = re.compile(r"(?!aria-|data-)[a-z][a-z0-9]*(?:-[a-z0-9]+)+")
TAG = re.compile(r"\[[a-z0-9._-]+\]")
# a bare number of three digits; no part of a path, a time, a range, 3,800 or 107/0
ROW = re.compile(r"(?<![\w~:/.,\\\u2013-])\d{3}(?![\w%]|-[a-z]|[.:,]\d|/\d{1,2}\b|/\d{4})(?:\*\*)?\)?(?:\s+(\S+)(?:\s+(\S+))?)?")
COUNT = re.compile(r"(?:\b(?:of(?: the| its| them| all)?|other|over|under|to|about|nearly|only)|\|)\s*(?:\*\*)?$", re.I)
VERBS = set("is was has needs gets does goes waits blocks merges passes fails lands ships stays takes adds its this as us yes".split())


def _many(word):
    word = (word or "").strip("*,.;:()").lower()
    return bool(re.fullmatch(r"[a-z]+s|ms|kb|mb|gb|tb|min|h|k|b|x|s|px|hz", word)) and word not in VERBS


def by_number(text):
    """Does it name a row, a finding or a job by its number or short name, with no words in quotes beside it?"""
    if QUOTED.search(text):
        return False
    if NUMBERED.search(text) or any(SLUG.fullmatch(x) for x in TICKED.findall(text)):
        return True
    text = TAG.sub(" ", TICKED.sub(" ", text))
    for m in ROW.finditer(text):
        first, second = m[1] or "", m[2]
        count = _many(first) or first.lower() == "of" or re.match(r"\(~?\d", first) or (
            first.lower() not in VERBS and "-" not in first and "'" not in first and _many(second))
        if not count and not COUNT.search(text[max(0, m.start() - 12):m.start()]):
            return True
    return False
