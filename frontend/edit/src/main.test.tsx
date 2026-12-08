/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, screen } from "@testing-library/react";

test("without a token in its address, the page says where to find one", async () => {
    document.body.innerHTML = '<div id="root"></div>';
    await act(async () => {
        await import("./main");
    });
    expect(screen.getByText(/carries the token this page needs/)).toBeDefined();
});

test("with a token, the page asks the server for the folder and its tools", async () => {
    vi.resetModules();
    window.history.replaceState(null, "", "/?token=t");
    const asked: string[] = [];
    vi.stubGlobal("fetch", async (path: string) => {
        asked.push(path);
        return Promise.resolve(new Response("the token is wrong", { status: 403 }));
    });
    document.body.innerHTML = '<div id="root"></div>';
    await act(async () => {
        await import("./main");
    });
    expect(await screen.findByText("The folder cannot be read: the token is wrong")).toBeDefined();
    // Strict mode asks twice, and the page keeps one answer.
    expect(new Set(asked)).toEqual(new Set(["./api/state", "./api/tools"]));
    vi.unstubAllGlobals();
    window.history.replaceState(null, "", "/");
});

test("without a root there is nothing to draw into", async () => {
    vi.resetModules();
    document.body.innerHTML = "";
    await import("./main");
    expect(document.body.innerHTML).toBe("");
});
