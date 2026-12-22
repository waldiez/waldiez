/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Where a flow names a participant or a conversation by its id: every
 * reference the checks follow (`checks.ts`), by JSON pointer, and for a
 * conversation the templates that read its result (`{results.<id>}`). What
 * renames one moves each of these with it.
 */
import { leaves, placeholders } from "./templates";
import type { Condition, Conversation, Flow, Id, JsonValue, Target } from "./types";
import { targetsOf, templatesOf, transitionsOf } from "./walk";

/** Where the flow names participant ``pid``: handoffs, members, speakers, routing and results. */
export function participantReferences(flow: Flow, pid: Id): string[] {
    const found: string[] = [];
    for (const [id, part] of Object.entries(flow.participants)) {
        if (part.kind === "llm" || part.kind === "human") {
            found.push(...indexesOf(part.handoffs?.to ?? [], pid, `/participants/${id}/handoffs/to`));
        }
    }
    for (const [cid, conv] of Object.entries(flow.conversations)) {
        found.push(...participantIn(conv, `/conversations/${cid}`, pid));
    }
    return found;
}

/** Where conversation ``conv`` (at ``at``) names participant ``pid``. */
function participantIn(conv: Conversation, at: string, pid: Id): string[] {
    const found = indexesOf(conv.participants, pid, `${at}/participants`);
    if (conv.start.speaker === pid) {
        found.push(`${at}/start/speaker`);
    }
    transitionsOf(conv).forEach((tr, i) => {
        found.push(...speakerIn(tr.when, `${at}/routing/transitions/${String(i)}/when`, pid));
    });
    for (const [where, tgt] of targetsOf(conv)) {
        found.push(...targetNames(tgt, `${at}/${where}`, pid));
    }
    if (conv.result?.participant === pid) {
        found.push(`${at}/result/participant`);
    }
    return found;
}

/** Where the flow names conversation ``cid``: the agent's entry and sequence, and calls to it. */
export function conversationReferences(flow: Flow, cid: Id): string[] {
    const found = flow.agent.entry === cid ? ["/agent/entry"] : [];
    found.push(...indexesOf(flow.agent.then ?? [], cid, "/agent/then"));
    for (const [id, conv] of Object.entries(flow.conversations)) {
        for (const [where, tgt] of targetsOf(conv)) {
            if (tgt.kind === "conversation" && tgt.conversation === cid) {
                found.push(`/conversations/${id}/${where}/conversation`);
            }
        }
    }
    return found;
}

/** The templates that read conversation ``cid``'s result, by pointer, with their text. */
export function resultReaders(flow: Flow, cid: Id): [string, string][] {
    return templatesOf(flow).filter(([, text]) => readsResultsOf(text, cid));
}

/** Whether any text in ``value``, a document that may not be a flow yet, reads ``cid``'s result. */
export function namesResultsOf(value: JsonValue, cid: Id): boolean {
    return leaves(value).some(([, text]) => readsResultsOf(text, cid));
}

function readsResultsOf(text: string, cid: Id): boolean {
    return placeholders(text).some(([root, id]) => root === "results" && id === cid);
}

/** ``text`` with each `{results.<cid>…}` reading ``next`` instead. */
export function readingResultsOf(text: string, cid: Id, next: Id): string {
    // An id holds only letters, digits, `-` and `_`, none special in a pattern.
    return text.replace(new RegExp(`\\{results\\.${cid}(?=[.}])`, "gu"), `{results.${next}`);
}

function indexesOf(ids: readonly Id[], id: Id, at: string): string[] {
    return ids.flatMap((each, i) => (each === id ? [`${at}/${String(i)}`] : []));
}

/** Where a condition asks who spoke (`from`), inside `all`, `any` and `not`. */
function speakerIn(cond: Condition, at: string, pid: Id): string[] {
    if ("of" in cond) {
        return cond.of.flatMap((sub, i) => speakerIn(sub, `${at}/of/${String(i)}`, pid));
    }
    if (cond.kind === "not") {
        return speakerIn(cond.condition, `${at}/condition`, pid);
    }
    return cond.kind === "from" && cond.participant === pid ? [`${at}/participant`] : [];
}

/** Where one target names ``pid`` (its `return_to` is a target of its own, in `targetsOf`). */
function targetNames(tgt: Target, at: string, pid: Id): string[] {
    if (tgt.kind === "participant") {
        return tgt.participant === pid ? [`${at}/participant`] : [];
    }
    if (tgt.kind !== "choose") {
        return [];
    }
    const by = "participant" in tgt.by && tgt.by.participant === pid ? [`${at}/by/participant`] : [];
    return [...indexesOf(tgt.among, pid, `${at}/among`), ...by];
}
