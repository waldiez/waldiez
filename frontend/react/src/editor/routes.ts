/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Routing as the inspector edits it: the kinds of condition and target, in
 * words, and what each kind starts as when it is chosen. Switching kind keeps
 * what still fits (a text stays a text; `all`, `any` and `not` take in the
 * condition that was there), so a slip of the select loses little, and undo
 * brings back the rest.
 */
import { readJson, type Expression, type Id, type JsonObject, type JsonValue } from "../flow";
import { isObject } from "./doc";
import type { Words } from "./names";

/** What a conversation's routing can name: its participants, and the flow's tools, models and other conversations. */
export interface Scope {
    readonly members: readonly Id[];
    readonly tools: readonly Id[];
    readonly models: readonly Id[];
    /** The other conversations, which a `conversation` target can run. */
    readonly conversations: readonly Id[];
    /** The template expressions a target's text (a message, a prompt) can use, after a turn. */
    readonly offers: readonly Expression[];
    /** How participants and conversations are shown: by name. */
    readonly words: { readonly participant: Words; readonly conversation: Words };
}

/** The kinds of condition, each with the word its row starts with. */
export const CONDITION_KINDS: readonly (readonly [string, string])[] = [
    ["text_contains", "says"],
    ["text_equals", "says only"],
    ["from", "by"],
    ["tool_called", "tool called"],
    ["context_equals", "context"],
    ["always", "always"],
    ["all", "all of"],
    ["any", "any of"],
    ["not", "not"],
];

/** The kinds of target, each with the word its row starts with. */
export const TARGET_KINDS: readonly (readonly [string, string])[] = [
    ["participant", "speaker"],
    ["round_robin", "next in turn"],
    ["stay", "same speaker"],
    ["initiator", "first speaker"],
    ["choose", "a choice"],
    ["terminate", "end"],
    ["conversation", "conversation"],
];

/** The kind of a condition or target as the document has it, if it says one. */
export function kindOf(value: JsonValue | undefined): string | undefined {
    return isObject(value) && typeof value["kind"] === "string" ? value["kind"] : undefined;
}

/** A field of ``value``, when it is an object that has one. */
export function fieldOf(value: JsonValue | undefined, key: string): JsonValue | undefined {
    return isObject(value) && Object.hasOwn(value, key) ? value[key] : undefined;
}

function textOf(value: JsonValue | undefined): string {
    const text = fieldOf(value, "text");
    return typeof text === "string" && text !== "" ? text : "DONE";
}

type Making = (kind: string, before: JsonValue | undefined, scope: Scope) => JsonObject;

const saying: Making = (kind, before) => ({ kind, text: textOf(before) });
const wrapped = (before: JsonValue | undefined): JsonObject =>
    isObject(before) ? before : { kind: "always" };

/** How each kind of condition is made from the one before it. */
const CONDITIONS: Readonly<Record<string, Making>> = {
    text_contains: saying,
    text_equals: saying,
    from: (kind, _before, scope) => ({ kind, participant: scope.members[0] ?? "" }),
    tool_called: (kind, _before, scope) => ({ kind, tool: scope.tools[0] ?? "" }),
    context_equals: kind => ({ kind, key: "", value: "" }),
    all: (kind, before) => ({ kind, of: [wrapped(before)] }),
    any: (kind, before) => ({ kind, of: [wrapped(before)] }),
    not: (kind, before) => ({ kind, condition: wrapped(before) }),
};

/** A condition of ``kind``, from the one ``before`` it, in ``scope``; `always` for a kind it does not know. */
export function conditionOf(kind: string, before: JsonValue | undefined, scope: Scope): JsonObject {
    const making = CONDITIONS[kind];
    return making === undefined ? { kind: "always" } : making(kind, before, scope);
}

/** A target of ``kind``, in ``scope``. */
export function targetOf(kind: string, scope: Scope): JsonObject {
    switch (kind) {
        case "participant":
            return { kind, participant: scope.members[0] ?? "" };
        case "choose":
            return { kind, among: [...scope.members], by: { random: true } };
        case "conversation":
            // Of several, the reader picks: one called leaves the sequence (`calledOnly`).
            return scope.conversations.length > 1
                ? { kind }
                : { kind, conversation: scope.conversations[0] ?? "" };
        case "terminate":
            return { kind, reason: "done" };
        default:
            return { kind };
    }
}

