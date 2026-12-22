"""What looks like a key or a token never goes into the index, nor out of it."""
import re

GONE = "<masked>"
# (one of these stands in the small letters of the text, the rule, what stays); the first test saves most of the time.
RULES = [(hints.split(), re.compile(rule, re.S), to) for hints, rule, to in (
    ("-----begin", r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(?:-----END [A-Z ]*PRIVATE KEY-----|\Z)", GONE),
    ("sk- hf_ gh github_pat_ glpat- npm_ akia xox aiza eyj",
     r"\b(?:sk-[\w-]{16,}|hf_\w{20,}|gh[pousr]_\w{20,}|github_pat_\w{20,}|glpat-[\w-]{16,}|npm_\w{30,}|AKIA[A-Z0-9]{16}"
     r"|xox[a-z]-[\w-]{10,}|AIza[\w-]{30,}|eyJ[\w-]{6,}\.[\w-]{6,}\.[\w-]*)", GONE),
    ("bearer", r"(?i)(bearer\s+)(?=[\w.~+/=-]*\d)[\w.~+/=-]{16,}", rf"\1{GONE}"),
    ("://", r"(://[^\s:/@]+:)[^\s/@]+(?=@)", rf"\1{GONE}"),
    ("passw", r"(?i)(passw(?:or)?d\w*[\"']?\s*[:=]\s*[\"']?)(?=[^\s\"']*\d)[^\s\"']{6,}", rf"\1{GONE}"),
    # A name such as `EXAMPLE_API_KEY`, then a value with a letter and a digit.
    ("token secret credential key", r"(?i)((?:token|secret|credential|api[_-]?key|access[_-]?key)\w*[\"']?\s*[:=]\s*[\"']?)"
     r"(?=[\w/+.=-]*\d)(?=[\w/+.=-]*[a-z])[\w/+.=-]{16,}", rf"\1{GONE}"),
    # No name at all: 32 letters and digits or more, small, large and digits mixed. A git sha has no large ones.
    ("", r"(?<![A-Za-z0-9])(?=[A-Za-z0-9]{32})(?=[A-Z0-9]*[a-z])(?=[a-z0-9]*[A-Z])(?=[A-Za-z]*\d)[A-Za-z0-9]+", GONE))]


def mask(text):
    small = text.lower()
    for hints, rule, to in RULES:
        if not hints or any(hint in small for hint in hints):
            text = rule.sub(to, text)
    return text
