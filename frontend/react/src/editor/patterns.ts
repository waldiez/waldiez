/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Patterns: shortcuts for inserting, not types (editor.md, Patterns). Each
 * writes plain schema 1 into the flow: a conversation with placeholder
 * participants and its routing, run after the flow's others (or first, when it
 * has none). Nothing says afterwards that a pattern made it: it edits like
 * anything drawn by hand. The placeholders' prompts are empty, so the problems
 * panel lists what is left to fill. Each insert is one step to undo, and the
 * new conversation is selected.
 */
import { DEFAULT_MAX_TURNS, type Id, type JsonObject, type JsonValue } from "../flow";
import { freeId, runLast, startsFrom, type Changed } from "./changes";
import { getIn, isObject, setIn } from "./doc";

export type PatternName =
    "chat" | "group_chat" | "reflection" | "handoffs" | "nested" | "choose" | "sequence";

/** Each pattern's name in the Library, and what it makes. */
export const PATTERNS: readonly (readonly [PatternName, string, string])[] = [
    [
        "chat",
        "Chat",
        "An assistant answering what the run is given, then a person and it taking turns, until the person says bye, quit or exit",
    ],
    ["group_chat", "Group chat", "Three participants taking turns, in order"],
    [
        "reflection",
        "Reflection loop",
        "A writer and a critic, back and forth, until the critic says APPROVED",
    ],
    ["handoffs", "Handoffs", "A triage passing the turn to one of two specialists, who finish it"],
    [
        "nested",
        "Nested chat",
        "A lead who asks a smaller conversation when it writes ASK, and answers with what it says",
    ],
    ["choose", "Model picks the speaker", "A model picks which of two experts answers the dispatcher"],
    ["sequence", "Sequence", "Two steps run one after the other, each given what the one before ended with"],
];

type Kind = "llm" | "human";

/**
 * An id for one of ``section``: ``base`` when it is free, else the first free
 * ``base``-1, ``base``-2…; with ``numbered``, always one of those (the
 * second of two experts is expert-2, or expert-4 when there were two already).
 */
function idFrom(
    doc: JsonObject,
    section: "participants" | "conversations",
    base: string,
    numbered = false,
): Id {
    return !numbered && getIn(doc, [section, base]) === undefined ? base : freeId(doc, [section], base);
}

/** A flow being added to: what it is so far, and a placeholder participant added as it is asked for. */
interface Draft {
    readonly doc: () => JsonObject;
    readonly add: (base: string, kind?: Kind, numbered?: boolean) => Id;
    readonly set: (path: readonly (string | number)[], value: JsonValue) => void;
}

function draft(doc: JsonObject): Draft {
    let current = doc;
    return {
        doc: () => current,
        add: (base, kind = "llm", numbered = false) => {
            const id = idFrom(current, "participants", base, numbered);
            current = setIn(
                current,
                ["participants", id],
                kind === "llm" ? { kind, name: id, prompt: "" } : { kind, name: id },
            );
            return id;
        },
        set: (path, value) => {
            current = setIn(current, path, value);
        },
    };
}

/** ``doc`` with ``conversation`` added under an id from ``base`` and run last; it is selected. */
function inserted(doc: JsonObject, base: string, conversation: JsonObject, numbered = false): Changed {
    const cid = idFrom(doc, "conversations", base, numbered);
    const next = runLast(setIn(doc, ["conversations", cid], conversation), cid);
    return { doc: next, selection: { kind: "conversation", id: cid } };
}

const from = (participant: Id): JsonObject => ({ kind: "from", participant });
const ROUND_ROBIN: JsonObject = { kind: "round_robin" };

/** A conversation of ``participants`` that ``speaker`` starts, from what a run of ``doc`` gives it. */
function conversationOf(
    doc: JsonObject,
    speaker: Id,
    participants: readonly Id[],
    rest: JsonObject,
): JsonObject {
    return { participants, start: { speaker, message: startsFrom(doc) }, ...rest };
}

// ── routing: what a pattern makes of a conversation's turns ──────────────────

/** Taking turns, until ``you`` says bye, quit or exit. */
export function byeRouting(you: Id): JsonObject {
    const words = ["bye", "quit", "exit"].map(text => ({ kind: "text_equals", text }));
    const bye = {
        id: "bye",
        when: { kind: "all", of: [from(you), { kind: "any", of: words }] },
        then: { kind: "terminate", reason: "bye" },
    };
    return { transitions: [bye], default: ROUND_ROBIN };
}

