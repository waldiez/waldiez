/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a card and a frame header say beyond their name (editor.md, coverage
 * list; the preview's canvas): a participant's tools ("2 module tools",
 * "kb · mcp url"), a human's options and how long it is waited for
 * ("approve / reject · 1 h"), what a function participant calls, the actor an
 * agent participant asks; and of a conversation, whether a run starts with it
 * or it is only called, its time limit, and what it gives back.
 */
import type { Conversation, Flow, Id, Participant, Tool } from "../flow";
import { own } from "../flow";

/** ``seconds`` as a person says it: "45 s", "5 min", "1 h", "1 h 30 min". */
export function duration(seconds: number): string {
    if (seconds < 60) {
        return `${String(seconds)} s`;
    }
    const minutes = Math.round(seconds / 60);
    if (minutes < 60) {
        return `${String(minutes)} min`;
    }
    const hours = Math.floor(minutes / 60);
    const rest = minutes % 60;
    return rest === 0 ? `${String(hours)} h` : `${String(hours)} h ${String(rest)} min`;
}

/** How an MCP server is reached, in a word. */
function reached(tool: Tool & { kind: "mcp" }): string {
    if (tool.url !== undefined) {
        return "url";
    }
    return tool.server === undefined ? "command" : "server";
}

/** A participant's tools: each registered or MCP one by its id, module ones counted. */
function toolWords(flow: Flow, ids: readonly Id[]): string[] {
    const words: string[] = [];
    let modules = 0;
    for (const id of ids) {
        const tool = own(flow.tools, id);
        if (tool?.kind === "module") {
            modules += 1;
        } else if (tool?.kind === "mcp") {
            words.push(`${id} · mcp ${reached(tool)}`);
        } else {
            words.push(id); // registered, or not (yet) in the flow: the problems panel says which
        }
    }
    return modules === 0 ? words : [`${String(modules)} module tool${modules === 1 ? "" : "s"}`, ...words];
}

/** What a participant's card says of it beyond its name, kind and model; nothing for none. */
export function participantFacts(flow: Flow, data: Participant): string[] {
    switch (data.kind) {
        case "llm":
            return toolWords(flow, data.tools ?? []);
        case "human": {
            const options =
                data.options === undefined || data.options.length === 0 ? [] : [data.options.join(" / ")];
            return data.timeout_s === undefined ? options : [...options, duration(data.timeout_s)];
        }
        case "function":
            return [`calls ${data.tool}`];
        case "agent":
            return data.timeout_s === undefined
                ? [`asks ${data.actor}`]
                : [`asks ${data.actor}`, duration(data.timeout_s)];
    }
}

/** What a conversation gives back, in words. */
function resultWords(flow: Flow, conversation: Conversation): string {
    const result = conversation.result;
    switch (result?.from) {
        case undefined:
        case "last":
            return "gives its last turn";
        case "participant": {
            const pid = result.participant;
            const who = pid === undefined ? "a participant" : (own(flow.participants, pid)?.name ?? pid);
            return `gives ${who}'s last turn`;
        }
        case "summary":
            return "gives a summary";
    }
}

/**
 * What a frame's header says of its conversation: "entry" for the one a run
 * starts with, "called only" for one no run goes through but a transition
 * calls; its time limit; what it gives back.
 */
export function frameFacts(flow: Flow, cid: Id, conversation: Conversation, inSequence: boolean): string[] {
    const facts: string[] = [];
    if (flow.agent.entry === cid) {
        facts.push("entry");
    } else if (!inSequence) {
        facts.push("called only");
    }
    if (conversation.timeout_s !== undefined) {
        facts.push(`within ${duration(conversation.timeout_s)}`);
    }
    facts.push(resultWords(flow, conversation));
    return facts;
}
