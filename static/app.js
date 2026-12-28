// static/app.js
import * as views from "./views.js";

const { samples, guides, each } = JSON.parse(document.getElementById("data").textContent);
const find = (id) => document.getElementById(id);
const own = find("own");
// Longer than the server can take, so its own answer always comes first.
const PATIENCE = 90000;
const UNFOLDED = new Set(["start", "limit", "unavailable"]);

// The ticket on screen: a sample's id or typed text, then its question, its reply, the guide being followed, and the
// steps checked off in each guide. It changes only when an answer arrives.
let ticket = null;
let turn = 0;

function show(name, details = {}) {
    const answer = find("answer");
    answer.dataset.view = name;
    answer.removeAttribute("aria-busy");
    answer.replaceChildren(...views[name](details, act));
    find("say").textContent = "";
    find("tickets").classList.toggle("folded", !UNFOLDED.has(name));
    if (name === "start") return;
    answer.querySelector(".lead").focus({ preventScroll: true });
    answer.scrollIntoView({ block: matchMedia("(max-width: 900px)").matches ? "start" : "nearest" });
}

const fresh = (said) => ({ ...said, worked: new Map() });

function hold(next) {
    ticket = next;
    for (const pick of find("picks").querySelectorAll("button")) {
        pick.setAttribute("aria-pressed", pick.id === `pick-${ticket.sample}`);
    }
    find("typed").hidden = !ticket.text;
    find("typed").textContent = ticket.text ? `“${ticket.text}”` : "";
}

async function post(path, sent) {
    try {
        const response = await fetch(path, {
            method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(sent),
            signal: AbortSignal.timeout(PATIENCE) });
        return await response.json();
    } catch {
        return { view: "unavailable", offline: true };
    }
}

const busy = (button) => button?.getAttribute("aria-disabled") === "true";

// Sends the ticket and shows the answer, unless something newer is on screen by then. `wrong` is where a message about
// the typed words goes.
async function send(path, next, { extra = {}, pressed, wrong } = {}) {
    if (busy(pressed)) return;
    const mine = ++turn;
    const label = pressed?.textContent;
    if (wrong) wrong.textContent = "";
    if (pressed) {
        pressed.setAttribute("aria-disabled", "true");
        pressed.textContent = "Working on it…";
        find("answer").setAttribute("aria-busy", "true");
        find("say").textContent = "Working on it. This can take a few seconds.";
    }
    const { sample, text, question, reply } = next;
    const said = await post(path, { ...(sample ? { sample } : { text, question }), reply, ...extra });
    if (pressed) {
        pressed.removeAttribute("aria-disabled");
        pressed.textContent = label;
    }
    if (mine !== turn) return;
    if (said.error && wrong) {
        find("answer").removeAttribute("aria-busy");
        find("say").textContent = "";
        wrong.textContent = said.error;
        wrong.closest("form").querySelector("textarea").focus();
        return;
    }
    hold(next);
    ticket.again = () => send(path, next, { extra, pressed: find("again") });
    if (said.view === "guide") {
        act.guide(said.guide, false);
        return;
    }
    if (said.view === "question") ticket.question = said.question;
    show(said.error ? "unavailable" : said.view,
        { ...said, each, replied: Boolean(reply), guide: said.view === "handoff" ? next.guide : said.guide });
}

const act = {
    longest: own.maxLength,
    again: () => ticket.again(),
    pick: () => {
        turn += 1;
        ticket.guide = undefined;
        show("pick", { guides });
    },
    guide: (id, byHand = true) => {
        turn += 1;
        ticket.guide = id;
        if (!ticket.worked.has(id)) ticket.worked.set(id, { done: new Set(), byHand });
        show("guide", { guide: guides.find((guide) => guide.id === id), ...ticket.worked.get(id) });
    },
    reply: (words) => send("/reply", { ...ticket, reply: words }, { pressed: find("use-reply"), wrong: find("reply-wrong") }),
    handoff: () => {
        const done = ticket.guide ? [...ticket.worked.get(ticket.guide).done] : [];
        send("/handoff", ticket, { extra: { guide: ticket.guide, done }, pressed: find("stuck") ?? find("skip-reply") });
    },
};

for (const { id, text } of samples) {
    find("picks").append(views.make("li", {}, views.make("button", {
        type: "button", className: "pick", id: `pick-${id}`, "aria-pressed": "false",
        onclick: () => send("/answer", fresh({ sample: id })) }, text)));
}

find("change").addEventListener("click", () => {
    find("tickets").classList.remove("folded");
    find("picks").querySelector("button").focus();
});

find("own-form").addEventListener("submit", (event) => {
    event.preventDefault();
    send("/answer", fresh({ text: own.value }), { pressed: find("find"), wrong: find("own-wrong") });
});

show("start");
