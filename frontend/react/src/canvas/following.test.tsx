/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { follow, NO_RUNS, type RunEvent, type Runs } from "../run";
import { FlowView } from "./FlowView";

function review(): Flow {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error("the example does not parse");
    }
    return parsed.flow;
}

const REVIEW = review();

function turn(run: string, n: number, speaker: string, text: string, cost = 0): RunEvent {
    return { event: "turn", run, conversation: "review", depth: 0, turn: n, speaker, text, cost_usd: cost };
}

function runsOf(events: readonly RunEvent[]): Runs {
    return events.reduce(follow, NO_RUNS);
}

test("a run whose start was not seen does not take the place of the one on show", () => {
    const numbered = (run: string, seq: number, text: string): RunEvent => ({
        ...turn(run, seq, "writer", text),
        seq,
    });
    const mine = [numbered("mine", 1, "Mine.")];
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(mine)} />);
    rerender(<FlowView flow={REVIEW} runs={runsOf([...mine, numbered("older", 4, "Older.")])} />);
    expect(screen.getAllByText("Mine.").length).toBeGreaterThan(0);
    expect(screen.queryByText("Older.")).toBeNull();
});

test("a run its host asks to show is shown, until the reader picks another", async () => {
    const user = userEvent.setup();
    const runs = runsOf([turn("first-run", 1, "writer", "old"), turn("second-run", 1, "writer", "new")]);
    const { rerender } = render(<FlowView flow={REVIEW} runs={runs} show="first-run" />);
    expect(screen.getAllByText("old").length).toBeGreaterThan(0);
    await user.selectOptions(screen.getByRole("combobox", { name: /run/i }), "second-run");
    expect(screen.getAllByText("new").length).toBeGreaterThan(0);
    rerender(<FlowView flow={REVIEW} runs={runs} show="second-run" />);
    rerender(<FlowView flow={REVIEW} runs={runs} show="first-run" />);
    expect(await screen.findAllByText("old")).toBeDefined();
});
