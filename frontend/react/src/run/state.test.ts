/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { conformance, node, type Json } from "../../../testing/flows";
import { parseFlow, sequence, type Flow } from "../flow";
import { readEvent, type EndEvent, type RunEvent, type TurnEvent } from "./events";
import { follow, lastTurn, MAX_RUNS, NO_RUNS, type Runs } from "./state";

function turn(run: string, conversation: string, n: number, speaker: string, cost = 0): TurnEvent {
    return {
        event: "turn",
        run,
        conversation,
        depth: 0,
        turn: n,
        speaker,
        text: `${speaker} ${n}`,
        cost_usd: cost,
    };
}

function end(run: string, conversation: string, outcome: "success" | "failure", depth = 0): EndEvent {
    return {
        event: "end",
        run,
        conversation,
        depth,
        reason: outcome === "success" ? "done" : "no route",
        outcome,
        result: null,
        context: {},
    };
}

function play(events: readonly RunEvent[], order: readonly string[] = ["review"]): Runs {
    return events.reduce((runs, event) => follow(runs, event, order), NO_RUNS);
}

test("a run's turns, cost and last speaker", () => {
    const runs = play([turn("r1", "review", 1, "writer", 0.25), turn("r1", "review", 2, "critic", 0.5)]);
    const run = runs.byId.get("r1");
    expect(runs.order).toEqual(["r1"]);
    expect(run?.turns.map(t => t.speaker)).toEqual(["writer", "critic"]);
    expect(run?.cost).toBe(0.75);
    expect(run?.conversations).toEqual(new Map([["review", { turns: 2 }]]));
    expect(run === undefined ? null : lastTurn(run)).toEqual({
        seq: 2,
        conversation: "review",
        depth: 0,
        turn: 2,
        speaker: "critic",
        text: "critic 2",
        cost_usd: 0.5,
    });
    expect(run?.ended).toBeUndefined();
});

test("a run with no turn has no last speaker", () => {
    const run = play([end("r1", "review", "success")]).byId.get("r1");
    expect(run === undefined ? null : lastTurn(run)).toBeUndefined();
    const ended = { conversation: "review", reason: "done", outcome: "success" };
    expect(run?.conversations).toEqual(new Map([["review", { turns: 0, ended }]]));
});

test("an id every object has is just an id", () => {
    const runs = play([turn("constructor", "toString", 1, "writer")]);
    expect(runs.byId.get("constructor")?.conversations.get("toString")).toEqual({ turns: 1 });
});

test("runs are kept apart, newest last", () => {
    const runs = play([
        turn("r1", "review", 1, "writer"),
        turn("r2", "review", 1, "writer"),
        turn("r1", "review", 2, "critic"),
    ]);
    expect(runs.order).toEqual(["r1", "r2"]);
    expect(runs.byId.get("r1")?.turns).toHaveLength(2);
    expect(runs.byId.get("r2")?.turns).toHaveLength(1);
});

test(`only the latest ${String(MAX_RUNS)} runs are kept`, () => {
    const ids = Array.from({ length: MAX_RUNS + 2 }, (_, i) => `r${String(i)}`);
    const runs = play(ids.map(id => turn(id, "review", 1, "writer")));
    expect(runs.order).toEqual(ids.slice(2));
    expect([...runs.byId.keys()]).toEqual(ids.slice(2));
});

test("a sub-conversation run again starts its count again", () => {
    const run = play([
        turn("r1", "inner", 1, "a"),
        turn("r1", "inner", 2, "b"),
        end("r1", "inner", "success", 1),
        turn("r1", "inner", 1, "a"),
    ]).byId.get("r1");
    expect(run?.conversations.get("inner")).toEqual({ turns: 1 });
});

test("a run ends with its last conversation, or the first that fails", () => {
    const order = ["first", "second"];
    const middle = play([end("r1", "first", "success")], order).byId.get("r1");
    expect(middle?.ended).toBeUndefined();
    const done = play([end("r1", "first", "success"), end("r1", "second", "success")], order).byId.get("r1");
    expect(done?.ended).toEqual({ conversation: "second", reason: "done", outcome: "success" });
    const failed = play([end("r1", "first", "failure")], order).byId.get("r1");
    expect(failed?.ended?.outcome).toBe("failure");
    const nested = play([end("r1", "second", "failure", 1)], order).byId.get("r1");
    expect(nested?.ended).toBeUndefined();
});

/** Each conformance fixture's expected events, as the flow agent would publish them. */
const fixtures = conformance().map(([name, fixture]): [string, Flow, RunEvent[]] => {
    const parsed = parseFlow(node(fixture, "flow"));
    if (!parsed.ok) {
        throw new Error(`${name}: ${JSON.stringify(parsed.problems)}`);
    }
    const expected = node(fixture, "expect.events") as Json[];
    const events = expected.map(e => readEvent({ cost_usd: 0, ...(e as object), run: "r1" }));
    return [name, parsed.flow, events.filter((e): e is RunEvent => e !== undefined)];
});

test.each(fixtures)("the events of %s are read and followed", (_name, flow, events) => {
    const expected = conformanceCounts(events);
    const run = play(events, sequence(flow.agent)).byId.get("r1");
    expect(run?.turns).toHaveLength(events.filter(e => e.event === "turn").length);
    expect(run?.ended).toBeDefined();
    for (const [conversation, turns] of expected) {
        expect(run?.conversations.get(conversation)?.turns, conversation).toBe(turns);
    }
});

/** The turns each conversation's latest run took, counted from the events directly. */
function conformanceCounts(events: readonly RunEvent[]): Map<string, number> {
    const counts = new Map<string, number>();
    for (const e of events) {
        if (e.event === "turn") {
            counts.set(e.conversation, e.turn);
        }
    }
    return counts;
}
