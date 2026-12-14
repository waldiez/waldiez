/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { eventsTopic, readEvent } from "./events";

const TURN = {
    run: "r1",
    event: "turn",
    conversation: "review",
    depth: 0,
    turn: 1,
    speaker: "writer",
    text: "v1",
    cost_usd: 0.25,
};
const END = {
    run: "r1",
    event: "end",
    conversation: "review",
    depth: 0,
    reason: "approved",
    outcome: "success",
    result: "v1",
    context: { approval: "yes" },
    cost_usd: 0.5,
};

const SPEAKING = {
    run: "r1",
    event: "speaking",
    conversation: "review",
    depth: 0,
    turn: 1,
    speaker: "writer",
    cost_usd: 0.125,
};
const DONE = {
    run: "r1",
    event: "done",
    outcome: "success",
    conversation: "review",
    reason: "approved",
    output: { text: "v1" },
    total_cost_usd: 0.875,
};
const STANDING = { conversation: "review", depth: 0, turn: 2, speaker: "critic" };
const STOP = { kind: "turn", ...STANDING, why: "default", transition: null };
const PAUSED = {
    run: "r1",
    event: "paused",
    stop: STOP,
    open: [{ ...STANDING, context: { approval: "yes" } }],
    spent_usd: 0.25,
};

test("the topic is the flow agent's own", () => {
    expect(eventsTopic("draft-review")).toBe("extensions/waldiez/draft-review/turns");
});

test("a turn and an end read as published", () => {
    expect(readEvent(TURN)).toEqual(TURN);
    expect(readEvent(END)).toEqual(END);
});

test("a turn starting and a run done read as published", () => {
    expect(readEvent(SPEAKING)).toEqual(SPEAKING);
    expect(readEvent(DONE)).toEqual(DONE);
    const broke = { ...DONE, outcome: "error", conversation: null, output: null, total_cost_usd: null };
    expect(readEvent(broke)).toEqual(broke);
    const stopped = { ...broke, outcome: "stopped", reason: "stopped" };
    expect(readEvent(stopped)).toEqual(stopped);
    expect(readEvent({ ...broke, outcome: "paused" })).toBeUndefined();
    const { output: _output, total_cost_usd: _total, ...bare } = DONE;
    expect(readEvent(bare)).toEqual({ ...bare, output: null, total_cost_usd: null });
});

test("an end without a result or context has none", () => {
    const { result: _result, context: _context, ...bare } = END;
    expect(readEvent(bare)).toEqual({ ...bare, result: null, context: {} });
});

test("an event's place in its run is read when it has one", () => {
    expect(readEvent({ ...TURN, seq: 3 })).toEqual({ ...TURN, seq: 3 });
});

test("a turn starting or an end that says no cost cost nothing", () => {
    const { cost_usd: _speaking, ...starting } = SPEAKING;
    expect(readEvent(starting)).toEqual({ ...starting, cost_usd: 0 });
    const { cost_usd: _end, ...ended } = END;
    expect(readEvent(ended)).toEqual({ ...ended, cost_usd: 0 });
});

test("a pause reads as published, at each kind of stop", () => {
    expect(readEvent({ ...PAUSED, seq: 4 })).toEqual({ ...PAUSED, seq: 4 });
    for (const stop of [
        { ...STOP, kind: "start" },
        { ...STOP, kind: "end", why: "approved" },
        { ...STOP, kind: "transition", transition: "approved" },
    ]) {
        expect(readEvent({ ...PAUSED, stop })).toEqual({ ...PAUSED, stop });
    }
    // Only a transition's stop names one.
    const { transition: _transition, ...bare } = STOP;
    expect(readEvent({ ...PAUSED, stop: bare })).toEqual(PAUSED);
    expect(readEvent({ ...PAUSED, stop: { ...STOP, transition: "approved" } })).toEqual(PAUSED);
});

test.each([
    ["not an object", "turn"],
    ["a list", [TURN]],
    ["null", null],
    ["no run", { ...TURN, run: "" }],
    ["no conversation", { ...TURN, conversation: 3 }],
    ["a negative depth", { ...TURN, depth: -1 }],
    ["a fractional depth", { ...TURN, depth: 0.5 }],
    ["another event", { ...TURN, event: "start" }],
    ["an event named after an inherited property", { ...TURN, event: "toString" }],
    ["an event that is not a name", { ...TURN, event: 1 }],
    ["a turn without a speaker", { ...TURN, speaker: "" }],
    ["a turn without text", { ...TURN, text: null }],
    ["a turn number that is not one", { ...TURN, turn: "1" }],
    ["an infinite cost", { ...TURN, cost_usd: Number.POSITIVE_INFINITY }],
    ["a negative cost", { ...TURN, cost_usd: -1 }],
    ["an end without a reason", { ...END, reason: 1 }],
    ["an end with another outcome", { ...END, outcome: "maybe" }],
    ["an end whose context is a list", { ...END, context: [] }],
    ["a turn starting without a speaker", { ...SPEAKING, speaker: "" }],
    ["a turn starting with no number", { ...SPEAKING, turn: -1 }],
    ["a turn starting with no depth", { ...SPEAKING, depth: undefined }],
    ["a turn starting at a negative cost", { ...SPEAKING, cost_usd: -1 }],
    ["an end with a cost that is not a number", { ...END, cost_usd: "0.5" }],
    ["a done with an infinite total", { ...DONE, total_cost_usd: Number.POSITIVE_INFINITY }],
    ["a done with another outcome", { ...DONE, outcome: "maybe" }],
    ["a done with no reason", { ...DONE, reason: undefined }],
    ["a done in no known conversation", { ...DONE, conversation: 7 }],
    ["a done with no run", { ...DONE, run: undefined }],
    ["a pause nowhere", { ...PAUSED, stop: null }],
    ["a pause in no conversation", { ...PAUSED, stop: { ...STOP, conversation: "" } }],
    ["a pause at another kind of stop", { ...PAUSED, stop: { ...STOP, kind: "handoff" } }],
    ["a pause that does not say why", { ...PAUSED, stop: { ...STOP, why: null } }],
    ["a pause at no one's turn", { ...PAUSED, stop: { ...STOP, speaker: "" } }],
    ["a pause at a turn with no number", { ...PAUSED, stop: { ...STOP, turn: "2" } }],
    ["a pause at a transition it does not name", { ...PAUSED, stop: { ...STOP, kind: "transition" } }],
    ["a pause with nothing open", { ...PAUSED, open: undefined }],
    ["a pause with something else open", { ...PAUSED, open: ["review"] }],
    ["a pause with a conversation open nowhere", { ...PAUSED, open: [{ context: {} }] }],
    ["a pause with a context that is a list", { ...PAUSED, open: [{ ...STANDING, context: [] }] }],
    ["a pause with an endless cost", { ...PAUSED, spent_usd: Number.POSITIVE_INFINITY }],
    ["an event numbered from 0", { ...TURN, seq: 0 }],
    ["an event numbered in words", { ...TURN, seq: "3" }],
    ["a numbered event that is no event", { ...TURN, seq: 3, text: null }],
])("%s is not an event", (_what, payload) => {
    expect(readEvent(payload)).toBeUndefined();
});
