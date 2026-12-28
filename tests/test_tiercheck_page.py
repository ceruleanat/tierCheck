# tests/test_tiercheck_page.py
import json
import re
import socket
import threading
import time

import pytest
import uvicorn

from coach.keyword_search import KeywordSearch
from coach.ledger import FileLedger
from coach.limits import DAY_CAP, TICKETS_EACH, _today
from coach.samples import RESULTS
from coach.tickets import PRACTICE, load_tickets
from tiercheck_app import HERE, make_app

from .test_coach_ai import LIBRARY, Stand

GUIDE = {"emergency": "no", "guide": "zoom-class", "answer": "zoom-class"}
VAGUE = {"emergency": "no", "guide": "none", "answer": "ask", "question": "where"}
NOTHING = {"emergency": "no", "guide": "none", "answer": "none"}
URGENT = ("If someone may be in danger, call 911. If someone may be thinking about suicide, call or text 988. If private "
          "information is involved, don’t share it any further. Contact a person now.")
QUOTES = {"kind": "week-long", "words": "", "tried": [], "lasted": ""}


@pytest.fixture(scope="module")
def stand():
    return Stand()


@pytest.fixture
def ai(stand):
    return stand.reset()


class Book:
    """The spending file in use, so a test can start a new one while the site runs."""
    now = None

    def __getattr__(self, name):
        return getattr(self.now, name)


@pytest.fixture(scope="module")
def book():
    return Book()


@pytest.fixture(scope="module")
def address(stand, book):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    app = make_app(book, lambda: stand.client)
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", access_log=False))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "the site did not start in 10 seconds"
        time.sleep(0.02)
    yield f"http://127.0.0.1:{port}/"
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture(scope="module")
def browser():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as playwright:
        chromium = playwright.chromium.launch()
        yield chromium
        chromium.close()


@pytest.fixture
def page(browser, address, ai, book, tmp_path, request, monkeypatch):
    """The start screen, for a visitor who has typed nothing today. Fails if the browser blocks or breaks anything."""
    monkeypatch.setattr("tiercheck_app.visitor_address", lambda *_: request.node.name)
    book.now = FileLedger(tmp_path / "spending.sqlite3")
    context = browser.new_context(viewport={"width": 1280, "height": 860})
    opened, problems = context.new_page(), []
    opened.set_default_timeout(5000)
    opened.on("pageerror", lambda error: problems.append(str(error)))
    opened.on("console", lambda said: problems.append(said.text)
              if said.type == "error" and "Failed to load resource: the server responded with" not in said.text else None)
    opened.goto(address)
    yield opened
    context.close()
    assert problems == []


def until(page, view):
    page.wait_for_selector(f"#answer[data-view={view}]:not([aria-busy])")


def type_in(page, text, view):
    page.fill("#own", text)
    page.click("#find")
    until(page, view)


def face(page):
    shown = page.locator("img[src*='yue']")
    if not shown.count():
        return None
    assert shown.count() == 1 and shown.get_attribute("alt") == ""
    assert shown.evaluate("dog => dog.complete && dog.naturalWidth > 0")
    return re.search(r"yue-(\w+)\.svg", shown.get_attribute("src"))[1]


def test_yue_shows_the_right_face_or_none(page, ai, book):
    assert face(page) == "neutral", "the start screen"
    for sample, view, dog in (("p12", "guide", "happy"), ("v04", "question", "thinking"), ("p58", "escalate", "neutral"),
                              ("p25", "escalate", "neutral"), ("safety", "safety", None), ("p31", "nofit", "thinking")):
        page.click(f"#pick-{sample}")
        until(page, view)
        assert face(page) == dog, view
    ai.fail_after = 0
    type_in(page, "No sound", "unavailable")
    assert face(page) is None
    assert book.hold(_today(), DAY_CAP - book.spent(_today()), DAY_CAP)
    type_in(page, "No sound", "limit")
    assert face(page) is None
    page.click("#pick-p12")
    until(page, "guide")


def off(ai, book):
    ai.fail_after = 0


def day_spent(ai, book):
    assert book.hold(_today(), DAY_CAP - book.spent(_today()), DAY_CAP)


def uncounted(ai, book):
    book.now = FileLedger(HERE)


@pytest.mark.parametrize("stop, view, title", [
    (off, "unavailable", "The AI isn’t available"), (day_spent, "limit", "reached today’s limit"),
    (None, "limit", "used today’s typed tickets"), (uncounted, "limit", "Typed tickets are paused")])
