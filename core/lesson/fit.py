"""Which lessons fit a job: those that share its rare words and its files. No model is asked, and few are given back."""
import math
import re
from collections import Counter

ASKED = 45  # the words that mark a job best; the rest of a long spec only adds noise
COMMON = 1.2  # a word that stands in every fifth lesson marks none of them
OFTEN = 0.5  # how much it counts that the job says a word again and again
DEEP = 6  # so many shared words count, so a long lesson does not win by its length
REST = 0.35  # what a word weighs that stands only in a lesson's story, not in its rule or its guard
FILE = 2.2  # a file, a command or a name in code: the same spot, not only the same subject
LEAST = 0.42  # of what the best match could be: below it a lesson only shares common words
ALIKE = 0.5  # two lessons that match the job by the same words are about one thing
CLOSE = 0.75  # of the best one's score: so near, the newer one speaks for it
STOP = set("""about above after again against all also always and any are because been before being below between both but
can cannot come could day days did does doing done down during each even every few first for from further get gets give
given goes gone had has have here his how into its itself just keep kept last least less like line lines made make many may
might more most much must name named names need needs never new next none nor not now off old once one only onto other our
out over own per read reads run runs said same say says see seen set she should show shows since some still such take taken
takes than that the their them then there these they this those three through too took two under until use used uses very
via was way well were what when where which while who why will with within without word words work works would write
written wrong yes yet you your time times file files thing things part parts today second third nothing cover covers move moves
touch touches rule rules miss try tries owner whole hold holds equal question ask asks asked answer table noth left right
""".split())
# What a lesson that nobody gave an act is about, by the words of its rule. Weak, so it only moves the order a little.
SIGNS = {"start": "spawn prompt brief builders idle parallel queue subagent model coordinator ship integrate",
         "plan": "spec backlog row plan groom roadmap estimate",
         "build": "test lane builder code gate commit report fixture function module branch mutant",
         "review": "review reviewer verdict finding must-fix mutant diff", "docs": "docs doc link librarian vault heading",
         "design": "look colour color style designer picture layout icon font",
         "answer": "reply tell told owner ask answer question status pin message"}
SIGNS = {act: re.compile(rf"\b(?:{'|'.join(signs.split())})s?\b", re.I) for act, signs in SIGNS.items()}
NAME = re.compile(r"[A-Za-z_][\w-]*(?:[./\\][\w.-]+)+|[A-Za-z]+(?:[_-][A-Za-z0-9]+)+|[a-z]+[A-Z]\w+")


def _stem(word):
    for end in ("ings", "ing", "ies", "ed", "es", "s"):
        if word.endswith(end) and len(word) - len(end) >= 4:
            return word[:-len(end)]
    return word


def words(text):
    """The words of a text that can mark it: names in code whole (`#` before them) and by their parts, the others by stem."""
    out = Counter()
    for m in NAME.finditer(text):
        name = re.split(r"[/\\]", m[0].rstrip("."))[-1].lower()
        if len(name) > 4:
            out["#" + re.sub(r"\.(?:py|tsx?|m?js|ps1|md|json|css|sh)$", "", name).replace("_", "-")] += 1
    for w in re.findall(r"[a-z]{3,}", re.sub(r"([a-z])([A-Z])", r"\1 \2", text).lower()):
        if w not in STOP:
            out[_stem(w)] += 1
    return out


def leans(rule, act):
    """How far a lesson without an act belongs to this one: 1 at most."""
    held = {name: len(sign.findall(rule)) for name, sign in SIGNS.items()}
    return 1 if held.get(act, 0) >= max(held.values()) else 0.85 if held.get(act) else 0.7


def age(lesson):
    """The place in the order they were learned in."""
    return int(re.search(r"\d+", lesson["id"])[0])


def _alike(a, b):
    both = sum(min(a[w], b[w]) for w in a.keys() & b.keys())
    return both / (min(sum(a.values()), sum(b.values())) or 1)


def best(lessons, about, most, prior=lambda x: 1.0):
    """[(score, lesson, the words they share, ids that say the same)]: those that fit the text `about`, best first, at most
    `most`. Of several about one thing only the newest is given: an older one may tell a way that was dropped since."""
    texts = [(words(f"{x['rule']} {x['guard']}"), words(" ".join(text for _, text in x["rest"]))) for x in lessons]
    held = Counter(w for rule, rest in texts for w in {*rule, *rest})
    rare = {w: max(0, math.log((len(lessons) + 1) / (n + 0.5)) - COMMON) * (FILE if w[0] == "#" else 1) for w, n in held.items()}
    asked = {w: rare[w] * (1 + OFTEN * math.log(n)) for w, n in words(about).items() if rare.get(w, 0) > 0}
    asked = dict(sorted(asked.items(), key=lambda kv: (-kv[1], kv[0]))[:ASKED])
    top, fits = sum(sorted(asked.values(), reverse=True)[:DEEP]) or 1, []
    for x, (rule, rest) in zip(lessons, texts):
        hit = {w: asked[w] * (1 if w in rule else REST) for w in asked if w in rule or w in rest}
        score = sum(sorted(hit.values(), reverse=True)[:DEEP]) / top * prior(x)
        if len(hit) > 1 and score >= LEAST:
            fits.append((score, x, hit))
    groups = []
    for one in sorted(fits, key=lambda row: (-row[0], -age(row[1]))):
        near = next((g for g in groups if _alike(g[0][2], one[2]) >= ALIKE), None)
        near.append(one) if near else groups.append([one])
    out = []
    for group in groups[:most]:
        lead = max((one for one in group if one[0] >= CLOSE * group[0][0]), key=lambda one: age(one[1]))
        shared = sorted(lead[2], key=lambda w: (-lead[2][w], w))[:DEEP]
        out.append((round(group[0][0], 2), lead[1], shared, [one[1]["id"] for one in group if one is not lead]))
    return out
