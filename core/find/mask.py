"""What looks like a key or a token never goes into the index, nor out of it. Better a harmless word lost than a key kept.

What a pattern cannot see: a short key with no name beside it, a password of plain words in a sentence, a list of
user and password with neither word. Files named for such lists stay out (`files.PRIVATE`)."""
import re

GONE = "<masked>"
Q = r"[\s\\\"'`*|(\[{]*"  # may stand between a name and its value: quotes, also escaped ones, bold, a table's border
PASS = r"(?:passw(?:or)?d|passphrase|pwd|(?<=[a-z0-9]_)pass|(?<![a-z])pass(?==))\w*"
VALUE = r"(?:[^\s\"'`\\]|\\(?![\"'`nrt]))"  # one character of a password
# (one of these stands in the small letters of the line, the rule, what stays); only such lines are looked at.
RULES = [(hints.split(), re.compile(rule), to) for hints, rule, to in (
    ("sk- sk_ rk_ whsec_ gocspx- ya29. hf_ ghp_ gho_ ghu_ ghs_ ghr_ github_pat_ glpat- npm_ pypi- akia asia xox xapp- aiza "
     "sg. gsk_ xai- eyj",
     r"\b(?:sk-[\w-]{16,}|[sr]k_(?:live|test)_\w{10,}|whsec_[\w+/]{16,}|GOCSPX-[\w-]{16,}|ya29\.[\w-]{10,}|hf_\w{20,}"
     r"|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|npm_\w{30,}|pypi-[\w-]{16,}|A[KS]IA[A-Z0-9]{16}"
     r"|xox[a-z]-[\w-]{10,}|xapp-[\w-]{10,}|AIza[\w-]{30,}|SG\.[\w-]{16,}\.[\w-]{16,}|gsk_\w{20,}|xai-\w{20,}"
     r"|eyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]*)", GONE),
    (":a", r"\b\d{8,10}:[\w-]{35}", GONE),  # a Telegram bot
    ("bearer", r"(?i)(bearer\s+)(?=[\w.~+/=-]*\d)[\w.~+/=-]{16,}", rf"\1{GONE}"),
    ("basic", r"(?i)(\bbasic\s+)(?=[\w+/]*[\d=])[a-z0-9+/]{8,}={0,2}", rf"\1{GONE}"),
    # `user:password@host`, up to the last @; a port with a path behind it is none.
    ("://", r"(://[^\s:/@]*:)(?!\d{2,5}(?:[/\s]|$))[^\s\"'<>`]+(?=@[\w.-])", rf"\1{GONE}"),
    ("://", r"(://)(?=[^\s/@:]*\d|[^\s/@:]{16})[^\s/@:]{8,}(?=@)", rf"\1{GONE}"),
    ("-u --user", r"((?:(?<!\S)-u|--user)[ =]?[\"']?[^\s:\"'/]+:)(?!/)[^\s\"']{4,}", rf"\1{GONE}"),
    ("pass pwd", rf"(?i)({PASS}{Q}(?:[:=]|\bis\b|){Q})(?={VALUE}*\d)(?={VALUE}*[^\W\d_]){VALUE}{{6,}}", rf"\1{GONE}"),
    ("pass pwd", rf"(?i)({PASS}[\\\"'`*]*\s*(?:={Q}|:\s*\\?[\"'`]+))(?!<masked>){VALUE}{{4,}}", rf"\1{GONE}"),
    ("pass pwd", rf"(?im)({PASS}[*`]*:[*` ]*)(?!<masked>){VALUE}{{6,}}(?=\s*$)", rf"\1{GONE}"),
    # A name such as `EXAMPLE_API_KEY`, then a value with a letter and a digit.
    ("token secret credential key", r"(?i)((?:token|secret|credential|(?<![a-z])key|api[ _-]?key|access[_-]?key)[\w-]*"
     rf"{Q}[:=]{Q})(?!(?:msg|ses|prt)_)(?=[\w/+.=~-]*\d)(?=[\w/+.=~-]*[a-z])[\w/+.=~-]{{16,}}", rf"\1{GONE}"))]

