# coach/follow_up.py
from coach.redact import redact

# The only questions there are: the AI picks one and never writes its own. The first is used if it picks none.
QUESTIONS = {
    "screen": "What do you see on the screen right now?",
    "where": "Where does it happen: Canvas, Zoom, a Google file, or somewhere else?",
    "doing": "What were you trying to do when it stopped working?",
    "how-many": "Is this happening to one person or several?",
    "device": "Does the computer turn on and show a picture?",
    "internet": "Do other websites work on the same computer?",
}
KEEP_PRIVATE = "Please don't share passwords or ID numbers."


STILL_UNCLEAR = "One question was asked, and it still isn't clear which guide fits."


def summary(ticket, question, reply):
    """What a person is sent when one question wasn't enough: the caller's own words, with nothing written by AI."""
    return "\n".join([STILL_UNCLEAR,
                      f"The ticket: {redact(ticket)}", f"We asked: {QUESTIONS[question]}",
                      f"They said: {redact(reply)}"])
