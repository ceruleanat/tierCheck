# tests/test_coach_frozen.py
import hashlib
import json

from coach.ai_match import AiMatch
from coach.library import SOPS

from .test_coach_ai import LIBRARY, Stand

FROZEN = {
    "what the AI is sent": "cc1effe0ebc8bd8fd87819797026bdff1fbd3b521522e4d2df701933844a7aeb",
    "the guides and rules": "0f14838c3b1ab86ad150218ec901d342b3c8874c3d33b1f4f4a922b2f7f395a3",
}
CHANGED = ("The version in use is frozen, and its scores in the README are for these exact words. Changing {name} "
           "needs the user's go, new scores, and then this new fingerprint: {now}")


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def test_the_decision_is_still_the_version_that_was_scored():
    stand = Stand().reset()
    matcher = AiMatch(LIBRARY, stand.client)
    stand.says = {"emergency": "no", "guide": "none", "answer": "ask", "question": "where"}
    matcher.match("It broke")
    stand.says = {"emergency": "stolen-account", "guide": "none", "answer": "escalate", "kind": "stolen-account"}
    matcher.follow_up("It broke, and I typed my password is BlueTiger42", "where", "In my email")
    assert len(stand.sent) == 4, "the decision, the question, the decision after a reply, and the account check"
    files = [path.name + path.read_text(encoding="utf-8") for path in sorted(SOPS.glob("*.json"))]
    now = {"what the AI is sent": fingerprint(json.dumps(stand.sent, sort_keys=True)),
           "the guides and rules": fingerprint("\n".join(files))}
    for name, frozen in FROZEN.items():
        assert now[name] == frozen, CHANGED.format(name=name, now=now[name])
