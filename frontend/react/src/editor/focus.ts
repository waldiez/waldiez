/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A problem picked in the problems panel takes the focus to its field. The
 * field is the one at its pointer, or else the one nearest above it (a
 * prompt's line is said at the prompt). Each field says its pointer in
 * `data-at`.
 */
import { useCallback, useEffect, useRef, useState, type RefObject } from "react";

/** Focuses, inside ``root``, the field at ``pointer`` or the nearest one above it; whether one was. */
export function focusField(root: HTMLElement | null, pointer: string): boolean {
    if (root === null) {
        return false;
    }
    for (let at = pointer; ; at = at.slice(0, at.lastIndexOf("/"))) {
        const field = root.querySelector(`[data-at="${at.replace(/["\\]/gu, "\\$&")}"]`);
        const box = field?.querySelector<HTMLElement>("input, textarea, select, button");
        if (box !== undefined && box !== null) {
            box.focus();
            return true;
        }
        if (at === "") {
            return false;
        }
    }
}

/**
 * A ref for what holds the fields, and a function that asks for ``pointer``'s
 * field to be focused once the fields of what was just selected are drawn.
 */
export function useFocusOnPick<T extends HTMLElement>(): readonly [
    RefObject<T | null>,
    (pointer: string) => void,
] {
    const rootRef = useRef<T>(null);
    const [asked, setAsked] = useState<{ readonly pointer: string }>();
    useEffect(() => {
        if (asked !== undefined) {
            focusField(rootRef.current, asked.pointer);
        }
    }, [asked]);
    // A new object each time: the same problem picked twice focuses twice.
    const ask = useCallback((pointer: string) => {
        setAsked({ pointer });
    }, []);
    return [rootRef, ask] as const;
}
