/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The dashboard's colour scheme, so the tab looks like the page it is in.
 *
 * Read the standard way a page states it: the root's computed `color-scheme`,
 * else a `<meta name="color-scheme">` (the wactorz dashboard has
 * `content="dark"`). Watched for changes, so a dashboard that later switches
 * between light and dark is followed without the tab knowing how it does.
 */
import type { ColorScheme } from "@waldiez/react";
import { useEffect, useState } from "react";

/** The scheme ``doc`` says it is in; "system" when it says nothing either way. */
export function schemeOf(doc: Document): ColorScheme {
    const computed = doc.defaultView?.getComputedStyle(doc.documentElement).colorScheme ?? "";
    const meta = doc.querySelector('meta[name="color-scheme"]')?.getAttribute("content") ?? "";
    for (const said of [computed, meta]) {
        const words = said.split(/\s+/);
        // A page that offers both ("light dark") leaves it to the reader's system.
        if (words.includes("dark") !== words.includes("light")) {
            return words.includes("dark") ? "dark" : "light";
        }
    }
    return "system";
}

/** The scheme of the page the tab is in, kept current. */
export function useHostScheme(doc: Document = document): ColorScheme {
    const [scheme, setScheme] = useState(() => schemeOf(doc));
    useEffect(() => {
        const observer = new MutationObserver(() => {
            setScheme(schemeOf(doc));
        });
        // The root's classes and style, and the head's meta tags, are where a page changes it.
        observer.observe(doc.documentElement, { attributes: true });
        observer.observe(doc.head, { attributes: true, childList: true, subtree: true });
        return () => {
            observer.disconnect();
        };
    }, [doc]);
    return scheme;
}