def test_a_ticket_left_unanswered_says_who_to_contact_and_a_phrase_still_works(page, ai, book, stop, view, title):
    if stop:
        stop(ai, book)
    else:
        for _ in range(TICKETS_EACH):
            type_in(page, "No sound", "guide")
    before = None if stop == uncounted else book.spent(_today())
    asked = len(ai.sent)
    page.set_viewport_size({"width": 390, "height": 760})
    if not stop:
        page.click("#change")
    type_in(page, "He doesn't want to be here anymore", view)
    assert title in page.locator(".lead").inner_text()
    urgent = page.locator("#answer .urgent")
    assert urgent.inner_text() == URGENT
    assert urgent.evaluate("words => words.getBoundingClientRect().bottom <= innerHeight"), "seen without scrolling"
    if view == "limit":
        type_in(page, "Still no sound", view)
        assert len(ai.sent) == asked, "pressing the button again never gets past a limit"
        assert before is None or book.spent(_today()) == before
    asked = len(ai.sent)
    type_in(page, "He said he might hurt himself", "safety")
    assert "Contact a person now" in page.locator(".fixed").inner_text() and len(ai.sent) == asked
    page.click("#change")
    type_in(page, "She is not on the account and wants his grades", "escalate")
    assert "Share nothing" in page.locator("#answer").inner_text() and len(ai.sent) == asked


def test_the_page_says_made_up_tickets_only(page):
    note = page.locator(".demo").inner_text()
    assert note == "Use made-up tickets only. Don’t enter real names or private details."


def test_the_privacy_note_sits_beside_each_box(page):
    page.click("#pick-v04")
    until(page, "question")
    for box in ("#own", "#reply"):
        for width in (1280, 390):
            page.set_viewport_size({"width": width, "height": 860})
            if width == 390 and box == "#own":
                page.click("#change")
            note = page.locator(f"#{page.get_attribute(box, 'aria-describedby').split()[0]}")
            assert "AI service" in note.inner_text() and "real names or private details" in note.inner_text()
            above, below = note.bounding_box(), page.locator(box).bounding_box()
            assert 0 <= below["y"] - above["y"] - above["height"] <= 16


def test_it_works_by_keyboard_and_on_a_phone(page, ai):
    page.set_viewport_size({"width": 320, "height": 700})

    def reach(selector):
        for _ in range(60):
            if page.evaluate("wanted => document.activeElement.matches(wanted)", selector):
                return
            page.keyboard.press("Tab")
        raise AssertionError(f"Tab never reaches {selector}")

    def fits():
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        assert page.evaluate("document.activeElement.matches('.lead')"), "the answer is where the keyboard goes next"
        assert page.locator(".lead").evaluate("lead => lead.getBoundingClientRect().top >= 0 "
                                              "&& lead.getBoundingClientRect().bottom <= innerHeight")

    reach("#pick-v04")
    page.keyboard.press("Enter")
    until(page, "question")
    fits()
    reach("#use-reply")
    page.keyboard.press("Enter")
    until(page, "guide")
    fits()
    reach(".steps input")
    page.keyboard.press("Space")
    assert page.locator(".count").inner_text().endswith("1 of 6")
    reach("#stuck")
    page.keyboard.press("Enter")
    until(page, "handoff")
    fits()
    reach("#back")
    page.keyboard.press("Enter")
    until(page, "guide")
    assert page.locator(".steps input").first.is_checked(), "going back keeps the steps checked off"
    reach("#misfit")
    page.keyboard.press("Enter")
    until(page, "pick")
    fits()
    for sample, view in (("safety", "safety"), ("p58", "escalate"), ("p31", "nofit")):
        page.click("#change")
        page.click(f"#pick-{sample}")
        until(page, view)
        fits()
    page.click("#change")
    ai.fail_after = 0
    type_in(page, "W" * 600, "unavailable")
    fits()


def test_a_reply_stays_with_the_ticket_when_a_guide_is_followed(page, ai):
    ai.says = VAGUE
    type_in(page, "It broke", "question")
    ai.says = GUIDE
    page.fill("#reply", "In Zoom, no sound")
    page.click("#use-reply")
    until(page, "guide")
    ai.says = QUOTES
    page.click("#stuck")
    until(page, "handoff")
    assert "In Zoom, no sound" in page.locator(".said").inner_text()
    assert "In Zoom, no sound" in ai.sent[-1]["messages"][0]["content"], "a quote can come from the reply too"


def test_typed_words_are_only_ever_text(page, ai):
    ai.says = NOTHING
    typed = "<img src=x onerror=alert()> broke"
    type_in(page, typed, "nofit")
    ai.says = QUOTES
    page.click("#stuck")
    until(page, "handoff")
    assert typed in page.locator(".said").inner_text() and page.locator("img[src=x]").count() == 0
    assert page.url.endswith("/"), "nothing typed goes in the address"


