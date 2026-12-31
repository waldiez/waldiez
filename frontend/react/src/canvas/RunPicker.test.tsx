/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";

import { follow, MAX_RUNS, NO_RUNS } from "../run";
import { RunPicker } from "./RunPicker";

test("the runs going that are followed no more are counted", () => {
    const speaking = {
        event: "speaking",
        conversation: "c",
        depth: 0,
        turn: 1,
        speaker: "a",
        cost_usd: 0,
    } as const;
    const ids = Array.from({ length: MAX_RUNS + 2 }, (_, i) => `r${String(i)}`);
    const runs = ids.reduce((before, run) => follow(before, { ...speaking, run }), NO_RUNS);
    render(<RunPicker runs={runs} selected={undefined} onSelect={() => undefined} />);
    expect(screen.getByText("and 2 more going, not shown")).toBeDefined();
});
