/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";

import { example } from "../../../testing/flows";
import type { ColorScheme } from "../canvas";
import { parseFlow } from "../flow";
import { RunView } from "./RunView";
import { NOTHING_RUN } from "./state";

// How a run goes from the panel is `waldiez edit`'s to test, over its socket (edit/src/running.test.tsx).
test.each<[ColorScheme | undefined, ColorScheme]>([
    ["dark", "dark"],
    ["light", "light"],
    [undefined, "system"],
])("the panel and the run drawn in it are both in the page's scheme: %s", (given, shown) => {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error("the example is a flow");
    }
    const nothing = (): void => undefined;
    render(
        <RunView
            flow={parsed.flow}
            state={NOTHING_RUN}
            {...(given === undefined ? {} : { colorMode: given })}
            onStart={nothing}
            stepping={{ can: () => false, onStep: vi.fn(), onGo: vi.fn(), onPause: vi.fn() }}
            onAnswer={nothing}
            onStop={nothing}
            onBack={nothing}
        />,
    );
    const panel = screen.getByRole("region", { name: "Running Draft review" });
    expect(panel.dataset["colorMode"]).toBe(shown);
    expect(panel.querySelector<HTMLElement>(".waldiez")?.dataset["colorMode"]).toBe(shown);
});
