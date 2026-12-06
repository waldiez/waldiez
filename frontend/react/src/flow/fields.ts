/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The fields a value is known to have: a turn's, and a conversation's result
 * (`waldiez/flow/fields.py`). A set of field names, the empty set for text,
 * or undefined when the value may have any fields (a tool's return, an object
 * schema that lists no properties).
 */
import { quoted } from "./problems";
import { own } from "./rules";
import type { Flow, Id, Participant } from "./types";

/** The field names known for a value; undefined when it may have any. */
export type Fields = ReadonlySet<string> | undefined;

const TEXT: ReadonlySet<string> = new Set();

/** The fields of a turn ``part`` takes: its structured reply's, or none for text. */
export function turnFields(part: Participant): Fields {
    if (part.kind === "human") {
        return TEXT;
    }
    if (part.kind !== "llm") {
        return undefined; // a function's or an agent's: whatever it returns
    }
    if (part.response_schema === undefined) {
        return TEXT;
    }
    const props = part.response_schema["properties"];
    return typeof props === "object" && props !== null && !Array.isArray(props)
        ? new Set(Object.keys(props))
        : undefined;
}

/** The fields of conversation ``cid``'s result, in every way its run can end. */
export function resultFields(flow: Flow, cid: Id): Fields {
    const conv = own(flow.conversations, cid);
    if (conv === undefined) {
        return undefined; // said where it is named
    }
    const spec = conv.result ?? { from: "last" };
    if (spec.from === "summary") {
        return TEXT;
    }
    const speakers = spec.from === "last" ? conv.participants : [spec.participant ?? ""];
    let found: Set<string> | undefined;
    for (const pid of speakers) {
        const part = own(flow.participants, pid);
        if (part === undefined) {
            continue;
        }
        const fields = turnFields(part);
        if (fields === undefined) {
            return undefined;
        }
        found = new Set([...fields].filter(f => found === undefined || found.has(f)));
    }
    return found ?? TEXT;
}

/** What is wrong with reading ``rest`` inside ``what``, whose fields are ``known``. */
export function fieldProblem(what: string, rest: readonly string[], known: Fields): string | undefined {
    const [first] = rest;
    if (first === undefined || known === undefined || known.has(first)) {
        return undefined;
    }
    return `${what} has no field ${quoted(first)}`;
}
