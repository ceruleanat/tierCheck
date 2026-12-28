# coach/redact.py
import re

REMOVED = "[removed]"

# "The password is wrong" describes a problem; any other word there is treated as the password itself.
ORDINARY = frozenset(
    "a bad being blank broken changed correct expired fine good in incorrect invalid locked missing needed never new "
    "no not ok okay old on required reset right same set still the too weird what working wrong".split())
SPOKEN = re.compile(
    r"\b(pass ?words?|pass ?codes?|pass ?phrases?|pwd?|pin)('s\s+|\s*(?:\bis\b|\bwas\b|=|:)\s*:?\s*)(.+?)"
    r"(?=[.,;!?]*(?:\s+(?:and|but|so|because|which|it|that)\b|\s*$)|[.,;!?]\s)", re.IGNORECASE | re.MULTILINE)
ID_NUMBER = re.compile(
    r"\b((?:id|student|pin)(?:\s*(?:number|no\.?|#))?\s*(?:is|was|:|=|#)?\s*)([a-z]{0,4}-?\d[\d-]{2,})", re.IGNORECASE)
LETTERS_AND_DIGITS = re.compile(r"(?<!\w)(?=\S*\d)(?=\S*[A-Za-z])[\w@#$%^&*!]{6,}")
AMOUNT = re.compile(r"\d+(?:st|nd|rd|th|am|pm|min\w*|hours?|hrs?|days?|weeks?|months?|years?)", re.IGNORECASE)
LONG_NUMBER = re.compile(r"\b\d(?:[ -]?\d){4,}\b")
DATE = re.compile(r"\d{1,2}-\d{1,2}-(?:\d{2}|\d{4})|\d{4}-\d{1,2}-\d{1,2}")


def _spoken(found):
    first = found[3].split()[0].strip("\"'.,;!?").lower()
    return found[0] if first in ORDINARY else f"{found[1]}{found[2]}{REMOVED}"


def _unless(kept):
    return lambda found: found[0] if kept.fullmatch(found[0]) else REMOVED


def redact(text):
    """The text with what looks like a password or ID number taken out. It catches common patterns, not everything."""
    text = ID_NUMBER.sub(rf"\g<1>{REMOVED}", SPOKEN.sub(_spoken, text))
    return LONG_NUMBER.sub(_unless(DATE), LETTERS_AND_DIGITS.sub(_unless(AMOUNT), text))
