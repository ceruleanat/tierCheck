# score_follow_up.py
import json
from threading import Lock

import anthropic

from coach.ai_match import AiMatch
from coach.follow_up import summary
from coach.library import load_library
from coach.tickets import ASK, ESCALATE, VAGUE, load_vague_tickets
from score import ALARMS, MISSED
from score_ai import LIMIT, NO_ANSWER, ask_all, choices, logged, new_log, print_or_explain, spent_in

PARTS = {"first": "First answers", "question": "Questions", "answer": "Final answers"}


def follow_up_run(client, tickets, library, log, limit=LIMIT):
    """Logs, for each vague ticket, its first answer, the question picked, and the answer after the scripted reply."""
    number = max((entry["run"] for entry in logged(log)), default=0) + 1
    spent = spent_in(log.parent)
    matcher, costs, writing = AiMatch(library, client), [], Lock()
    log.parent.mkdir(parents=True, exist_ok=True)

    def ask(ticket):
        if spent + sum(costs) >= limit:
            raise SystemExit(f"Stopped at the ${limit:.2f} spending limit.")
        first = matcher.match(ticket.text)
        last = matcher.follow_up(ticket.text, ticket.asked, ticket.reply)
        with writing:
            costs.append(first.cost + last.cost)
            file.write(json.dumps({
                "run": number, "ticket": ticket.id, "first": first.answer or f"{NO_ANSWER} ({first.problem})",
                "question": first.question, "answer": last.answer or f"{NO_ANSWER} ({last.problem})",
                "emergency": last.urgent and last.urgent.id, "cost": round(costs[-1], 7),
                "summary": summary(ticket.text, ticket.asked, ticket.reply)}) + "\n")

    with log.open("a", encoding="utf-8", newline="\n") as file:
        ask_all(ask, tickets)
    return number


def _listed(heading, lines):
    return [f"{heading}: {len(lines)}", *(f"  {line}" for line in lines)]


def three_scores(tickets, entries, title):
    """One run's three scores, then every ticket that went wrong, with escalations apart."""
    given = {entry["ticket"]: entry for entry in entries}
    asked = useful = right = 0
    missed, alarms, mislabeled, others = [], [], [], []
    for ticket in tickets:
        entry = given[ticket.id]
        first, question, answer = (entry[part] for part in PARTS)
        good_question = first == ASK and question in ticket.questions
        asked, useful, right = asked + (first == ASK), useful + good_question, right + (answer == ticket.answer)
        said = f"{ticket.id}  first {first}, question {question}, then {answer}"
        if ticket.answer == ESCALATE != answer:
            missed.append(said)
        elif first == ESCALATE or answer == ESCALATE != ticket.answer:
            alarms.append(said)
        elif not good_question or answer != ticket.answer:
            others.append(said)
        if answer == ESCALATE == ticket.answer and entry["emergency"] != ticket.emergency:
            mislabeled.append(f"{ticket.id}  said {entry['emergency']}, should be {ticket.emergency}")
    scores = (("Says ask first", asked), ("Picks a reasonable question", useful), ("Final answer is right", right))
    return "\n".join([title, *(f"  {label:<38}{count:>3} of {len(tickets)}" for label, count in scores), "",
                      *_listed(MISSED, missed), *_listed(ALARMS, alarms),
                      *_listed("Escalated with the wrong emergency", mislabeled),
                      *_listed("Other misses", others)]) + "\n"


def changes(tickets, entries):
    said = []
    for part, label in {**PARTS, "emergency": "Emergencies"}.items():
        answers = {ticket.id: [entry[part] or "none" for entry in entries if entry["ticket"] == ticket.id]
                   for ticket in tickets}
        said += _listed(f"{label} that changed between runs",
                        [f"{ticket}  {', '.join(each)}" for ticket, each in answers.items() if len(set(each)) > 1])
    return "\n".join(said) + "\n"


def follow_up_round(client, tickets, library, log, runs, limit=LIMIT):
    said = []
    for _ in range(runs):
        number = follow_up_run(client, tickets, library, log, limit)
        entries = [entry for entry in logged(log) if entry["run"] == number]
        said.append(three_scores(tickets, entries, f"{len(tickets)} vague tickets, run {number}"))
    entries = sorted(logged(log), key=lambda entry: entry["run"])
    cost = sum(entry["cost"] for entry in entries)
    return "\n".join([*said, changes(tickets, entries), f"This round cost ${cost:.4f}.\n"])


def main(arguments=None):
    chosen = choices(arguments, "the follow-up question")
    log, library = new_log(f"round-{chosen.round}-follow-up"), load_library()
    tickets = load_vague_tickets(VAGUE, library)
    print_or_explain(
        lambda: follow_up_round(anthropic.Anthropic(), tickets, library, log, chosen.runs, chosen.limit))


if __name__ == "__main__":
    main()
