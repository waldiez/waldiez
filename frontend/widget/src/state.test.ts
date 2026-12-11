/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { questionsOf, runsOf, timesOf } from "./state";

const SPEAKING = {
    event: "speaking",
    run: "r1",
    seq: 1,
    conversation: "review",
    depth: 0,
    turn: 1,
    speaker: "writer",
};

test("the events are followed into runs, and what is no event is left out", () => {
    const runs = runsOf([SPEAKING, { event: "nonsense" }, 3]);
    expect(runs.order).toEqual(["r1"]);
    expect(runsOf(undefined).order).toEqual([]);
});

test("times are read by run, an end only when it is a number", () => {
    const times = timesOf({ r1: { began: 1, ended: 5 }, r2: { began: 2 }, r3: { began: "x" }, r4: 7 });
    expect([...times]).toEqual([
        ["r1", { began: 1, ended: 5 }],
        ["r2", { began: 2 }],
    ]);
    expect(timesOf([]).size).toBe(0);
});

test("questions are read with what they need, and the rest left out", () => {
    expect(
        questionsOf([
            { id: "q1", run: "r1", text: "Approve?", options: ["yes", 2, "no"], context: "the draft" },
            { id: "q2", text: "Why?", options: [] },
            { id: "q3", text: "Bad", options: "yes" },
            { text: "No id", options: [] },
            "not one",
        ]),
    ).toEqual([
        { id: "q1", run: "r1", text: "Approve?", options: ["yes", "no"], context: "the draft" },
        { id: "q2", text: "Why?", options: [], context: "" },
    ]);
    expect(questionsOf(null)).toEqual([]);
});
