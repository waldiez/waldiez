/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the page has open, and whether something would be lost with it. The
 * page keeps no files: a flow is kept when it is as it was opened or last
 * downloaded. Opening another over changes not kept asks first, and so does
 * leaving the page.
 */
import type { JsonObject } from "@waldiez/react";
import { useCallback, useEffect, useState } from "react";

import type { Opened } from "./open";

/** Something to open, and the example it is ("": none). */
interface Opening {
    readonly opened: Opened;
    readonly example: string;
}

interface Page {
    readonly shown: Opening | undefined;
    /** How many times something was opened: each starts the editor afresh, even of the same file again. */
    readonly openings: number;
    /** The flow as the editor has it, and as it was opened or last downloaded. */
    readonly doc: JsonObject | undefined;
    readonly kept: JsonObject | undefined;
    /** What waits for the reader to agree to lose the changes. */
    readonly waiting: Opening | undefined;
}

export interface OpenedPage {
    readonly opened: Opened | undefined;
    readonly example: string;
    readonly openings: number;
    readonly asking: boolean;
    readonly open: (opened: Opened, example?: string) => void;
    readonly change: (doc: JsonObject) => void;
    readonly downloaded: (doc: JsonObject) => void;
    readonly discard: () => void;
    readonly stay: () => void;
}

const NOTHING: Page = {
    shown: undefined,
    openings: 0,
    doc: undefined,
    kept: undefined,
    waiting: undefined,
};

export function useOpened(): OpenedPage {
    const [page, setPage] = useState(NOTHING);
    const unkept = page.doc !== page.kept;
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

    const open = useCallback((opened: Opened, example = "") => {
        const next = { opened, example };
        setPage(before =>
            before.doc === before.kept ? showing(before, next) : { ...before, waiting: next },
        );
    }, []);
    const change = useCallback((doc: JsonObject) => {
        setPage(before => (before.doc === doc ? before : { ...before, doc }));
    }, []);
    const downloaded = useCallback((doc: JsonObject) => {
        setPage(before => ({ ...before, kept: doc }));
    }, []);
    const discard = useCallback(() => {
        setPage(before => showing(before, before.waiting));
    }, []);
    const stay = useCallback(() => {
        setPage(before => ({ ...before, waiting: undefined }));
    }, []);
    return {
        opened: page.shown?.opened,
        example: page.shown?.example ?? "",
        openings: page.openings,
        asking: page.waiting !== undefined,
        open,
        change,
        downloaded,
        discard,
        stay,
    };
}

/** The page with ``next`` open, nothing to lose yet. */
function showing(before: Page, next: Opening | undefined): Page {
    const doc = next?.opened.ok === true ? next.opened.doc : undefined;
    return { shown: next, openings: before.openings + 1, doc, kept: doc, waiting: undefined };
}
