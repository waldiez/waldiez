/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The template expressions a participant's prompt can use, for an editor to
 * offer: each one the loader's checks let through there, with what it stands
 * for, and the warning they would give, if any (a `{last.*}` in the prompt of
 * the participant who opens a conversation is empty on its first turn). One in
 * no conversation is offered none: its prompt is never read.
 */
import { resultFields, type Fields } from "./fields";
import { Reach } from "./names";
import { sequence } from "./rules";
import type { Flow, Id } from "./types";

export interface Expression {
    /** As it is written in the prompt, braces and all. */
    readonly text: string;
    /** What it stands for, in words. */
    readonly says: string;
    /** What the checks would warn of, when they would. */
    readonly warning?: string;
}

/** The expressions participant ``pid``'s prompt can use, in the order an editor lists them. */
export function expressionsFor(flow: Flow, pid: Id): Expression[] {
    const reach = new Reach(flow);
    if (reach.conversationsOf(pid).length === 0) {
        // Its prompt is read in none, so nothing is in reach of it.
        return [];
    }
    const offered: Expression[] = [];
    const seen = new Set<string>();
    for (const [text, says] of candidates(flow, reach, pid)) {
        if (seen.has(text)) {
            continue;
        }
        seen.add(text);
        const problems = reach.promptProblems(pid, text);
        const warning = problems.find(p => p.severity === "warning");
        if (!problems.some(p => p.severity === "error")) {
            offered.push({ text, says, ...(warning === undefined ? {} : { warning: warning.message }) });
        }
    }
    return offered;
}

type Candidate = readonly [string, string];

function* candidates(flow: Flow, reach: Reach, pid: Id): Generator<Candidate> {
    yield ["{last.text}", "what the last turn said"];
    yield ["{last.speaker}", "who took the last turn"];
    yield* contextCandidates(flow, reach, pid);
    yield* inputCandidates(flow);
    const order = sequence(flow.agent);
    for (const cid of order) {
        yield ["{previous.result}", "the result of the conversation before this one"];
        yield* fieldCandidates("{previous.result", resultFields(flow, cid), "of the previous result");
    }
    for (const cid of order) {
        yield [`{results.${cid}}`, `the result of conversation ${cid}`];
        yield* fieldCandidates(`{results.${cid}`, resultFields(flow, cid), `of the result of ${cid}`);
    }
}

function* contextCandidates(flow: Flow, reach: Reach, pid: Id): Generator<Candidate> {
    const speaksIn = new Set(reach.conversationsOf(pid));
    for (const [cid, conv] of Object.entries(flow.conversations)) {
        for (const [key, fields] of speaksIn.has(cid) ? reach.contextKeys(conv) : []) {
            yield [`{context.${key}}`, `the context's ${key}`];
            yield* fieldCandidates(`{context.${key}`, fields, `of the context's ${key}`);
        }
    }
}

function* inputCandidates(flow: Flow): Generator<Candidate> {
    yield ["{input}", "the run's input"];
    const props = flow.agent.input_schema?.["properties"];
    if (typeof props === "object" && props !== null && !Array.isArray(props)) {
        for (const prop of Object.keys(props)) {
            yield [`{input.${prop}}`, `the run input's ${prop}`];
        }
    }
}

/** ``{<head>.<field>}`` for each field known, when the fields are known. */
function* fieldCandidates(head: string, fields: Fields, of: string): Generator<Candidate> {
    for (const field of fields ?? []) {
        yield [`${head}.${field}}`, `the field ${field} ${of}`];
    }
}
