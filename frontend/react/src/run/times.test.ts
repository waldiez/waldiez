/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { readEvent, type RunEvent } from "./events";
import { follow, MAX_RUNS, NO_RUNS, type Runs } from "./state";
import { allEnded, clocked, type RunTimes } from "./times";

function event(run: string, payload: Record<string, unknown>): RunEvent {
    const read = readEvent({ run, conversation: "review", depth: 0, ...payload });
    if (read === undefined) {
        throw new Error("not an event");
    }
    return read;
}

const speaking = (run: string, seq?: number): RunEvent =>
    event(run, { event: "speaking", turn: 1, speaker: "writer", ...(seq === undefined ? {} : { seq }) });
const done = (run: string, seq?: number): RunEvent =>
    event(run, {
        event: "done",
        outcome: "success",
        reason: "approved",
        output: null,
        ...(seq === undefined ? {} : { seq }),
    });

/** The runs and times after each event, heard at its index's second. */
function heard(...events: RunEvent[]): { runs: Runs; times: ReadonlyMap<string, RunTimes> } {
    return events.reduce<{ runs: Runs; times: ReadonlyMap<string, RunTimes> }>(
        (before, told, at) => {
            const runs = follow(before.runs, told);
            return { runs, times: clocked(before.times, runs, told, at * 1000) };
        },
        { runs: NO_RUNS, times: new Map() },
    );
}

test("a run is timed from its first event to its done, the first done only", () => {
    const { times } = heard(speaking("a", 1), speaking("a", 2), done("a", 3), done("a", 4));
    expect(times.get("a")).toEqual({ began: 0, ended: 2000 });
});

test("runs whose events are not numbered are timed from the first heard", () => {
    expect(heard(speaking("a"), done("a")).times.get("a")).toEqual({ began: 0, ended: 1000 });
});

test("a run joined part way through is not timed at all", () => {
    const { times } = heard(speaking("a", 4), done("a", 5));
    expect(times.has("a")).toBe(false);
});

test("a run no longer kept drops its times", () => {
    const runs = Array.from({ length: MAX_RUNS + 1 }, (_, n) => done(`r${String(n)}`, 1));
    const { times } = heard(...runs);
    expect(times.has("r0")).toBe(false);
    expect(times.size).toBe(MAX_RUNS);
});

test("once nothing more will be heard, every run going ends then, and ended ones keep their end", () => {
    const { times } = heard(speaking("a", 1), speaking("b", 1), done("b", 2));
    expect(Object.fromEntries(allEnded(times, 9000))).toEqual({
        a: { began: 0, ended: 9000 },
        b: { began: 1000, ended: 2000 },
    });
});