/** Taking turns, until ``critic`` says APPROVED. */
function approvedRouting(critic: Id): JsonObject {
    const approved = {
        id: "approved",
        priority: 10,
        when: { kind: "all", of: [from(critic), { kind: "text_contains", text: "APPROVED" }] },
        then: { kind: "terminate", reason: "approved" },
    };
    return { transitions: [approved], default: ROUND_ROBIN };
}

/** After ``dispatcher``, ``model`` picks one of ``experts``; after that one, the end. */
function dispatchRouting(dispatcher: Id, experts: readonly Id[], model: Id): JsonObject {
    const dispatch = {
        id: "dispatch",
        when: from(dispatcher),
        then: { kind: "choose", among: experts, by: { model } },
    };
    return { transitions: [dispatch], default: { kind: "terminate", reason: "answered" } };
}

// ── inserting ────────────────────────────────────────────────────────────────

/**
 * The assistant first: a conversation's start message is given to its first
 * speaker, so a person first would be shown the run's input and then asked
 * for a first message all over again.
 */
function chat(doc: JsonObject): Changed {
    const d = draft(doc);
    const assistant = d.add("assistant");
    const you = d.add("you", "human");
    return inserted(
        d.doc(),
        "chat",
        conversationOf(doc, assistant, [assistant, you], {
            routing: byeRouting(you),
            max_turns: 20,
            result: { from: "participant", participant: assistant },
        }),
    );
}

function groupChat(doc: JsonObject): Changed {
    const d = draft(doc);
    const first = d.add("agent", "llm", true);
    const ids = [first, d.add("agent", "llm", true), d.add("agent", "llm", true)];
    const rest = { routing: { default: ROUND_ROBIN }, max_turns: 6 };
    return inserted(d.doc(), "group-chat", conversationOf(doc, first, ids, rest));
}

function reflection(doc: JsonObject): Changed {
    const d = draft(doc);
    const writer = d.add("writer");
    const critic = d.add("critic");
    return inserted(
        d.doc(),
        "reflection",
        conversationOf(doc, writer, [writer, critic], {
            routing: approvedRouting(critic),
            max_turns: 6,
            result: { from: "participant", participant: writer },
        }),
    );
}

function handoffs(doc: JsonObject): Changed {
    const d = draft(doc);
    const triage = d.add("triage");
    const specialists = [d.add("specialist", "llm", true), d.add("specialist", "llm", true)];
    d.set(["participants", triage, "handoffs"], { to: specialists });
    for (const specialist of specialists) {
        d.set(["participants", specialist, "handoffs"], { finish: true });
    }
    // Nobody taking the turn is a failure: the handoffs are what moves it.
    const nobody = { kind: "terminate", reason: "nobody took it", outcome: "failure" };
    const rest = { routing: { default: nobody }, max_turns: 10 };
    return inserted(d.doc(), "handoffs", conversationOf(doc, triage, [triage, ...specialists], rest));
}

function nested(doc: JsonObject): Changed {
    const d = draft(doc);
    const lead = d.add("lead");
    const first = d.add("expert", "llm", true);
    const second = d.add("expert", "llm", true);
    // The inner conversation is reached only from the lead's: it is not run on its own.
    const inner = idFrom(d.doc(), "conversations", "ask");
    d.set(["conversations", inner], {
        participants: [first, second],
        start: { speaker: first, message: "{input.text}" },
        routing: { default: ROUND_ROBIN },
        max_turns: 2,
        result: { from: "last" },
    });
    const ask = {
        id: "ask",
        when: { kind: "text_contains", text: "ASK" },
        then: { kind: "conversation", conversation: inner, message: "{last.text}" },
    };
    return inserted(
        d.doc(),
        "nested",
        conversationOf(doc, lead, [lead], {
            routing: { transitions: [ask], default: { kind: "terminate", reason: "answered" } },
            max_turns: 6,
        }),
    );
}

/** The model the flow picks with: its first, or a new `default` on the system model when it has none. */
function pickingModel(d: Draft): Id {
    const models = getIn(d.doc(), ["models"]);
    const first = isObject(models) ? Object.keys(models)[0] : undefined;
    if (first !== undefined) {
        return first;
    }
    d.set(["models", "default"], { provider: "system" });
    return "default";
}

function choose(doc: JsonObject): Changed {
    const d = draft(doc);
    const model = pickingModel(d);
    const dispatcher = d.add("dispatcher");
    const experts = [d.add("expert", "llm", true), d.add("expert", "llm", true)];
    return inserted(
        d.doc(),
        "choose",
        conversationOf(doc, dispatcher, [dispatcher, ...experts], {
            routing: dispatchRouting(dispatcher, experts, model),
            max_turns: 4,
        }),
    );
}

