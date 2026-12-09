/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The participants in no conversation, which the canvas does not draw (it
 * draws participants in frames): a strip over it, each one to pick, or to
 * drag onto a frame to join that conversation (editor.md, "Open (2026-12-07)").
 */
import type { ReactElement } from "react";

import type { JsonObject } from "../flow";
import { inAnyConversation } from "./changes";
import { getIn, isObject } from "./doc";
import { carrying } from "./dragged";
import { wordsFor } from "./names";
import type { Selection } from "./selection";

export interface UnplacedProps {
    readonly doc: JsonObject;
    readonly selection: Selection;
    readonly select: (selection: Selection) => void;
}

export function Unplaced({ doc, selection, select }: UnplacedProps): ReactElement | null {
    const participants = getIn(doc, ["participants"]);
    const ids = isObject(participants)
        ? Object.keys(participants).filter(pid => !inAnyConversation(doc, pid))
        : [];
    if (ids.length === 0) {
        return null;
    }
    const words = wordsFor(doc, "participants");
    return (
        <div className="wz-unplaced" role="group" aria-label="In no conversation">
            <span className="wz-unplaced-head">In no conversation: drag onto a frame to add</span>
            {ids.map(pid => (
                <button
                    key={pid}
                    type="button"
                    className="wz-unplaced-item"
                    aria-current={
                        selection.kind === "participant" && selection.id === pid ? "true" : undefined
                    }
                    {...carrying({ what: "participant", id: pid })}
                    onClick={() => {
                        select({ kind: "participant", id: pid });
                    }}
                >
                    {words(pid)}
                </button>
            ))}
        </div>
    );
}
