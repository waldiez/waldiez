/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, renderHook } from "@testing-library/react";

import { schemeOf, useNotebookScheme } from "./scheme";

afterEach(() => {
    delete document.body.dataset["jpThemeLight"];
    document.body.className = "";
    document.documentElement.style.colorScheme = "";
});

test("JupyterLab's theme says it on the body", () => {
    document.body.dataset["jpThemeLight"] = "false";
    expect(schemeOf(document)).toBe("dark");
    document.body.dataset["jpThemeLight"] = "true";
    expect(schemeOf(document)).toBe("light");
});

test.each([
    ["vscode-dark", "dark"],
    ["vscode-high-contrast", "dark"],
    ["vscode-light", "light"],
    ["vscode-high-contrast-light", "light"],
] as const)("VS Code's %s is %s", (name, scheme) => {
    document.body.classList.add(name);
    expect(schemeOf(document)).toBe(scheme);
});

test("VS Code's light high contrast says the plain one beside it, and is light", () => {
    document.body.classList.add("vscode-high-contrast", "vscode-high-contrast-light");
    expect(schemeOf(document)).toBe("light");
});

test.each([
    ["dark", "dark"],
    ["light", "light"],
    ["light dark", "system"],
    ["", "system"],
] as const)("any other page's color-scheme %j is %s", (said, scheme) => {
    document.documentElement.style.colorScheme = said;
    expect(schemeOf(document)).toBe(scheme);
});

test("a document in no window says nothing either way", () => {
    expect(schemeOf(document.implementation.createHTMLDocument())).toBe("system");
});

test("a theme switched while open is followed", async () => {
    const { result, unmount } = renderHook(() => useNotebookScheme());
    expect(result.current).toBe("system");
    await act(async () => {
        document.body.dataset["jpThemeLight"] = "false";
        await Promise.resolve();
    });
    expect(result.current).toBe("dark");
    unmount(); // before the page is put back as it was, which it would follow
});
