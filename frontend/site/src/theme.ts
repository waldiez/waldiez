/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page's theme: the system's, light or dark, kept in the browser for the
 * next visit. A browser that keeps nothing (storage off, a private window that
 * refuses it) still gets the theme for this visit.
 */
import type { ColorScheme } from "@waldiez/react";

/** Where the theme is kept. */
export const THEME_KEY = "waldiez.theme";

/** The themes, each with the words the choice shows. */
export const THEMES: readonly (readonly [ColorScheme, string])[] = [
    ["system", "system"],
    ["light", "light"],
    ["dark", "dark"],
];

function isScheme(value: string | null): value is ColorScheme {
    return THEMES.some(([scheme]) => scheme === value);
}

/** The browser's storage; undefined where it refuses it (reading it throws, with storage blocked). */
export function visitorStore(): Storage | undefined {
    try {
        return window.localStorage;
    } catch {
        return undefined;
    }
}

/** The theme kept from before, else the system's. */
export function keptTheme(storage: Pick<Storage, "getItem"> | undefined): ColorScheme {
    try {
        const kept = storage?.getItem(THEME_KEY) ?? null;
        return isScheme(kept) ? kept : "system";
    } catch {
        return "system";
    }
}

/** ``scheme`` kept for the next visit, where the browser keeps anything. */
export function keepTheme(storage: Pick<Storage, "setItem"> | undefined, scheme: ColorScheme): void {
    try {
        storage?.setItem(THEME_KEY, scheme);
    } catch {
        // Nothing is kept; the theme holds for this visit.
    }
}
