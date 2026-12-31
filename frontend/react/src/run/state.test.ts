/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { conformance, defined, node, type Json } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import {
    readEvent,
    type DoneEvent,
    type EndEvent,
    type PausedEvent,
    type RunEvent,
    type SpeakingEvent,
    type TurnEvent,
} from "./events";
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
        cost_usd: 0,
    };
}

function speaking(run: string, conversation: string, n: number, speaker: string): SpeakingEvent {
    return { event: "speaking", run, conversation, depth: 0, turn: n, speaker, cost_usd: 0 };
}

function done(run: string, outcome: DoneEvent["outcome"], conversation: string | null = "review"): DoneEvent {
    return { event: "done", run, outcome, conversation, reason: outcome, output: null, total_cost_usd: null };
}

function paused(run: string, conversation: string, n: number, kind: "start" | "turn" | "end"): PausedEvent {
    const place = { conversation, depth: 0, turn: n, speaker: "writer" };
    const stop = { kind, ...place, why: "default", transition: null };
    return { event: "paused", run, stop, open: [{ ...place, context: { n } }], spent_usd: 9 };
}

function play(events: readonly RunEvent[]): Runs {
    return events.reduce(follow, NO_RUNS);
}

test("a run is held from a pause to its next event, at no cost", () => {
    const pause = paused("r1", "review", 1, "turn");
    const told = [turn("r1", "review", 1, "writer", 0.25), pause];
    const held = play(told).byId.get("r1");
    expect(held?.paused).toEqual({ stop: pause.stop, open: pause.open });
    expect(held?.pauses).toBe(1);
    expect(held?.cost).toBe(0.25);
    expect(held?.conversations.get("review")).toEqual({ turns: 1 });
    for (const next of [
        speaking("r1", "review", 2, "critic"),
        end("r1", "review", "success"),
        done("r1", "stopped"),
    ]) {
        const gone = play([...told, next]).byId.get("r1");
        expect(gone).not.toHaveProperty("paused");
        expect(gone?.pauses).toBe(1);
    }
    expect(play([...told, paused("r1", "review", 1, "end")]).byId.get("r1")?.pauses).toBe(2);
});

test("a run held before its end is making no turn: the one that failed is over", () => {
    const run = play([speaking("r1", "review", 1, "writer"), paused("r1", "review", 0, "end")]).byId.get(
        "r1",
    );
    expect(run).not.toHaveProperty("speaking");
});

test("a conversation held before it starts again has no turns yet, and has not ended", () => {
    const run = play([
        turn("r1", "review", 1, "writer"),
        end("r1", "review", "success"),
        paused("r1", "review", 0, "start"),
    ]).byId.get("r1");
    expect(run?.conversations.get("review")).toEqual({ turns: 0 });
});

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

test("a run costs what every event says, and its total once it is done", () => {
    const picked = { ...speaking("r1", "review", 2, "critic"), cost_usd: 0.125 };
    const summed = { ...end("r1", "review", "success"), cost_usd: 0.5 };
    const before = play([turn("r1", "review", 1, "writer", 0.25), picked, summed]);
    expect(before.byId.get("r1")?.cost).toBe(0.875);
    // A turn delivered twice is counted twice, until the run's total settles it.
    const twice = turn("r1", "review", 1, "writer", 0.25);
    const after = play([twice, twice, picked, summed, { ...done("r1", "success"), total_cost_usd: 0.875 }]);
    expect(after.byId.get("r1")?.cost).toBe(0.875);
    expect(play([twice, done("r1", "error", null)]).byId.get("r1")?.cost).toBe(0.25); // broke: no total
});

