# tests/test_coach_redact.py
import pytest

from coach.explain import Reason
from coach.follow_up import summary
from coach.library import load_library
from coach.redact import REMOVED, redact
from coach.reply import handoff
from coach.tickets import PRACTICE, load_tickets

LIBRARY = load_library()


@pytest.mark.parametrize("text, secret", [
    ("His password is BlueTiger42.", "BlueTiger42"),
    ("password: sunshine", "sunshine"),
    ("Her password is blue tiger 42 and it won't work", "blue tiger 42"),
    ("The password's Sunny!day, I think", "Sunny!day"),
    ("He typed BlueTiger42 twice", "BlueTiger42"),
    ("Her PIN is 4821", "4821"),
    ("He used PIN 4821", "4821"),
    ("Student ID 4821 can't sign in", "4821"),
    ("student number is AB-20931", "AB-20931"),
    ("It's 1234567", "1234567"),
    ("Try 123-45-6789", "123-45-6789"),
])
def test_what_looks_like_a_password_or_id_is_removed(text, secret):
    assert secret not in redact(text)
    assert REMOVED in redact(text)


@pytest.mark.parametrize("text", [
    "It says the password is wrong", "The password is not working", "Error 500 since 8:30", "Out since 12-14-2026",
    "He waited 10 minutes, then 20minutes", "The username or password is incorrect.", "Grade 10, room 204",
])
def test_ordinary_words_and_numbers_stay(text):
    assert redact(text) == text


def test_no_practice_ticket_loses_a_word():
    assert [ticket.id for ticket in load_tickets(PRACTICE, LIBRARY) if redact(ticket.text) != ticket.text] == []


def test_a_summary_and_a_handoff_never_hold_a_password():
    said = summary("His password is BlueTiger42", "screen", "ID 20931")
    said += handoff(Reason("It broke"), "Typed BlueTiger42 again", "Out since BlueTiger42 stopped")
    assert "BlueTiger42" not in said and "20931" not in said
    assert said.count(REMOVED) == 4
