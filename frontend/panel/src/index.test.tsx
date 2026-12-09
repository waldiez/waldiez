/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, screen } from "@testing-library/react";

import type { PanelHost } from "./host";
import { apiVersion, mount } from "./index";

const host: PanelHost = {
    apiVersion: 1,
    route: () => [],
    onRoute: () => () => undefined,
    navigate: () => undefined,
    request: async () => Promise.resolve({ ok: true, value: { flows: [] } }),
    subscribe: () => () => undefined,
};

test("the tab is written for the dashboard's first host version", () => {
    expect(apiVersion).toBe(1);
});

test("mounting draws the tab with its style, and the function it returns takes both out", async () => {
    const root = document.createElement("div");
    document.body.append(root);
    let unmount: () => void = () => undefined;
    act(() => {
        unmount = mount(root, host);
    });
    expect(root.querySelector("style")?.textContent).toBeDefined();
    expect(await screen.findByText(/No flow runs on this wactorz yet/)).toBeDefined();
    act(() => {
        unmount();
    });
    expect(root.innerHTML).toBe("");
});
