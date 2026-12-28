# score_reason.py
import json
from dataclasses import asdict, dataclass
from threading import Lock

import anthropic

from coach.ai_match import AiMatch, Match
from coach.explain import NOT_FOUND, SAFETY, UNCHECKED, explain
from coach.library import load_library
from coach.reply import why_sent
from coach.samples import AFTER, DECIDED, REPLIED, decision, load_samples, saved
from coach.tickets import ESCALATE, PRACTICE, TICKETS, VAGUE, load_tickets, load_vague_tickets
from score_ai import LIMIT, ask_all, choices, logged, new_log, print_or_explain, spent_in

# What each note should quote: a part of every fix, and of how long. Empty means that the caller didn't say.
KEY = json.loads((TICKETS / "reasons.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Case:
    id: str
    text: str
    match: Match
    question: str | None = None
    reply: str = ""
    chosen: str | None = None


def cases(library):
    """Every ticket the version in use escalated, with its saved decision, so none is decided or paid for again. Then
    each sample it didn't escalate, which a tech can still choose to hand off."""
    def escalated(name):
        return {ticket: decision(library, entry) for ticket, entry in saved(name).items()
                if entry["answer"] == ESCALATE and entry["emergency"] != SAFETY}

    first, after = escalated(DECIDED), escalated(AFTER)
    found = [Case(ticket.id, ticket.text, first[ticket.id])
             for ticket in load_tickets(PRACTICE, library) if ticket.id in first]
    found += [Case(ticket.id, ticket.text, after[ticket.id], ticket.asked, ticket.reply)
              for ticket in load_vague_tickets(VAGUE, library) if ticket.id in after]
    for sample in load_samples(library).values():
        if sample.match.answer != ESCALATE:
            why = why_sent(library.sops.get(sample.match.guide), question=sample.match.question)
            found.append(Case(sample.id, sample.text, sample.match, chosen=why))
        if sample.after:
            why = why_sent(library.sops.get(sample.after.guide))
            found.append(Case(sample.id + REPLIED, sample.text, sample.after, sample.match.question, sample.reply, why))
    return found


def wrong(key, reason):
    """What a note got wrong: each fix must be quoted once, on its own, and nothing else counted as one."""
    quotes = [quote.lower() for quote in reason.tried if quote != NOT_FOUND]
    lasted = "" if reason.lasted == NOT_FOUND else reason.lasted.lower()
    found = [sum(part in quote for part in key["tried"]) for quote in quotes]
    said = []
    if len(quotes) != len(key["tried"]) or any(count != 1 for count in found):
        said.append(f"tried {list(reason.tried)}, should be {key['tried']}")
    if not all(part in lasted for part in key["lasted"]) or bool(lasted) != bool(key["lasted"]):
        said.append(f"lasted {reason.lasted!r}, should be {key['lasted']}")
    return said


def reason_round(client, library, log, runs, limit=LIMIT):
    """Writes and logs a note for every case. A privacy phrase keeps its ticket from the AI, so it isn't marked. It
    stops once every round together has cost `limit`."""
    matcher, spent, writing, said = AiMatch(library, client), spent_in(log.parent), Lock(), []
    tickets, costs = cases(library), []

    def ask(case):
        if spent + sum(costs) >= limit:
            raise SystemExit(f"Stopped at the ${limit:.2f} spending limit.")
        reason = explain(matcher, library, case.match, case.text, case.question, case.reply, case.chosen)
        checked = not matcher.caught([case.text, case.reply])
        with writing:
            costs.append(reason.cost)
            file.write(json.dumps({"run": run, "ticket": case.id, **asdict(reason), "cost": round(reason.cost, 7),
                                   "wrong": wrong(KEY[case.id], reason) if checked else []}) + "\n")
            file.flush()

    for run in range(1, runs + 1):
        with log.open("a", encoding="utf-8", newline="\n") as file:
            ask_all(ask, tickets)
    entries = sorted(logged(log), key=lambda entry: (entry["ticket"], entry["run"]))
    by_id = {case.id: case for case in tickets}
    for entry in entries:
        case = by_id[entry["ticket"]]
        said += [f"{entry['ticket']}  run {entry['run']}", f"  ticket  {case.text}",
                 *([f"  reply   {case.reply}"] if case.reply else []),
                 f"  why     {entry['why']}", f"  words   {entry['words']}",
                 f"  tried   {' | '.join(entry['tried'])}", f"  lasted  {entry['lasted']}",
                 *(f"  WRONG   {each}" for each in entry["wrong"])]
    unsent = sum(UNCHECKED in entry["tried"] and not entry["wrong"] for entry in entries)
    right = sum(not entry["wrong"] for entry in entries) - unsent
    return "\n".join([*said, f"Right notes: {right} of {len(entries) - unsent}", f"Never sent to the AI: {unsent}",
                      f"This round cost ${sum(entry['cost'] for entry in entries):.4f}."]) + "\n"


def main(arguments=None):
    chosen = choices(arguments, "the step that says why a ticket was escalated")
    log, library = new_log(f"round-{chosen.round}-reason"), load_library()
    print_or_explain(lambda: reason_round(anthropic.Anthropic(), library, log, chosen.runs, chosen.limit))


if __name__ == "__main__":
    main()
