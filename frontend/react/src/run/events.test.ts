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
};

test("the topic is the flow agent's own", () => {
    expect(eventsTopic("draft-review")).toBe("waldiez/draft-review/turns");
});

test("a turn and an end read as published", () => {
    expect(readEvent(TURN)).toEqual(TURN);
    expect(readEvent(END)).toEqual(END);
});

test("an end without a result or context has none", () => {
    const { result: _result, context: _context, ...bare } = END;
    expect(readEvent(bare)).toEqual({ ...bare, result: null, context: {} });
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
    ["a turn without a speaker", { ...TURN, speaker: "" }],
    ["a turn without text", { ...TURN, text: null }],
    ["a turn number that is not one", { ...TURN, turn: "1" }],
    ["an infinite cost", { ...TURN, cost_usd: Number.POSITIVE_INFINITY }],
    ["a negative cost", { ...TURN, cost_usd: -1 }],
    ["an end without a reason", { ...END, reason: 1 }],
    ["an end with another outcome", { ...END, outcome: "maybe" }],
    ["an end whose context is a list", { ...END, context: [] }],
])("%s is not an event", (_what, payload) => {
    expect(readEvent(payload)).toBeUndefined();
});