test("an event numbered no later than the last its run took was delivered twice", () => {
    const first = { ...turn("r1", "review", 1, "writer", 0.25), seq: 1 };
    const second = { ...turn("r1", "review", 2, "critic", 0.5), seq: 2 };
    const runs = play([first, second, first, second, turn("r1", "review", 3, "writer")]);
    const run = runs.byId.get("r1");
    expect(run?.turns.map(t => t.turn)).toEqual([1, 2, 3]); // the unnumbered one is taken as it comes
    expect(run?.cost).toBe(0.75);
    expect(run?.seq).toBe(2);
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

test("past the limit, runs that have ended go first, and each keeps its number", () => {
    const ids = Array.from({ length: MAX_RUNS }, (_, i) => `r${String(i)}`);
    const started = ids.map(id => turn(id, "review", 1, "writer"));
    // r5 ends while every other run goes on; two more runs start
    const runs = play([
        ...started,
        done("r5", "success"),
        turn("late1", "review", 1, "a"),
        turn("late2", "review", 1, "a"),
    ]);
    expect(runs.order).toEqual([...ids.slice(1).filter(id => id !== "r5"), "late1", "late2"]);
    expect(runs.byId.get("r6")?.number).toBe(7);
    expect(runs.byId.get("late2")?.number).toBe(MAX_RUNS + 2);
    expect(runs.started).toBe(MAX_RUNS + 2);
});

test("a run let go while going is not taken for a new one, until it ends", () => {
    const ids = Array.from({ length: MAX_RUNS + 1 }, (_, i) => `r${String(i)}`);
    const full = play(ids.map(id => turn(id, "review", 1, "writer")));
    expect([...full.unfollowed]).toEqual(["r0"]);
    expect(follow(full, turn("r0", "review", 2, "writer"))).toBe(full);
    const over = follow(full, done("r0", "success"));
    expect(over.unfollowed.size).toBe(0);
    expect(over.order).toEqual(full.order);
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

test("a run ends when it says it is done, not when a conversation ends", () => {
    const middle = play([end("r1", "first", "failure")]).byId.get("r1");
    expect(middle?.ended).toBeUndefined();
    const over = play([end("r1", "second", "success"), done("r1", "success", "second")]).byId.get("r1");
    expect(over?.ended).toEqual({
        conversation: "second",
        reason: "success",
        outcome: "success",
        output: null,
    });
    const broke = play([speaking("r1", "review", 1, "writer"), done("r1", "error", null)]).byId.get("r1");
    expect(broke?.ended).toEqual({ conversation: null, reason: "error", outcome: "error", output: null });
    expect(broke?.speaking).toBeUndefined();
});

test("a turn being made is known from its start until it is taken, or its conversation ends", () => {
    const started = play([turn("r1", "review", 1, "writer"), speaking("r1", "review", 2, "critic")]);
    expect(started.byId.get("r1")?.speaking).toEqual({
        conversation: "review",
        depth: 0,
        turn: 2,
        speaker: "critic",
    });
    const taken = play([speaking("r1", "review", 1, "writer"), turn("r1", "review", 1, "writer")]);
    expect(taken.byId.get("r1")?.speaking).toBeUndefined();
    const failed = play([speaking("r1", "review", 1, "writer"), end("r1", "review", "failure")]);
    expect(failed.byId.get("r1")?.speaking).toBeUndefined();
});

test("a first turn starting runs its conversation again, from no turns", () => {
    const run = play([
        turn("r1", "inner", 1, "a"),
        end("r1", "inner", "success", 1),
        speaking("r1", "inner", 1, "a"),
    ]).byId.get("r1");
    expect(run?.conversations.get("inner")).toEqual({ turns: 0 });
    const later = play([turn("r1", "inner", 1, "a"), speaking("r1", "inner", 2, "b")]).byId.get("r1");
    expect(later?.conversations.get("inner")).toEqual({ turns: 1 });
});

/** Each conformance fixture's expected events, as the flow agent would publish them. */
const fixtures = conformance().map(([name, fixture]): [string, Flow, RunEvent[]] => {
    const parsed = parseFlow(node(fixture, "flow"));
    if (!parsed.ok) {
        throw new Error(`${name}: ${JSON.stringify(parsed.problems)}`);
    }
    const expected = node(fixture, "expect.events") as Json[];
    const events = expected.map(e => readEvent({ cost_usd: 0, ...(e as object), run: "r1" }));
    return [name, parsed.flow, events.map(e => defined(e))];
});

test.each(fixtures)("the events of %s are read and followed", (_name, _flow, events) => {
    const expected = conformanceCounts(events);
    const run = play(events).byId.get("r1");
    expect(run?.turns).toHaveLength(events.filter(e => e.event === "turn").length);
    expect(run?.ended).toBeDefined();
    expect(run?.speaking).toBeUndefined();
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
