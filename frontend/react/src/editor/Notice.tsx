/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Words about a change just made that took something away (a pattern dropped
 * on a conversation replaces its routing), with Undo beside them: shown over
 * the canvas while the document is still what the change made, for
 * `NOTICE_MS` at most, or until dismissed.
 */
import { useEffect, type ReactElement } from "react";

import type { JsonObject } from "../flow";

/** How long a notice stays, at most. */
export const NOTICE_MS = 10_000;

/** What a notice says, and the document the change it is about made. */
export interface Said {
    readonly text: string;
    readonly doc: JsonObject;
}

export interface NoticeProps {
    readonly said: Said | undefined;
    /** The document now: a notice about another one is not shown (its Undo would take back something else). */
    readonly doc: JsonObject;
    readonly onUndo: () => void;
    readonly onDismiss: () => void;
}

export function Notice({ said, doc, onUndo, onDismiss }: NoticeProps): ReactElement | null {
    const shown = said?.doc === doc ? said : undefined;
    const showing = shown !== undefined;
    useEffect(() => {
        if (!showing) {
            return undefined;
        }
        const timer = setTimeout(onDismiss, NOTICE_MS);
        return () => {
            clearTimeout(timer);
        };
    }, [showing, onDismiss]);
    return shown === undefined ? null : (
        <div className="wz-notice" role="status">
            <span>{shown.text}</span>
            <button type="button" onClick={onUndo}>
                Undo
            </button>
            <button type="button" className="wz-notice-close" aria-label="Dismiss" onClick={onDismiss}>
                ×
            </button>
        </div>
    );
}