/** Two one-turn steps; the second is selected. */
function sequence(doc: JsonObject): Changed {
    const step = (before: JsonObject): Changed => {
        const d = draft(before);
        const id = d.add("step", "llm", true);
        const one = conversationOf(before, id, [id], { routing: { default: ROUND_ROBIN }, max_turns: 1 });
        return inserted(d.doc(), "step", one, true);
    };
    return step(step(doc).doc);
}

const INSERTS: Readonly<Record<PatternName, (doc: JsonObject) => Changed>> = {
    chat,
    group_chat: groupChat,
    reflection,
    handoffs,
    nested,
    choose,
    sequence,
};

/** ``doc`` with ``pattern`` inserted, run after its other conversations; the new conversation is selected. */
export function insertPattern(doc: JsonObject, pattern: PatternName): Changed {
    return INSERTS[pattern](doc);
}

// ── a pattern dropped on a conversation ──────────────────────────────────────

/** A role a rerouted conversation needs: a placeholder's id base, kind, and whether it is numbered. */
type Role = readonly [base: string, kind: Kind, numbered: boolean];

/**
 * What each pattern that can makes of a conversation's routing, from its
 * participants in turn order, the roles it needs filled first (a
 * conversation with fewer participants gets placeholders for the rest), and
 * the turns it needs (its insert's `max_turns`: a conversation capped lower is
 * raised to it, as a reflection on a one-turn step could never go back). The
 * others (handoffs, nested chat, sequence) are more than a routing: they are
 * inserted.
 */
const REROUTES: Partial<
    Record<
        PatternName,
        {
            readonly roles: readonly Role[];
            readonly turns: number;
            readonly routing: (members: readonly Id[], d: Draft) => JsonObject;
        }
    >
> = {
    group_chat: { roles: [], turns: 6, routing: () => ({ default: ROUND_ROBIN }) },
    chat: {
        roles: [
            ["assistant", "llm", false],
            ["you", "human", false],
        ],
        turns: 20,
        routing: ([, you = ""]) => byeRouting(you),
    },
    reflection: {
        roles: [
            ["writer", "llm", false],
            ["critic", "llm", false],
        ],
        turns: 6,
        routing: ([, critic = ""]) => approvedRouting(critic),
    },
    choose: {
        roles: [
            ["dispatcher", "llm", false],
            ["expert", "llm", true],
        ],
        turns: 4,
        routing: ([dispatcher = "", ...experts], d) => dispatchRouting(dispatcher, experts, pickingModel(d)),
    },
};

/** What a pattern dropped on a conversation did: the change, and the words that say so. */
export interface Rerouted extends Changed {
    /** The placeholders added to fill the pattern's roles, in turn order. */
    readonly added: readonly Id[];
    /** Whether the conversation had a routing of its own, which is gone. */
    readonly replaced: boolean;
    /** The `max_turns` it was raised to, when it was capped lower than the pattern needs. */
    readonly raised?: number;
}

/**
 * ``doc`` with the routing of ``cid`` made over as ``pattern`` makes one, its
 * participants and everything else kept (editor.md, Patterns: dropped on an
 * existing frame), but for a `max_turns` lower than the pattern's. Roles the pattern needs and the conversation has no
 * participant for are filled with placeholders, joined after its own;
 * undefined when the pattern is more than a routing. The conversation is
 * selected.
 */
export function reroute(doc: JsonObject, cid: Id, pattern: PatternName): Rerouted | undefined {
    const members = getIn(doc, ["conversations", cid, "participants"]);
    const reroutes = REROUTES[pattern];
    if (reroutes === undefined || !Array.isArray(members)) {
        return undefined;
    }
    const d = draft(doc);
    const own = members.filter(m => typeof m === "string");
    const added = reroutes.roles
        .slice(own.length)
        .map(([base, kind, numbered]) => d.add(base, kind, numbered));
    const all = [...own, ...added];
    if (added.length > 0) {
        d.set(["conversations", cid, "participants"], all);
    }
    const routing = reroutes.routing(all, d);
    const cap = getIn(doc, ["conversations", cid, "max_turns"]);
    const raised = (typeof cap === "number" ? cap : DEFAULT_MAX_TURNS) < reroutes.turns;
    if (raised) {
        d.set(["conversations", cid, "max_turns"], reroutes.turns);
    }
    return {
        doc: setIn(d.doc(), ["conversations", cid, "routing"], routing),
        selection: { kind: "conversation", id: cid },
        added,
        replaced: getIn(doc, ["conversations", cid, "routing"]) !== undefined,
        ...(raised ? { raised: reroutes.turns } : {}),
    };
}
