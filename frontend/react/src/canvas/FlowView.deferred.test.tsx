/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen } from "@testing-library/react";
import { useEffect, useState, type ReactElement } from "react";
import { flushSync } from "react-dom";

import { defined, example } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { follow, NO_RUNS, type Runs } from "../run";
import { FlowView } from "./FlowView";
import type { Asked } from "./Questions";

function review(): Flow {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

const REVIEW = review();
const RUNS = follow(NO_RUNS, {
    event: "turn",
    run: "a",
    conversation: "review",
    depth: 0,
    turn: 1,
    speaker: "writer",
    text: "v1",
    cost_usd: 0,
});

interface Told {
    readonly runs: Runs;
    readonly questions: readonly Asked[];
}

const NOTHING_TOLD: Told = { runs: NO_RUNS, questions: [] };

/** A view of what it is told; ``ready`` gets what tells it. */
function Host({ ready }: { readonly ready: (tell: (told: Told) => void) => void }): ReactElement {
    const [told, setTold] = useState(NOTHING_TOLD);
    useEffect(() => {
        ready(setTold);
    }, [ready]);
    return <FlowView flow={REVIEW} {...told} onAnswer={() => undefined} />;
}

test.each([
    ["turns", "Turns", RUNS, []],
    ["questions", "Questions", NO_RUNS, [{ id: "q", text: "Publish?", options: ["yes"], context: "" }]],
] as const)(
    "a run's %s are not drawn while the canvas is told of a new size",
    async (_, name, runs, questions) => {
        const ready = vi.fn<(tell: (told: Told) => void) => void>();
        render(<Host ready={ready} />);
        const [tell] = defined(ready.mock.lastCall);
        await act(async () => {
            // React draws what waits at once then, as it does here.
            // eslint-disable-next-line @eslint-react/dom-no-flush-sync -- what is tested is what it leaves out
            flushSync(() => {
                tell({ runs, questions });
            });
            expect(screen.queryByRole("region", { name })).toBeNull();
            await Promise.resolve();
        });
        expect(screen.getByRole("region", { name })).toBeDefined();
    },
);
