# coach/keyword_search.py
import math
import re
from collections import Counter

from coach.tickets import ASK, ESCALATE, NONE

# Below FLOOR nothing matches well enough; two SOPs within MARGIN of each other are too close to call.
FLOOR = 2.5
MARGIN = 0.25

STOPWORDS = frozenset(
    "a about after again all an and any are as at be been but by can can't did didn't do does doesn't for from get "
    "gets got had has hasn't have he her him his i in into is isn't it it's its me my no not of on or our she so "
    "student students that the their them then there there's they this to up was we were when where which who will "
    "with won't you your".split()
)
ENDINGS = ("ing", "ed", "es", "s")


def _root(word):
    word = word.removesuffix("'s")
    for ending in ENDINGS:
        if word.endswith(ending) and len(word) - len(ending) >= 3:
            return word.removesuffix(ending)
    return word


def _words(text):
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'").replace("wi-fi", "wifi"))


def _roots(text):
    return {_root(word) for word in _words(text) if word not in STOPWORDS}


def _spoken(text):
    return f" {' '.join(map(_root, _words(text)))} "


class KeywordSearch:
    """The plain search that AI has to beat: it counts shared words, and rarer words count for more."""

    def __init__(self, library):
        self._sops = {sop.id: _roots(" ".join((sop.title, *sop.symptoms))) for sop in library.sops.values()}
        used_in = Counter(root for roots in self._sops.values() for root in roots)
        self._weight = {root: math.log(len(self._sops) / count) for root, count in used_in.items()}
        self._urgent = [(_spoken(phrase), rule) for rule in library.urgent for phrase in rule.phrases]

    def urgent(self, text, before_ai=False):
        """The first rule the text sets off, in the file's order, or None. `before_ai` keeps to those AI never sees."""
        spoken = _spoken(text)
        return next((rule for phrase, rule in self._urgent
                     if phrase in spoken and (rule.before_ai or not before_ai)), None)

    def answer(self, text):
        """An SOP's id, or escalate, none or ask."""
        if self.urgent(text):
            return ESCALATE
        asked = _roots(text)
        ranked = sorted(((sum(self._weight[root] for root in asked & roots), sop) for sop, roots in self._sops.items()),
                        reverse=True)
        (best, sop), (second, _) = ranked[:2]
        if best < FLOOR:
            return NONE
        return ASK if best - second < MARGIN else sop
