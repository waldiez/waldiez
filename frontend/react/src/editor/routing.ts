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
import type { Id, JsonObject, JsonValue } from "../flow";
import { isObject } from "./doc";

/** What a conversation's routing can name: its participants, and the flow's tools, models and other conversations. */
export interface Scope {
    readonly members: readonly Id[];
    readonly tools: readonly Id[];
    readonly models: readonly Id[];
    /** The other conversations, which a `conversation` target can run. */
    readonly conversations: readonly Id[];
}

export const CONDITION_KINDS: readonly (readonly [string, string])[] = [
    ["text_contains", "the turn says"],
    ["text_equals", "the turn says only"],
    ["from", "the turn was by"],
    ["tool_called", "the turn called the tool"],
    ["context_equals", "a context value is"],
    ["always", "always"],
    ["all", "all of"],
    ["any", "any of"],
    ["not", "not"],
];

export const TARGET_KINDS: readonly (readonly [string, string])[] = [
    ["participant", "this participant speaks"],
    ["round_robin", "the next in turn speaks"],
    ["stay", "the same speaker again"],
    ["initiator", "the first speaker again"],
    ["choose", "someone chooses who speaks"],
    ["terminate", "the conversation ends"],
    ["conversation", "another conversation runs"],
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
            return { kind, conversation: scope.conversations[0] ?? "" };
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

/** A context value as it is typed: JSON when it reads as JSON, else the text itself. */
export function valueOfText(text: string): JsonValue {
    try {
        return JSON.parse(text) as JsonValue;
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
