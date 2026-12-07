/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The id of a model, tool, participant or conversation, to rename: what is
 * typed is taken on Enter or on leaving the box, when it can be an id and no
 * other has it; Escape puts it back. Every reference follows (`rename.ts`). A
 * model's or tool's id is its name, so it is shown as one; a participant's or
 * conversation's is out of the way, under "Advanced", as its name is what the
 * editor shows.
 */
import { useId, useState, type ReactElement } from "react";

import type { Id, JsonObject } from "../flow";
import type { Changed } from "./changes";
import { renameEntry, renameNote, renameProblem, type Section } from "./rename";

export interface IdFieldProps {
    readonly doc: JsonObject;
    readonly section: Section;
    readonly id: Id;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
    /** For a participant picked in a conversation's frame: it stays picked there. */
    readonly pickedIn?: Id | undefined;
}

const HINTS: Readonly<Record<Section, string>> = {
    models: "Its name in the flow: renamed, every choice of it follows. A model with id default is the one used where none is chosen.",
    tools: "Its name in the flow: renamed, every use of it follows.",
    participants:
        "How the flow names it: renamed, its conversations, routing, handoffs and places on the canvas follow.",
    conversations:
        "How the flow names it: renamed, the agent's sequence, calls to it, {results.<id>} and its frame follow.",
};

export function IdField({ doc, section, id, change, pickedIn }: IdFieldProps): ReactElement {
    const fieldId = useId();
    // Typed, and the id it was typed over: a rename (or undo) elsewhere shows the id again.
    const [draft, setDraft] = useState<{ readonly text: string; readonly over: Id } | undefined>(undefined);
    const typed = draft?.over === id ? draft.text : id;
    const problem = typed === id ? undefined : renameProblem(doc, section, id, typed);
    const take = (): void => {
        if (typed !== id && problem === undefined) {
            change(d => {
                const renamed = renameEntry(d, section, id, typed);
                return pickedIn === undefined
                    ? renamed
                    : { ...renamed, selection: { kind: "participant", id: typed, conversation: pickedIn } };
            });
        }
    };
    return (
        <div className="wz-field">
            <label htmlFor={fieldId}>Id</label>
            <input
                id={fieldId}
                type="text"
                value={typed}
                spellCheck={false}
                onChange={event => {
                    setDraft({ text: event.target.value, over: id });
                }}
                onKeyDown={event => {
                    if (event.key === "Enter") {
                        take();
                    } else if (event.key === "Escape") {
                        setDraft(undefined);
                    }
                }}
                onBlur={take}
            />
            {problem === undefined ? (
                <RenameNote note={renameNote(doc, section, id, typed)} />
            ) : (
                <p className="wz-field-error">{problem}</p>
            )}
            <p className="wz-field-hint">{HINTS[section]}</p>
        </div>
    );
}

/** The Id field, folded under "Advanced": for what is shown by its name. */
export function AdvancedId(props: IdFieldProps): ReactElement {
    return (
        <details className="wz-advanced">
            <summary>Advanced</summary>
            <IdField {...props} />
        </details>
    );
}

function RenameNote({ note }: { readonly note: string | undefined }): ReactElement | null {
    return note === undefined ? null : <p className="wz-field-note">{note}</p>;
}
