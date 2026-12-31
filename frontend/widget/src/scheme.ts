/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The notebook's colour scheme, so the view looks like the page it is in:
 * JupyterLab and Notebook say it on the body (`data-jp-theme-light`), VS Code
 * by the body's class (`vscode-dark`, `vscode-high-contrast`, `vscode-light`);
 * any other page by its root's `color-scheme`. Watched, so a theme switched
 * while the notebook is open is followed.
 */
import type { ColorScheme } from "@waldiez/react";
import { useEffect, useState } from "react";

/** VS Code's body classes, by the scheme each says. */
const VSCODE: readonly (readonly [string, ColorScheme])[] = [
    // Before the plain one, which its light theme has beside it.
    ["vscode-high-contrast-light", "light"],
    ["vscode-dark", "dark"],
    ["vscode-high-contrast", "dark"],
    ["vscode-light", "light"],
];

/** The scheme ``doc`` says it is in; "system" when it says nothing either way. */
export function schemeOf(doc: Document): ColorScheme {
    const jupyter = doc.body.dataset["jpThemeLight"];
    if (jupyter !== undefined) {
        return jupyter === "false" ? "dark" : "light";
    }
    const vscode = VSCODE.find(([name]) => doc.body.classList.contains(name));
    return vscode === undefined ? rootScheme(doc) : vscode[1];
}

/** What the root's ``color-scheme`` says; "system" for both or neither. */
function rootScheme(doc: Document): ColorScheme {
    const words = (doc.defaultView?.getComputedStyle(doc.documentElement).colorScheme ?? "").split(/\s+/);
    // A page that offers both ("light dark") leaves it to the reader's system.
    if (words.includes("dark") === words.includes("light")) {
        return "system";
    }
    return words.includes("dark") ? "dark" : "light";
}

/** The scheme of the notebook the view is in, kept current. */
export function useNotebookScheme(doc: Document = document): ColorScheme {
    const [scheme, setScheme] = useState(() => schemeOf(doc));
    useEffect(() => {
        const observer = new MutationObserver(() => {
            setScheme(schemeOf(doc));
        });
        observer.observe(doc.body, { attributes: true });
        observer.observe(doc.documentElement, { attributes: true });
        return () => {
            observer.disconnect();
        };
    }, [doc]);
    return scheme;
}
