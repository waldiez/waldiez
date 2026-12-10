/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { example, put, type Json } from "../../../testing/flows";
import { expressionsFor, expressionsIn, inputTemplates } from "./expressions";
import { parseFlow } from "./parse";
import type { Flow } from "./types";

function flow(name: string, ...edits: [string, Json][]): Flow {
    const doc = example(name);
    for (const [path, value] of edits) {
        put(doc, path, value);
    }
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

const texts = (f: Flow, pid: string): string[] => expressionsFor(f, pid).map(e => e.text);

test("a later speaker can use the last turn, the context its conversation writes, and the input", () => {
    expect(texts(flow("support.waldiez"), "supervisor")).toEqual([
        "{last.text}",
        "{last.speaker}",
        "{context.outage}",
        "{context.approval}",
        "{context.status}",
        "{input}",
    ]);
    expect(expressionsFor(flow("support.waldiez"), "supervisor")[0]).toEqual({
        text: "{last.text}",
        says: "what the last turn said",
    });
});

test("the one who opens a conversation is warned that the last turn is empty at first", () => {
    const [last] = expressionsFor(flow("review.waldiez"), "writer");
    expect(last?.warning).toBe(
        "{last.text}: empty on writer's first turn, which opens conversation 'review'",
    );
});

test("the input's properties, when its schema names them", () => {
    expect(texts(flow("review.waldiez"), "critic")).toEqual([
        "{last.text}",
        "{last.speaker}",
        "{input}",
        "{input.id}",
        "{input.text}",
    ]);
});

test("later in the sequence, the results before, and their fields", () => {
    const schema = { type: "object", properties: { cause: { type: "string" } } };
    const f = flow(
        "incident.waldiez",
        ["participants.analyst.response_schema", schema],
        ["conversations.rootcause.result", { from: "participant", participant: "analyst" }],
    );
    const offered = texts(f, "writer");
    expect(offered).toContain("{previous.result}");
    expect(offered).toContain("{results.investigate}");
    expect(offered).toContain("{results.rootcause}");
    expect(offered).not.toContain("{results.postmortem}");
    expect(offered).toEqual(expect.arrayContaining(["{previous.result.cause}", "{results.rootcause.cause}"]));
});

test("a context key written with known fields offers each field", () => {
    const schema = { type: "object", properties: { verdict: { type: "string" } } };
    const f = flow(
        "review.waldiez",
        ["participants.critic.response_schema", schema],
        ["participants.critic.writes", "review"],
    );
    expect(texts(f, "writer")).toEqual(
        expect.arrayContaining(["{context.review}", "{context.review.verdict}"]),
    );
});

test("a participant in no conversation, or not in the flow, is offered nothing: its prompt is never read", () => {
    const f = flow("review.waldiez", ["participants.idle", { kind: "human", name: "idle" }]);
    expect(texts(f, "idle")).toEqual([]);
    expect(texts(f, "nobody")).toEqual([]);
});

describe("a conversation's own texts", () => {
    test("its start message has no last turn to name; a target's text after one does", () => {
        const review = flow("review.waldiez");
        const before = expressionsIn(review, "review", false).map(e => e.text);
        const after = expressionsIn(review, "review", true).map(e => e.text);
        expect(before).not.toContain("{last.text}");
        expect(before).toContain("{input.text}");
        expect(after).toContain("{last.text}");
    });

    test("a conversation that is not there is offered nothing", () => {
        expect(expressionsIn(flow("review.waldiez"), "nowhere", true)).toEqual([]);
    });
});

test("the input's templates are the input schema's fields, in its order; none without one, or of no flow", () => {
    expect(inputTemplates(flow("review.waldiez"))).toEqual(["{input.id}", "{input.text}"]);
    expect(inputTemplates(flow("support.waldiez"))).toEqual([]);
    expect(inputTemplates(flow("review.waldiez", ["agent.input_schema", { type: "object" }]))).toEqual([]);
    expect(inputTemplates(undefined)).toEqual([]);
});
