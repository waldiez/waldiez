/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen } from "@testing-library/react";

import { defined, example } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { follow, NO_RUNS, type RunEvent, type TurnEvent } from "../run";
import { FlowView } from "./FlowView";
import { elapsed, RunFigures, runTurn } from "./RunFigures";
import { TICK_MS } from "./useNow";

function review(): Flow {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

const said = (n: number, cost: number): TurnEvent => ({
    event: "turn",
    run: "r1",
    conversation: "review",
    depth: 0,
    turn: n,
    speaker: "writer",
    text: "A draft.",
    cost_usd: cost,
});

const speaking = (n: number): RunEvent => ({
    event: "speaking",
    run: "r1",
    conversation: "review",
    depth: 0,
    turn: n,
    speaker: "critic",
    cost_usd: 0.0002,
});

/** A run that broke before saying anything. */
const BROKE: RunEvent = {
    event: "done",
    run: "r1",
    outcome: "error",
    conversation: null,
    reason: "x",
    output: null,
    total_cost_usd: null,
};

function runOf(...events: RunEvent[]) {
    return defined(events.reduce(follow, NO_RUNS).byId.get("r1"), "the run");
}

test("a clock's words: minutes and seconds, and hours once there are any", () => {
    expect(elapsed(41_900)).toBe("0:41");
    expect(elapsed(725_000)).toBe("12:05");
    expect(elapsed(3_723_000)).toBe("1:02:03");
    expect(elapsed(-5)).toBe("0:00");
});

test("the turn is the one being taken, else the last taken, of its conversation's most", () => {
    const flow = review();
    expect(runTurn(flow, runOf(said(1, 0)))).toEqual({ turn: 1, max: 6 });
    expect(runTurn(flow, runOf(said(1, 0), speaking(2)))).toEqual({ turn: 2, max: 6 });
    // Nothing said yet, or said in a conversation the flow does not have: no turn.
    const nothing = runOf(BROKE);
    expect(runTurn(flow, nothing)).toBeUndefined();
    expect(runTurn(flow, runOf({ ...said(1, 0), conversation: "gone" }))).toBeUndefined();
});

test("a run going counts on every tick; once it ended, its time stays", () => {
    vi.useFakeTimers({ now: 10_000 });
    try {
        const flow = review();
        const run = runOf(said(1, 0.0011), speaking(2));
        const { rerender } = render(<RunFigures flow={flow} run={run} times={{ began: 10_000 }} />);
        const figures = screen.getByLabelText("Run #1");
        expect(figures.textContent).toBe("Turn2 / 6Cost$0.0013Elapsed0:00");
        act(() => {
            vi.advanceTimersByTime(41 * TICK_MS);
        });
        expect(figures.textContent).toContain("Elapsed0:41");
        rerender(<RunFigures flow={flow} run={run} times={{ began: 10_000, ended: 52_000 }} />);
        act(() => {
            vi.advanceTimersByTime(60 * TICK_MS);
        });
        expect(figures.textContent).toContain("Elapsed0:42");
        rerender(<RunFigures flow={flow} run={runOf(BROKE)} />);
        expect(figures.textContent).toBe("Turn–Cost$0.00");
    } finally {
        vi.useRealTimers();
    }
});

test("the live view shows the figures of the run it follows, with the time its host kept", () => {
    const flow = review();
    const runs = [said(1, 0)].reduce(follow, NO_RUNS);
    const { rerender } = render(<FlowView flow={flow} />);
    expect(screen.queryByLabelText("Run #1")).toBeNull();
    rerender(<FlowView flow={flow} runs={runs} times={new Map([["r1", { began: 0, ended: 61_000 }]])} />);
    expect(screen.getByLabelText("Run #1").textContent).toBe("Turn1 / 6Cost$0.00Elapsed1:01");
    rerender(<FlowView flow={flow} runs={runs} />);
    expect(screen.getByLabelText("Run #1").textContent).toBe("Turn1 / 6Cost$0.00");
});
