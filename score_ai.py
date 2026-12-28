# score_ai.py
import argparse
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock

import anthropic

from coach.ai_match import HAIKU, AiMatch, Match
from coach.library import load_library
from coach.tickets import PRACTICE, load_tickets
from score import mark, report

RESULTS = Path(__file__).resolve().parent / "results"
LIMIT = 5.00
AT_ONCE = 5
NO_ANSWER = "no answer"


def logged(log):
    return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []


def spent_in(folder):
    return sum(entry["cost"] for log in folder.glob("*.jsonl") for entry in logged(log))


def new_log(name):
    log = RESULTS / f"{name}.jsonl"
    if log.exists():
        sys.exit(f"{log.name} is already saved. Pick a new round number.")
    return log


def ask_all(ask, tickets):
    """Asks about the first ticket alone, so the rest can read its cached instructions. A failure drops the rest."""
    ask(tickets[0])
    with ThreadPoolExecutor(AT_ONCE) as pool:
        try:
            list(pool.map(ask, tickets[1:]))
        finally:
            pool.shutdown(cancel_futures=True)


def print_or_explain(work):
    """Prints what `work` returns, or says in plain words why the AI service stopped it."""
    try:
        sys.stdout.write(work())
    except anthropic.AuthenticationError:
        sys.exit("The sign-in or key was refused. Nothing more was sent.")
    except anthropic.APIStatusError as problem:
        sys.exit(f"The AI service stopped the run: {problem.message}")
    except anthropic.APIConnectionError:
        sys.exit("The AI service can't be reached. Check the internet connection.")


def changed(log):
    """Each ticket whose answer was not the same in every run of a log, with its answers in run order."""
    given = {}
    for entry in sorted(logged(log), key=lambda entry: entry["run"]):
        given.setdefault(entry["ticket"], []).append(entry["answer"] or NO_ANSWER)
    return {ticket: answers for ticket, answers in given.items() if len(set(answers)) > 1}


def worse(tickets, log, older):
    """The tickets answered right in a smaller share of this log's runs than of an older log's."""
    def share(path, ticket):
        given = [entry["answer"] for entry in logged(path) if entry["ticket"] == ticket.id]
        return given.count(ticket.answer) / len(given) if given else 0
    return [ticket.id for ticket in tickets if share(log, ticket) < share(older, ticket)]


def run(client, tickets, library, log, limit=LIMIT):
    """Scores the AI on tickets, logging each answer. It stops once the folder's logs have cost `limit` together."""
    before = logged(log)
    number = max((entry["run"] for entry in before), default=0) + 1
    spent = spent_in(log.parent)
    matcher, answers, costs, writing = AiMatch(library, client), {}, [], Lock()
    log.parent.mkdir(parents=True, exist_ok=True)

    def ask(ticket):
        if spent + sum(costs) >= limit:
            match = Match(None, problem="stopped at the spending limit")
        else:
            match = matcher.match(ticket.text)
        with writing:
            costs.append(match.cost)
            answers[ticket.text] = match.answer or f"{NO_ANSWER} ({match.problem})"
            file.write(json.dumps({"run": number, "model": HAIKU, "ticket": ticket.id, "answer": match.answer,
                                   "guide": match.guide,
                                   "emergency": match.urgent and match.urgent.id, "problem": match.problem,
                                   "cost": round(match.cost, 7)}) + "\n")

    with log.open("a", encoding="utf-8", newline="\n") as file:
        ask_all(ask, tickets)
    title = f"{HAIKU} on {len(tickets)} practice tickets, run {number}"
    money = [f"This run cost ${sum(costs):.4f}, or ${sum(costs) / len(tickets):.5f} a ticket.",
             f"All runs so far cost ${spent + sum(costs):.4f} of the ${limit:.2f} limit."]
    return report(mark(tickets, answers.get), title) + "\n" + "\n".join(money) + "\n"


def run_round(client, tickets, library, log, runs, older=None, limit=LIMIT):
    """Scores the tickets several times over, then says which answers changed, which got worse, and the cost."""
    said = [run(client, tickets, library, log, limit) for _ in range(runs)]
    moved = changed(log)
    said.append("\n".join([f"Answers that changed between runs: {len(moved)}",
                           *(f"  {ticket}  {', '.join(answers)}" for ticket, answers in moved.items()),
                           f"This round cost ${sum(entry['cost'] for entry in logged(log)):.4f}."]) + "\n")
    if older and older.exists():
        said.append(f"Worse than {older.stem}: {', '.join(worse(tickets, log, older)) or 'none'}\n")
    return "\n".join(said)


def choices(arguments, what):
    parser = argparse.ArgumentParser(description=f"Scores {what}. It costs money to run.")
    parser.add_argument("--round", type=int, required=True, help="the number its log is saved under")
    parser.add_argument("--runs", type=int, default=1, help="how many times to score every ticket")
    parser.add_argument("--limit", type=float, default=LIMIT, help="dollars: stop once every round together cost this")
    return parser.parse_args(arguments)


def main(arguments=None):
    chosen = choices(arguments, "the AI on the practice tickets")
    log, library = new_log(f"round-{chosen.round}"), load_library()
    older, tickets = RESULTS / f"round-{chosen.round - 1}.jsonl", load_tickets(PRACTICE, library)
    print_or_explain(lambda: run_round(anthropic.Anthropic(), tickets, library, log, chosen.runs, older, chosen.limit))


if __name__ == "__main__":
    main()
