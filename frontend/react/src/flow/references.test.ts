/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put, type Json } from "../../../testing/flows";
import { parseFlow } from "./parse";
import { conversationReferences, participantReferences, readingResultsOf, resultReaders } from "./references";
import type { Flow } from "./types";

/** The support example with ``edits`` made: it must still be a flow. */
function support(...edits: [string, Json][]): Flow {
    const doc = example("support.waldiez");
    for (const [path, value] of edits) {
        put(doc, path, value);
    }
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

const DESK = "/conversations/desk";

test("a participant is found in handoffs, members, conditions, targets however deep, and results", () => {
    const flow = support(
        [
            "conversations.desk.routing.transitions.1.when",
            { kind: "not", condition: { kind: "from", participant: "billing" } },
        ],
        [
            "conversations.desk.routing.transitions.0.then.return_to",
            { kind: "choose", among: ["tech"], by: { participant: "billing" } },
        ],
        ["conversations.desk.result", { from: "participant", participant: "billing" }],
    );
    expect(participantReferences(flow, "billing")).toEqual([
        "/participants/triage/handoffs/to/0",
        `${DESK}/participants/1`,
        `${DESK}/routing/transitions/1/when/condition/participant`,
        `${DESK}/routing/transitions/1/then/participant`,
        `${DESK}/routing/default/among/0`,
        `${DESK}/routing/transitions/0/then/return_to/by/participant`,
        `${DESK}/result/participant`,
    ]);
});

test("a participant is found where it speaks first, and in an `all`", () => {
    const flow = support();
    expect(participantReferences(flow, "triage")).toEqual([
        `${DESK}/participants/0`,
        `${DESK}/start/speaker`,
    ]);
    expect(participantReferences(flow, "tech")).toEqual([
        "/participants/triage/handoffs/to/1",
        `${DESK}/participants/2`,
        `${DESK}/routing/transitions/0/when/of/0/participant`,
        `${DESK}/routing/default/among/1`,
    ]);
    expect(participantReferences(flow, "nobody")).toEqual([]);
});

test("a conversation is found as the entry, in the sequence, and where it is called", () => {
    const flow = support(["agent.then", ["status-check"]]);
    expect(conversationReferences(flow, "desk")).toEqual(["/agent/entry"]);
    expect(conversationReferences(flow, "status-check")).toEqual([
        "/agent/then/0",
        `${DESK}/routing/transitions/0/then/conversation`,
    ]);
});

test("the templates reading a conversation's result, and only its own", () => {
    const flow = support(
        ["agent.then", ["status-check"]],
        ["participants.checker.prompt", "Reply to {results.desk.text}, not {results.desks}."],
        ["agent.output", { reply: "{result}", desk: "{results.desk}" }],
    );
    expect(resultReaders(flow, "desk")).toEqual([
        ["/participants/checker/prompt", "Reply to {results.desk.text}, not {results.desks}."],
        ["/agent/output/desk", "{results.desk}"],
    ]);
    expect(resultReaders(flow, "status-check")).toEqual([]);
});

test("a template reads another conversation's result after a rename, and nothing else changes", () => {
    expect(
        readingResultsOf(
            "{results.desk.text} {results.desks} {results.desk} {context.desk}",
            "desk",
            "front",
        ),
    ).toBe("{results.front.text} {results.desks} {results.front} {context.desk}");
});
