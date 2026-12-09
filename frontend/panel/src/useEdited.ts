/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The flow the tab's editor holds. The tab keeps no files, so it is kept here,
 * and in the browser's session storage. That way it outlives the tab being left
 * for another of the dashboard's pages, and a reload.
 *
 * It counts as kept when it is as it was opened or last downloaded. Opening
 * another (New, a file, a copy of a running flow) over changes not kept asks
 * first, and so does leaving the page.
 */
import { blankFlow, type JsonObject } from "@waldiez/react";
import { useCallback, useEffect, useState } from "react";

/** Where the flow is kept in session storage. */
export const KEPT_KEY = "waldiez:edited";

/** The flow being edited, as kept, and how many times one was opened (each opening a fresh editor). */
export interface Edited {
    readonly doc: JsonObject;
    /** The document as it was opened or last downloaded: `doc` while nothing is to lose. */
    readonly kept: JsonObject;
    readonly openings: number;
}

export interface Editing {
    readonly edited: Edited;
    /** Whether there are changes not downloaded. */
    readonly unkept: boolean;
    /** Opens ``doc`` in a fresh editor, then ``then``; over changes not kept, once the person agrees. */
    readonly open: (doc: JsonObject, then?: () => void) => void;
    /** Told the document as it changes. */
    readonly change: (doc: JsonObject) => void;
    /** Told the document each time it is downloaded. */
    readonly downloaded: (doc: JsonObject) => void;
    /** Whether an opening waits for the person to agree to lose the changes. */
    readonly asking: boolean;
    readonly discard: () => void;
    readonly stay: () => void;
}

/** Keeps the flow in ``storage`` (null: nowhere; by default the session's, when the browser allows it). */
export function useEdited(storage: Storage | null = sessionStore()): Editing {
    const [edited, setEdited] = useState<Edited>(() => restored(storage));
    const [waiting, setWaiting] = useState<{ readonly then: () => void }>();
    const unkept = edited.doc !== edited.kept;

    useEffect(() => {
        keep(storage, edited);
    }, [storage, edited]);

    useEffect(() => {
        if (!unkept) {
            return undefined;
        }
        const leaving = (event: BeforeUnloadEvent): void => {
            event.preventDefault();
        };
        window.addEventListener("beforeunload", leaving);
        return () => {
            window.removeEventListener("beforeunload", leaving);
        };
    }, [unkept]);

    const open = (doc: JsonObject, then?: () => void): void => {
        const go = (): void => {
            setEdited(before => ({ doc, kept: doc, openings: before.openings + 1 }));
            then?.();
        };
        if (unkept) {
            setWaiting({ then: go });
        } else {
            go();
        }
    };
    const change = useCallback((doc: JsonObject) => {
        setEdited(before => (before.doc === doc ? before : { ...before, doc }));
    }, []);
    const downloaded = useCallback((doc: JsonObject) => {
        setEdited(before => ({ ...before, kept: doc }));
    }, []);
    return {
        edited,
        unkept,
        open,
        change,
        downloaded,
        asking: waiting !== undefined,
        discard: () => {
            setWaiting(undefined);
            waiting?.then();
        },
        stay: () => {
            setWaiting(undefined);
        },
    };
}

/** A new flow, nothing to lose. */
export function firstEdited(): Edited {
    const doc = blankFlow("New flow");
    return { doc, kept: doc, openings: 0 };
}

/** The flow kept in ``storage``, or a new one when none is, or it cannot be read. */
function restored(storage: Storage | null): Edited {
    const first = firstEdited();
    let saved: unknown;
    try {
        saved = JSON.parse(storage?.getItem(KEPT_KEY) ?? "null");
    } catch {
        return first;
    }
    if (!isObject(saved) || !isObject(saved["doc"])) {
        return first;
    }
    const doc = saved["doc"];
    // Changes not kept stay so: measured from what can no longer be the document.
    return { doc, kept: saved["unkept"] === true ? first.doc : doc, openings: 0 };
}

/** Keeps ``edited`` in ``storage``; storage that refuses (full, or switched off) keeps nothing. */
function keep(storage: Storage | null, edited: Edited): void {
    try {
        storage?.setItem(KEPT_KEY, JSON.stringify({ doc: edited.doc, unkept: edited.doc !== edited.kept }));
    } catch {
        // The flow lives as long as the tab then.
    }
}

/** The session's storage; null where the browser refuses it (it throws, with storage blocked). */
export function sessionStore(): Storage | null {
    try {
        return window.sessionStorage;
    } catch {
        return null;
    }
}

function isObject(value: unknown): value is JsonObject {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
