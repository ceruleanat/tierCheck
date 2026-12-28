// static/views.js
// Builds each answer screen. Words are always added as text, never as HTML, because some of them were typed by visitors.

const curly = (text) => text.replace(/'/g, "’");

export function make(tag, props = {}, ...children) {
    const node = document.createElement(tag);
    for (const [name, value] of Object.entries(props)) {
        if (name in node) node[name] = value;
        else node.setAttribute(name, value);
    }
    node.append(...children.flat().map((child) => (typeof child === "string" ? curly(child) : child)));
    return node;
}

const you = (text) => make("b", {}, text);

// Her picture is decoration: the words beside it say everything, so screen readers skip it.
const yue = (face, ...says) => make("div", { className: "yue" },
    make("img", { src: `/static/yue/yue-${face}.svg`, alt: "", width: 60, height: 60 }),
    make("p", { className: "lead", tabIndex: -1 }, ...says));

const button = (id, text, onclick, className = "") => make("button", { type: "button", id, className, onclick }, text);
const actions = (...buttons) => make("div", { className: "actions" }, ...buttons);
const heading = (text, props = {}) => make("h2", props, text);
const kind = (text) => make("p", { className: "kind" }, text);
const alone = (title) => heading(title, { className: "lead", tabIndex: -1 });

export const start = () => [yue("neutral", "Pick a ticket and I’ll suggest what to do. ", you("You decide."))];

export function guide({ guide, byHand, done }, act) {
    const count = make("span", {}, "");
    const tally = () => { count.textContent = `${done.size} of ${guide.steps.length}`; };
    const steps = guide.steps.map((step, index) => {
        const number = index + 1;
        const box = make("input", { type: "checkbox", checked: done.has(number), onchange: () => {
            if (box.checked) done.add(number);
            else done.delete(number);
            tally();
        } });
        return make("li", {}, make("label", {}, box, make("span", {}, step.do, make("small", {}, `Worked if: ${step.check}`))));
    });
    tally();
    const note = make("p", { className: "good", role: "status" });
    return [
        byHand ? yue("happy", "Here’s the guide you picked. ", you("You decide:"), " does it match what the caller said?")
            : yue("happy", "I think this guide fits. ", you("You decide:"), " does it match what the caller said?"),
        make("div", {}, kind(byHand ? "You picked this guide" : "AI suggests this guide"), heading(guide.title)),
        make("p", { className: "count" }, make("span", {}, "Check off each step you try."), count),
        make("ol", { className: "steps" }, steps),
        actions(button("fixed", "It’s fixed", () => { note.textContent = "Good. Write what fixed it in your ticket."; }, "main"),
            button("stuck", "Still stuck: write a handoff", act.handoff),
            button("misfit", "This guide doesn’t fit", act.pick, "link")),
        note,
    ];
}

export function question({ asks, keep, reply }, act) {
    const wrong = make("p", { id: "reply-wrong", className: "wrong", role: "alert" });
    const box = make("textarea", { id: "reply", value: reply, maxLength: act.longest,
        "aria-describedby": "reply-privacy reply-once reply-wrong" });
    const note = document.getElementById("privacy").cloneNode(true);
    note.id = "reply-privacy";
    const form = make("form", { className: "own", id: "reply-form", noValidate: true },
        make("label", { htmlFor: "reply" }, "What did they say?"), note, box,
        make("p", { id: "reply-once", className: "soft" }, `${keep} This is the only question. After it, you get a guide or a handoff.`),
        wrong,
        actions(make("button", { id: "use-reply", className: "main" }, "Use this reply"),
            button("skip-reply", "Write a handoff instead", act.handoff)));
    form.addEventListener("submit", (event) => {
        event.preventDefault();
        act.reply(box.value);
    });
    return [
        yue("thinking", "I can’t tell which guide fits yet. ", you("You decide"), " whether to ask this."),
        make("div", {}, kind("AI suggests one question"), heading(asks, { className: "ask" })),
        form,
    ];
}

const sheet = (rows, name = "") => make("div", { className: `sheet ${name}` }, make("dl", {}, rows.flatMap(([title, lines]) =>
    [make("dt", {}, title), ...lines.map((line) => make("dd", {}, line))])));
const beside = (rows, said) => make("div", { className: "beside" }, sheet(rows), sheet(said, "said"));

function copying(text) {
    const said = make("p", { className: "soft", role: "status" }, "Copying is all it does. Nothing is sent to anyone.");
    const copy = async () => {
        try {
            await navigator.clipboard.writeText(text);
            said.textContent = "Copied. Paste it into your ticket. Nothing was sent to anyone.";
        } catch {
            const box = make("textarea", { value: text, readOnly: true, rows: 10, "aria-label": "The handoff" });
            said.replaceChildren("This browser wouldn’t copy it. The text is below, so you can copy it yourself.", box);
            box.select();
        }
    };
    return [button("copy", "Copy the handoff", copy, "main"), said];
}

export function escalate({ title, message, ai, guide, outage, rows, said: typed, text }, act) {
    const [copy, said] = copying(text);
    return [
        yue("neutral", "I’d escalate this one. ", you("You decide."), " Read the handoff before you send it."),
        make("div", {}, kind(ai ? "AI suggests escalating" : "A fixed rule says to escalate"), heading(title)),
        ...(message ? [make("p", { className: "note" }, message)] : []),
        beside(rows, typed),
        actions(copy, ...(guide ? [button("back", "Don’t escalate: show the guide", () => act.guide(guide))] : []),
            ...(outage ? [button("not-outage", "This isn’t an outage", act.pick)] : [])),
        said,
    ];
}

export function handoff({ title, rows, said: typed, text, guide }, act) {
    const [copy, said] = copying(text);
    return [
        yue("neutral", "Here’s the handoff. ", you("You decide:"), " read it before you send it."),
        make("div", {}, kind("Handoff for the next person"), heading(title)),
        beside(rows, typed),
        actions(copy, guide ? button("back", "Back to the guide", () => act.guide(guide)) : button("back", "Pick a guide instead", act.pick)),
        said,
    ];
}

export const nofit = ({ message }, act) => [
    yue("thinking", "I don’t have a guide for this one. ", you("You decide"), " where it goes."),
    make("div", {}, kind("AI found no guide"), heading(message)),
    actions(button("stuck", "Write a handoff", act.handoff, "main"), button("misfit", "Pick a guide myself", act.pick)),
];

export const pick = ({ guides }, act) => [
    yue("thinking", "Let’s find another guide. ", you("You decide"), " which one fits."),
    heading("Pick a guide"),
    make("ul", { className: "steps" }, guides.map((each) => make("li", {}, button(`guide-${each.id}`, each.title, () => act.guide(each.id), "pick")))),
    actions(button("stuck", "None of these fit: write a handoff", act.handoff)),
];

// The rest never show Yue: these are the fixed safety message, a limit, and something going wrong.
export const safety = ({ title, message }) => [alone(title), make("p", { className: "fixed" }, message)];

const LIMITS = {
    visitor: ["You’ve used today’s typed tickets", (each) => `Each visitor gets ${each} a day. You can type more within 24 hours.`],
    day: ["Typed tickets have reached today’s limit", () => "This demo has a small daily budget, and today’s is used up. Typed tickets are back within 24 hours."],
    uncounted: ["Typed tickets are paused", () => "Tier Check can’t check its daily limit right now, so it isn’t sending tickets to the AI. Try again in a few minutes."],
};

// On every screen that leaves a ticket unanswered, because nothing has checked it for an emergency.
const urgent = () => make("p", { className: "note urgent" }, "If someone may be in danger, call 911. If someone may be thinking about suicide, call or text 988. If private information is involved, don’t share it any further. Contact a person now.");

const instead = (replied, act) => (replied ? [button("stuck", "Write a handoff instead", act.handoff)] : []);

export const limit = ({ why, each, replied }, act) => [
    alone(LIMITS[why][0]),
    make("p", {}, LIMITS[why][1](each)),
    urgent(),
    make("p", {}, make("b", {}, "The sample tickets still work."), " Pick any sample on this page. Their answers are saved."),
    ...(replied ? [actions(...instead(replied, act))] : []),
];

export const unavailable = ({ offline, error, replied }, act) => [
    alone(offline ? "Tier Check can’t be reached" : error ? "That didn’t work" : "The AI isn’t available right now"),
    make("p", {}, offline ? "Your ticket wasn’t answered. Check your internet connection, then try again."
        : error ?? "Your ticket wasn’t answered. Nothing is wrong with what you typed."),
    urgent(),
    ...(offline || error ? [] : [make("p", {}, make("b", {}, "The sample tickets still work."), " Their answers are saved.")]),
    actions(button("again", "Try again", act.again, "main"), ...instead(replied, act), button("misfit", "Pick a guide myself", act.pick)),
];
