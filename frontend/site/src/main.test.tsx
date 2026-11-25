/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { screen } from "@testing-library/react";

test("the page draws into its root", async () => {
    document.body.innerHTML = '<div id="root"></div>';
    await import("./main");
    expect(await screen.findByRole("heading", { name: "Waldiez canvas" })).toBeDefined();
});

test("without a root there is nothing to draw into", async () => {
    vi.resetModules();
    document.body.innerHTML = "";
    await import("./main");
    expect(document.body.innerHTML).toBe("");
});