def test_an_empty_box_says_what_to_do_and_leaves_the_answer_alone(page, ai):
    page.click("#pick-p12")
    until(page, "guide")
    page.click("#find")
    page.wait_for_selector("#own-wrong:not(:empty)")
    assert "Type what the caller said first" in page.locator("#own-wrong").inner_text()
    assert page.locator("#answer").get_attribute("data-view") == "guide" and ai.sent == []
    page.click("#stuck")
    until(page, "handoff")
    assert "live lesson" in page.locator(".said").inner_text(), "the handoff is still for the sample on screen"


def test_the_ai_can_be_asked_again_after_it_was_down(page, ai):
    ai.fail_after = 0
    type_in(page, "No sound", "unavailable")
    ai.reset()
    page.click("#again")
    until(page, "guide")


def test_a_server_error_is_not_blamed_on_the_ai(page):
    page.route("**/answer", lambda route: route.fulfill(status=500, json={"error": "Something broke here."}))
    page.click("#pick-p12")
    until(page, "unavailable")
    said = page.locator("#answer").inner_text()
    assert "Something broke here." in said and "AI" not in said and "still work" not in said
    page.unroute("**/answer")
    page.click("#again")
    until(page, "guide")


def test_an_outage_can_be_a_guide_instead(page):
    page.click("#pick-p25")
    until(page, "escalate")
    page.click("text=This isn’t an outage")
    until(page, "pick")
    page.click("#guide-canvas-app")
    until(page, "guide")
    page.click("#stuck")
    until(page, "handoff")
    assert "eleven calls" in page.locator(".said").inner_text()
    page.click("#pick-p58")
    until(page, "escalate")
    assert page.locator("#not-outage").count() == 0


def test_the_ticket_sits_beside_the_reason_and_under_it_on_a_phone(page):
    page.click("#pick-p58")
    until(page, "escalate")
    why, said = page.locator(".sheet").first.bounding_box(), page.locator(".said").bounding_box()
    assert said["y"] == why["y"] and said["x"] >= why["x"] + why["width"]
    page.set_viewport_size({"width": 390, "height": 860})
    why, said = page.locator(".sheet").first.bounding_box(), page.locator(".said").bounding_box()
    assert said["x"] == why["x"] and said["y"] >= why["y"] + why["height"]


def test_the_handoff_is_copied_or_shown_to_copy_by_hand(page):
    page.context.grant_permissions(["clipboard-read", "clipboard-write"])
    page.click("#pick-p58")
    until(page, "escalate")
    page.click("#copy")
    page.wait_for_selector("text=Copied.")
    copied = page.evaluate("navigator.clipboard.readText()")
    assert copied.startswith("Problem:") and "- She rejoined" in copied
    page.evaluate("() => { navigator.clipboard.writeText = () => Promise.reject(); }")
    page.click("#copy")
    assert page.locator("[aria-label='The handoff']").input_value().startswith("Problem:")


def test_the_scores_on_the_page_are_the_saved_ones():
    html = (HERE / "templates" / "index.html").read_text(encoding="utf-8")
    shown = {name: (int(value), int(most)) for name, value, most
             in re.findall(r'<progress id="(\w+)".*?value="(\d+)" max="(\d+)"', html)}
    tickets, search = load_tickets(PRACTICE, LIBRARY), KeywordSearch(LIBRARY)
    saved = [json.loads(line) for line in (RESULTS / "round-4.jsonl").read_text(encoding="utf-8").splitlines()]
    right = {ticket.id: ticket.answer for ticket in tickets}
    for run in {entry["run"] for entry in saved}:
        assert sum(right[entry["ticket"]] == entry["answer"] for entry in saved if entry["run"] == run) == shown["ai"][0]
    assert shown["keyword"] == (sum(search.answer(ticket.text) == ticket.answer for ticket in tickets), len(tickets))
    assert shown["ai"][1] == len(tickets)
    after = [json.loads(line) for line in (RESULTS / "round-4-follow-up.jsonl").read_text(encoding="utf-8").splitlines()]
    week = [entry["answer"] for entry in after if entry["ticket"] == "v15"]
    assert (len(week), week.count("escalate")) == (3, 2), "the page says it missed one in 1 of 3 tries"


def test_the_final_scores_on_the_page_are_the_saved_ones():
    """The two final logs are the only ones not named for a round. They hold ids and answers, never a ticket's text."""
    html = (HERE / "templates" / "index.html").read_text(encoding="utf-8")
    said, final = html[html.index("never seen"):].split("</p>")[0], []
    for log in (path for path in RESULTS.glob("*.jsonl") if not path.name.startswith("round-")):
        entries = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
        final.append(f"{sum(entry['answer'] == entry['right'] for entry in entries)} of {len(entries)}")
        assert all(entry["answer"] == "escalate" for entry in entries if entry["right"] == "escalate"), "it missed none"
    assert sorted(re.findall(r"\d+ of \d+", said)) == sorted(final) and len(final) == 2
    assert "missed no escalations" in said and "comes next" not in html
