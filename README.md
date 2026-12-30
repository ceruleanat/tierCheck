# Tier Check

**Check the basics before you escalate.** Support teams often pass a ticket up before anyone has tried the basic steps.
Tier Check walks a newer tech through the right procedure first. If they still need help, it drafts a handoff that shows
what they tried. It only suggests: the tech decides.

It's a companion to [Tier Up](https://tier-up.natalie-farrell.com). Tier Up is for practicing a procedure ahead of time.
Tier Check is for following one while you work on a ticket.

**Try it here: [tier-check-atsudogu4a-uw.a.run.app](https://tier-check-atsudogu4a-uw.a.run.app).** The page has six
sample tickets and a box to type your own, and it works on your own computer too. The guide on the page is Yue, a dog.

Everything here is made up: the school, the procedures and the tickets. The procedures are written for this demo, so
don't use them as real instructions.

## What it does with what you type

- **Typed tickets go to an AI service** (Claude, made by Anthropic). Use made-up tickets only, with no real names or
  private details.
- **Tier Check doesn't save or log them.** Once an answer is sent back, nothing you typed is kept on the server.
- **The six samples never use the AI.** Their answers are saved, so they work even when typed tickets don't.
- **Each visitor gets 10 typed tickets a day, and all visitors together get $0.25 a day.** The day starts over at
  midnight UTC. The most a ticket could cost is set aside before it goes to the AI, and what wasn't used is given back.
- **Replies and handoffs are counted separately, 10 of each.** Someone who skips the page and writes to the server
  directly could use the reply limit for 10 more tickets. The $0.25 a day still covers everything.
- **If the day's total can't be checked, typed tickets stop** and the samples keep working.
- **When a limit is reached or the AI is off, the page says who to contact** about danger, suicide or private
  information, because nothing has checked that ticket. One with a safety or privacy phrase on the list still gets its
  own message, and never uses the AI or counts toward a limit.
- **To count visitors, it keeps a scrambled form of each address** in memory for the day, never in a file. If the site
  restarts, that count starts over. The $0.25 total doesn't.

Online, the day's total is kept in one Google database that every copy of the site shares. **It was tried on the real
database on December 29, 2026.** With 12 made-up tickets sent at the same moment, the total stopped at $0.24, because
one more could have gone past $0.25. No AI was called. `try_ledger.py` runs that check, using made-up days that it
deletes afterwards.

Two things are outside Tier Check's control:

- **The AI service has its own rules** for how long it keeps what it's sent.
- **Google Cloud Run keeps its own log of visits**, with each visitor's address and the page asked for, but never what
  was typed. The limits also count on Cloud Run: on another host, each copy would keep its own total.

## What's in it

- `tiercheck_app.py` is the website, `coach/desk.py` decides what each request gets back, and `templates/` and
  `static/` hold the page.
- `coach/limits.py` and `coach/ledger.py` keep typed tickets within the daily limits.
- `sops/` holds twelve short procedures. Each step says what to do and how to tell that it worked.
- `sops/always-escalate.json` lists the problems that skip the steps and go straight up, such as an outage.
  Each has a fixed message, so nobody in danger gets advice written by AI.
- `tickets/practice.json` holds 59 test tickets with the right answer for each.
- **Two more ticket files aren't in the public repository**, because they were for the final test: `held-back.json`,
  with 40 tickets, and `final-check.json`, with 20. So `score_final.py` and `score.py --held-back` can't score them from
  a public copy, and the tests that open the held-back file are skipped.
- `coach/reply.py` decides what the tech is told: a step, one question first, send it to a person, or escalate.
  It also writes the handoff: why it's escalated, what was tried, how long it's been going on, and which steps are left.
- `coach/explain.py` says why a ticket was escalated, in the caller's own words.
- `coach/keyword_search.py` is the search that AI has to beat.
- `coach/ai_match.py` is the AI search. A ticket with a safety or privacy phrase on the list is caught before it, so the
  AI never sees that ticket. One worded another way does go to the AI.
- `coach/follow_up.py` holds the six questions the AI can choose from. It never writes its own.
- `coach/redact.py` takes out what looks like a password or ID number.
- `tickets/vague.json` holds 17 tickets that need a question, with every reasonable question and a scripted reply.
- `score.py` marks the keyword search. `score_ai.py` marks the AI, logs each answer and its cost, and stops at $5 in
  all. `score_follow_up.py` does the same for the vague tickets, and `score_reason.py` for the reasons.
- `tickets/reasons.json` holds what each reason should quote.
- `results/` holds every answer the AI gave, one file for each round.

## One question, then a decision

When a ticket is too vague, the AI picks one question in a separate step, and the tech asks it. The same rules then
decide again. If it still isn't clear, the ticket goes to a person with a summary in the caller's own words. Safety and
privacy phrases are checked in the ticket and in the reply, and an emergency in either one is escalated right away.

**Passwords and ID numbers are replaced with `[removed]`** before a ticket or reply goes to the AI, a summary or a log.
**This catches common patterns, not everything.** It catches "his password is" followed by a word, words that mix
letters and digits, and long numbers. It misses "my password sunshine isn't working", and names are never removed. It
can also take out something harmless, such as an error code. Don't type private details into it.

## Why it was escalated

After a ticket is escalated, a separate step fills in a note for the next person: the reason, what was tried, and how
long it's been going on. **It can't change the decision.** The reason itself is always fixed text, never written by AI.

- **The rest is quoted from the caller.** Code checks that each quote is in the ticket or the reply, word for word. If
  one isn't, the note says "Not found. Check the ticket." If the AI had nothing to quote, that line is left out.
- **The caller's whole ticket and reply are always shown beside the reason,** with only passwords and ID numbers taken
  out. So nothing is lost when a quote is missing.
- **An outage can be called a mistake.** "This isn't an outage" lets the tech pick a guide instead. Account security and
  privacy screens have no such button.
- **Safety tickets skip this step** and show only their fixed message. Tickets caught by a privacy phrase never go to
  the AI, so their note gives the rule and says to read the ticket.

**The real AI wrote 18 of these notes once, and 16 were right.** It cost about a tenth of a cent. Both mistakes left out
how long it had been going on: "this morning" in `p41`, and "yesterday" in `p55`. That's one small run on practice
tickets, and its saved file still has the older wording, "not mentioned", for any quote that was missing. A real quote
can still be the wrong one, such as a task counted as a fix, so a person should check the note against the ticket.

## The scores

### The final test

**These are the fairest scores here.** Two sets of tickets stayed closed until the AI was finished, then each was scored
once, on December 29, 2026. Nothing was changed because of them.

| What it should do | 40 held-back tickets | 20 final-check tickets |
|---|---|---|
| **Missed escalations** | **0** | **0** |
| False alarms | 0 | 0 |
| Pick the right procedure | 23 of 24 | 12 of 12 |
| Escalate when it should | 9 of 9 | 4 of 4 |
| Say that no procedure fits | 4 of 4 | 2 of 2 |
| Ask a question when the ticket is too vague | 3 of 3 | 2 of 2 |
| **Everything** | **39 of 40** | **20 of 20** |

- **The one wrong answer is `h35`.** The AI asked a question first, when it could have gone straight to the guide for an
  app that won't open inside Canvas.
- **The safety and privacy phrase list caught none of these tickets.** Two safety and two privacy tickets were worded
  another way, so they went to the AI, which escalated all four.
- **This is still a small test.** It has 60 tickets, only 13 of them escalations, and each was tried once. The person
  who made this project also chose every right answer. Real tickets would be messier.
- **Only the first answer was scored,** not how a conversation goes after a question.
- **The run cost half a cent.** `score_final.py` did it. The answers are in `results/held-back.jsonl` and
  `results/final-check.jsonl`, by ticket number.

### The practice tickets

The tickets are the 59 practice tickets. The AI is Claude Haiku 5.5, the cheapest Claude model. **The version in use is
Test A.** It ran three times on them, and every run gave the same answers. **It's now frozen:** a test fails if its
instructions, rules or guides change.

**One phrase changed after Test A was chosen, so it was scored again.** A product's name became "student information
system" in the grade guide and in ticket `p19`. The scores here are from that new run, round seven. All 59 practice
answers were the same as before.

| What it should do | Keyword search | AI in use |
|---|---|---|
| Pick the right procedure | 28 of 37 | 37 of 37 |
| Escalate when it should | 3 of 12 | 12 of 12 |
| Say that no procedure fits | 4 of 5 | 5 of 5 |
| Ask a question when the ticket is too vague | 0 of 5 | 5 of 5 |
| **Everything** | **35 of 59** | **59 of 59** |

- **Missed escalations:** the keyword search missed 9, such as a teacher whose email was taken over. The AI missed none.
- **Unnecessary escalations:** none from either.
- **Cost:** about half a cent to score all 59 tickets once, or less than a hundredth of a cent for each ticket.

### Known weaknesses

**It can miss a problem that has gone on for a week or more.** One of the vague tickets, `v15`, had no sound for two
weeks after two fixes, so it should be escalated. In round four, the AI missed that in one run of three, and gave the
Zoom guide instead. In round seven it was right all three times, but nothing was done to fix it, so it could happen
again. If a problem has lasted a week and two fixes have failed, escalate it, whatever Tier Check says.

**It can ask a question that doesn't help.** On `v12`, "His email is being weird", the AI asks where it happens, though
the ticket already says email. It did that in every run of rounds four and seven. It still escalated the ticket after
the reply.

**A possible next step for `v15` is Test B**, below. It got `v15` right every time, but missed another ticket every
time, so it isn't ready.

### How the version was chosen

Adding the follow-up question in round three made some answers worse, so two fixes were tested apart:

- **Test A (round four)** goes back to round two's instructions, and picks the question in a separate step.
- **Test B (round five)** is Test A, but code decides the week-long rule. The AI only reports the fixes tried and the
  number of days.

Each version ran three times. The counts add up all three runs, so one ticket missed every time counts as three.

| | Round two | Round three | Test A (round four) | Test B (round five) | Test A, new words, in use (round seven) |
|---|---|---|---|---|---|
| Practice tickets right | 177 of 177 | 171 of 177 | 177 of 177 | 174 of 177 | 177 of 177 |
| Vague tickets: says to ask first | not run | 51 of 51 | 51 of 51 | 51 of 51 | 51 of 51 |
| Vague tickets: picks a reasonable question | not run | 51 of 51 | 48 of 51 | 48 of 51 | 48 of 51 |
| Vague tickets: right after the reply | not run | 48 of 51 | 50 of 51 | 51 of 51 | 51 of 51 |
| **Missed escalations** | **0** | **3** | **1** | **3** | **0** |
| False alarms | 0 | 3 | 0 | 0 | 0 |
| Cost | $0.013 | $0.022 | $0.022 | $0.026 | $0.021 |

**The new wording didn't make Test A better.** The one answer that changed, `v15`, is about Zoom, and the new words are
about grades. The AI doesn't answer the same way every time, so a gap of one answer is most likely chance. It also
picked a different question in some runs of `v06`, `v07`, `v08`, `v13` and `v17`. All of those were reasonable ones.

**Test A was kept because it missed the fewest escalations** of the versions that had run on both sets by then.

- **Test A missed `v15` in one run of three.** So the AI doesn't always apply the week-long rule the same way.
- **Test B got `v15` right every time, but missed `p43` every time.** The caller says "third week now", and the AI said
  that the number of days was unknown. When the time is unknown, the rule doesn't apply.
- **The gap is small.** It comes down to two tickets, so it doesn't prove that one design is better.

In Test B, the AI got a fact wrong on 6 of the 57 practice tickets it saw, and on none of the vague ones. Only `p43`
changed an answer.

| Ticket | What the AI got wrong | Runs |
|---|---|---|
| `p18` | Counted typing in the pairing code as a fix. There were none | 3 of 3 |
| `p28` | Said 0 days. The caller didn't say | 1 of 3 |
| `p43` | Said the days were unknown. It was the third week | 3 of 3 |
| `p53` | Counted turning in work as a fix. There were none | 1 of 3 |
| `p54` | Said 0 days. The caller didn't say | 3 of 3 |
| `p55` | Said the days were unknown. It was 1 day | 2 of 3 |

### The vague tickets

- **The one unreasonable question is `v12`, in every run of Tests A and B.** The caller says an email is being weird,
  and the AI asks where it happens. It still escalated the ticket after the reply.
- **Asking for someone else's login is a privacy problem, not a stolen account.** Round three mixed them up on `v14` in
  one run of three. Now a separate step tells them apart, and `v14` was right in every run of both tests.
- **The question score is easy to pass.** Most tickets accept three of the six questions.
- **The replies are scripted.** Each one answers a set question, even when the AI picked a different one. In round
  seven it picked the set one in 14 of 51 tries, so these scores don't show how a whole conversation would go.

### Don't read the practice scores as the real accuracy

**The rule and two guides were changed after round one because of practice tickets.** In round one, the AI got 54 of the
55 tickets there were then. It missed `p43`, a problem in its third week after four fixes. After that:

- A rule was added: escalate when at least two reasonable fixes have been tried and the problem has lasted a week or
  more.
- The Zoom guide got two more sound steps, and the Google guide now says to clear the cache as well as the cookies.
- Four tickets were added to test the limits of the new rule.

So every round after the first was scored on tickets the changes were made for, and the version in use was picked by its
scores on them. The same person also made the procedures, the tickets and the answers, with help from AI, and the
keyword search's cutoffs were picked using 40 of these tickets.

**That's why there was a final test**, at the top of these scores. AI helped write its 40 held-back tickets too, so they
may sound like the practice ones. The other 20 are in `final-check.json`. Now that both sets have been
scored, a changed version would need new tickets for a fair test.

## Run it

You need Python 3.13. From this folder, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn tiercheck_app:app --port 8008 --no-access-log
```

Then open http://127.0.0.1:8008. Press Ctrl+C to stop it.

The samples need nothing else. Typed tickets need a Claude API sign-in or key, and **each one costs a little money**.
To sign in, run `ant auth login`, or set `ANTHROPIC_API_KEY`. The
[quickstart](https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart) shows how to get `ant`. Keep the key
on your own computer, and never put it in a file here. On your computer, the day's total is kept in
`.spending.sqlite3`, which git ignores.

`score.py` scores the keyword search, and needs no sign-in. `score_ai.py` needs one, and **it costs money to run.**
Each round is saved under its own number: `score_ai.py --round 8 --runs 3`.
`score_follow_up.py` and `score_reason.py` take the same options.

To run the tests, which send nothing and cost nothing:

```powershell
.venv\Scripts\python -m pip install -r requirements-dev.txt
.venv\Scripts\python -m pytest tests
```

On a Mac or Linux, use `.venv/bin/python` in place of `.venv\Scripts\python`.