HEADER = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY(?: BLOCK)?-----")
BREAK = r"(?:[\s>|\"'`,]|\\[nrt])"
# The lines behind it that look like a key's. A mere mention of the header has none, and nothing is lost behind it.
BODY = re.compile(
    rf"(?:{BREAK}*(?:(?:Proc-Type|DEK-Info|Version|Comment|Hash|Charset): [^\n\\]*"
    rf"|(?=[A-Za-z]*[\d+/=]|[A-Za-z]{{40}})[A-Za-z0-9+/=]{{16,}}(?={BREAK}|-----|\Z)"
    rf"|[A-Za-z0-9+/=]+(?={BREAK}*-----END)|=?[A-Za-z0-9+/]+={{1,2}}(?={BREAK}|\Z)))+(?:{BREAK}*-----END[A-Z0-9 ]*-----)?")

WORD = re.compile(r"[A-Za-z0-9][\w+/.~-]{14,}[\w+/-]={0,2}", re.A)
ID = re.compile(r"((?<![A-Za-z0-9])(?:msg|ses|prt|sh|call|toolu)_[A-Za-z0-9]+)")  # the coding tool's own
PARTS = ID, re.compile(r"([/.])"), re.compile(r"([^A-Za-z0-9])")  # of a word, when the whole of it is no key
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# From one kind of letter to another; a capital that begins a word is none: `OrderList` 1, `K7mDq` 4.
TURN = re.compile(r"(?<=[a-z])[A-Z0-9]|(?<=[A-Z])\d|(?<=\d)[A-Za-z]|(?<=[A-Z]{2})[a-z]")
NEAR = re.compile(r"key|token|secret|passw|passphrase|pwd|credential|bearer|login", re.I)
SET = re.compile(r"(?:\b[A-Z][A-Z0-9_]{2,}[\"'`]?\s*[=:]|\w=)[\s\"'`\\]*$")  # NAME=
OF_GIT = re.compile(r"(?:commit|head|sha|rev|merge|base|main)\W{0,4}$", re.I)


def _lines(small, hints):
    """[(start, end)]: the lines that hold a hint, each with the lines of the 300 characters behind it."""
    out = []
    for hint in hints:
        at = small.find(hint)
        while at >= 0:
            end = small.find("\n", at + 300)
            out.append((small.rfind("\n", 0, at) + 1, end if end >= 0 else len(small)))
            at = small.find(hint, out[-1][1])
    return sorted(out)


def _random(word, named):
    """No word of a language: it turns often. With no name beside it, it must also be long and of three kinds."""
    bare = re.sub(r"[^A-Za-z0-9]", "", word)
    size, digit = len(bare), re.search(r"\d", bare)
    if size < 16 or len(TURN.findall(bare)) < size * (0.25 if digit else 0.3):
        return False
    if named:
        return bool(re.search("[A-Za-z]", bare)) and (digit or size >= 24)
    return bool(digit and re.search("[a-z]", bare) and re.search("[A-Z]", bare)) and size >= (40 if "/" in word else 32)


def _hide(word, named, splits=PARTS):
    if not ID.search(word) and _random(word, named):
        return GONE
    if not splits or len(word) < 16:
        return word
    return "".join(p if ID.fullmatch(p) else _hide(p, named, splits[1:]) for p in splits[0].split(word))


def _one(m):
    word, text, start = m[0], m.string, m.start()
    if len(TURN.findall(word)) < 3 or _hide(word, True) == word:
        return word
    before = text[max(0, start - 60):start]
    if SHA.fullmatch(word) and OF_GIT.search(before):
        return word
    return _hide(word, bool(NEAR.search(before) or NEAR.search(text, start, m.end() + 30) or SET.search(before)))


def _blocks(text):
    out, at = [], 0
    for m in HEADER.finditer(text):
        if m.start() >= at and (body := BODY.match(text, m.end())):
            out += [text[at:m.start()], GONE]
            at = body.end()
    return "".join([*out, text[at:]])


def mask(text):
    text = _blocks(text)
    small = text.lower()
    for hints, rule, to in RULES:
        spans, out, at = _lines(small, hints), [], 0
        if spans and len(small) != len(text):  # a few letters grow when made small
            spans = [(0, len(text))]
        for start, end in spans:
            if end > at:
                out += [text[at:max(start, at)], rule.sub(to, text[max(start, at):end])]
                at = end
        if out and (new := "".join([*out, text[at:]])) != text:
            text, small = new, new.lower()
    return WORD.sub(_one, text)