/**
 * A new transition: when the turn says DONE, the conversation ends. Something
 * to change, rather than nothing: an empty one would not be a flow.
 */
export function newTransition(ids: readonly Id[]): JsonObject {
    let n = 1;
    while (ids.includes(`t-${String(n)}`)) {
        n += 1;
    }
    return {
        id: `t-${String(n)}`,
        when: { kind: "text_contains", text: "DONE" },
        then: { kind: "terminate", reason: "done" },
    };
}

/** A context value as it is typed: JSON when it reads as JSON (`readJson`), else the text itself. */
export function valueOfText(text: string): JsonValue {
    try {
        return readJson(text) as JsonValue;
    } catch {
        return text;
    }
}

/** How a context value is shown to type over: a string as itself unless it would read as JSON. */
export function textOfValue(value: JsonValue | undefined): string {
    if (value === undefined) {
        return "";
    }
    if (typeof value === "string" && valueOfText(value) === value) {
        return value;
    }
    return JSON.stringify(value);
}

// ── in a few words: a transition's row in its conversation ────────────────────

const quote = (value: JsonValue | undefined): string => (typeof value === "string" ? value : "?");

type Saying = (value: JsonValue | undefined) => string;

function sayList(joiner: string): Saying {
    return value => {
        const list = fieldOf(value, "of");
        const parts = Array.isArray(list) ? (list as readonly JsonValue[]).map(sayCondition) : [];
        const joined = parts.join(joiner);
        return parts.length > 1 ? `(${joined})` : joined;
    };
}

const CONDITION_WORDS: Readonly<Record<string, Saying>> = {
    always: () => "always",
    from: v => `after ${quote(fieldOf(v, "participant"))}`,
    tool_called: v => `called ${quote(fieldOf(v, "tool"))}`,
    context_equals: v => `${quote(fieldOf(v, "key"))} = ${JSON.stringify(fieldOf(v, "value") ?? null)}`,
    text_contains: v => `says “${quote(fieldOf(v, "text"))}”`,
    text_equals: v => `says just “${quote(fieldOf(v, "text"))}”`,
    all: sayList(" and "),
    any: sayList(" or "),
    not: v => `not ${sayCondition(fieldOf(v, "condition"))}`,
};

/** A condition in a few words, read as the document has it (it may be mid-edit). */
export function sayCondition(value: JsonValue | undefined): string {
    const words = CONDITION_WORDS[kindOf(value) ?? ""];
    return words === undefined ? "?" : words(value);
}

const TARGET_WORDS: Readonly<Record<string, Saying>> = {
    participant: v => `${quote(fieldOf(v, "participant"))} speaks`,
    round_robin: () => "next in turn",
    stay: () => "same speaker",
    initiator: () => "first speaker",
    choose: () => "a choice of speaker",
    terminate: v => {
        const reason = fieldOf(v, "reason");
        const how = fieldOf(v, "outcome") === "failure" ? "fails" : "ends";
        return typeof reason === "string" && reason !== "" ? `${how}: ${reason}` : how;
    },
    conversation: v => `runs ${quote(fieldOf(v, "conversation"))}`,
};

/** A target in a few words, read as the document has it. */
export function sayTarget(value: JsonValue | undefined): string {
    const words = TARGET_WORDS[kindOf(value) ?? ""];
    return words === undefined ? "?" : words(value);
}

/** The places of ``transitions`` in the order they are tried: highest priority first, else as listed. */
export function triedOrder(transitions: readonly JsonValue[]): number[] {
    const priority = (t: JsonValue): number => {
        const p = fieldOf(t, "priority");
        return typeof p === "number" ? p : 0;
    };
    return transitions
        .map((t, i) => [i, priority(t)] as const)
        .sort((x, y) => y[1] - x[1])
        .map(([i]) => i);
}
