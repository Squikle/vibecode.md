"""`kit design [<number or word>]`: the design rule sets."""
from pathlib import Path

import common
from design import shelf

HOW = "kit design [<number or word> | how | mistakes | defaults]"


def main(argv):
    words = argv[1:]
    if words[:1] in (["-h"], ["--help"]):
        print(f"{HOW}: the rule sets of design; one match prints its text, several their lines")
        return 0
    if any(w.startswith("-") for w in words):
        common.refuse(f"no option {words[0]!r}", HOW, 2)
    found, text = shelf.answer(Path(__file__).resolve().parent, words)
    if not found:
        common.refuse(f"no rule set for {' '.join(words)!r}; there are:\n{text}", HOW)
    print(text)
    return 0
