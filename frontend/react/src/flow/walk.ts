/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** Walks of a flow's parts that the checks share (as `Conversation.targets` in Python). */
import type { Conversation, Flow, Id, JsonObject, Target, ToConversation, Transition } from "./types";

/** A conversation's transitions, none when it names none. */
export function transitionsOf(conv: Conversation): readonly Transition[] {
    return conv.routing?.transitions ?? [];
}

/**
 * Every target in a conversation's routing, nested ``return_to`` ones included,
 * by pointer relative to the conversation: transitions in order, the default,
 * then each one's ``return_to``, breadth first.
 */
export function targetsOf(conv: Conversation): [string, Target][] {
    const pending: [string, Target][] = transitionsOf(conv).map((tr, i) => [
        `routing/transitions/${String(i)}/then`,
        tr.then,
    ]);
    if (conv.routing?.default !== undefined) {
        pending.push(["routing/default", conv.routing.default]);
    }
    const found: [string, Target][] = [];
    for (let next = pending.shift(); next !== undefined; next = pending.shift()) {
        found.push(next);
        const [at, tgt] = next;
        if (tgt.kind === "conversation" && tgt.return_to !== undefined) {
            pending.push([`${at}/return_to`, tgt.return_to]);
        }
    }
    return found;
}

/** The conversation targets in a conversation's routing. */
export function callsOf(conv: Conversation): ToConversation[] {
    return targetsOf(conv)
        .map(([, tgt]) => tgt)
        .filter((tgt): tgt is ToConversation => tgt.kind === "conversation");
}

/** The participants who pick the speaker in a conversation (``choose`` by a participant). */
export function coordinatorsOf(conv: Conversation): Set<Id> {
    const found = new Set<Id>();
    for (const [, tgt] of targetsOf(conv)) {
        if (tgt.kind === "choose" && "participant" in tgt.by) {
            found.add(tgt.by.participant);
        }
    }
    return found;
}

/** Every JSON Schema the flow carries, by pointer (`Flow.schemas` in Python). */
export function schemasOf(flow: Flow): [string, JsonObject][] {
    const found: [string, JsonObject | undefined][] = [
        ["/agent/input_schema", flow.agent.input_schema],
        ["/agent/output_schema", flow.agent.output_schema],
    ];
    for (const [pid, part] of Object.entries(flow.participants)) {
        if (part.kind === "llm") {
            found.push([`/participants/${pid}/response_schema`, part.response_schema]);
        }
    }
    return found.filter((entry): entry is [string, JsonObject] => entry[1] !== undefined);
}
