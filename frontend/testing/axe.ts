/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * axe's check of a part of a page, run inside React's `act`: the page goes on
 * updating while axe reads it (React Flow's background measuring, a run's
 * clock ticking), and an update outside `act` is warned of.
 */
import { act } from "@testing-library/react";
import axe from "axe-core";

/** What axe finds in ``node``, contrast aside: the test page lays nothing out, so it has none to measure. */
export async function axeRun(node: Element): Promise<axe.AxeResults> {
    let results: axe.AxeResults | undefined;
    await act(async () => {
        results = await axe.run(node, { rules: { "color-contrast": { enabled: false } } });
    });
    if (results === undefined) {
        throw new Error("axe gave no results");
    }
    return results;
}
