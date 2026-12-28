# score_final.py
"""Scores the AI on the closed ticket files, once. No ticket's text is ever printed or logged."""
import argparse
import json
from pathlib import Path

import anthropic

import score_ai
from coach.ai_match import AiMatch
from coach.library import load_library
from coach.tickets import ESCALATE, load_tickets
from score import ALARMS, KINDS, MISSED, OTHERS, mark
from score_ai import NO_ANSWER, new_log, print_or_explain, spent_in

LIMIT = 0.02
# Kept free before each ticket, so the run ends under its limit. The dearest ticket so far cost $0.0007.
ROOM = 0.001


def score_once(client, tickets, library, log, before, limit=LIMIT):
    """Asks about each ticket in turn and logs its answer. `before` is what every log had cost when the run began."""
    matcher, answers = AiMatch(library, client), {}
    with log.open("x", encoding="utf-8", newline="\n") as file:
        for ticket in tickets:
            if spent_in(log.parent) - before + ROOM > limit:
                raise SystemExit(f"Stopped partway at the ${limit:.2f} limit: {len(answers)} of {len(tickets)} scored.")
            match = matcher.match(ticket.text)
            answers[ticket.text] = match.answer or f"{NO_ANSWER} ({match.problem})"
            file.write(json.dumps({"run": 1, "ticket": ticket.id, "answer": match.answer, "right": ticket.answer,
                                   "emergency": match.urgent and match.urgent.id, "problem": match.problem,
                                   "cost": round(match.cost, 7)}) + "\n")
            file.flush()
    return answers


def _listed(heading, pairs):
    return [f"{heading}: {len(pairs)}",
            *(f"  {ticket.id}  said {given}, should be {ticket.answer}" for ticket, given in pairs)]


def final_report(tickets, answers, title):
    """Missed escalations first, then the other mistakes by ticket number, then the scores."""
    marks = mark(tickets, answers.get)
    missed = [pair for pair in marks.wrong if pair[0].answer == ESCALATE]
    alarms = [pair for pair in marks.wrong if pair[1] == ESCALATE]
    others = [pair for pair in marks.wrong if ESCALATE not in (pair[0].answer, pair[1])]
    scores = [(label, marks.right[kind], marks.total[kind]) for kind, label in KINDS.items()]
    scores.append(("Everything", marks.right.total(), marks.total.total()))
    return "\n".join([title, *_listed(MISSED, missed), *_listed(ALARMS, alarms), *_listed(OTHERS, others),
                      *(f"  {label:<38}{right:>3} of {total}" for label, right, total in scores)]) + "\n"


def main(arguments=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="+", type=Path, help="the ticket files, each scored on its own")
    paths, library = parser.parse_args(arguments).files, load_library()
    sets = [(path.stem, load_tickets(path, library), new_log(path.stem)) for path in paths]
    before = spent_in(score_ai.RESULTS)
    # A failed request is never sent again: it ends the run.
    client = anthropic.Anthropic(max_retries=0)

    def scored(name, tickets, log):
        answers = score_once(client, tickets, library, log, before)
        return final_report(tickets, answers, f"{name}: {len(tickets)} tickets") + (
            f"The run has cost ${spent_in(score_ai.RESULTS) - before:.4f} so far.\n\n")

    for name, tickets, log in sets:
        print_or_explain(lambda: scored(name, tickets, log))


if __name__ == "__main__":
    main()
