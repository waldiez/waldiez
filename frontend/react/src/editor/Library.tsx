/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the flow has, to pick and to add to: its conversations, its
 * participants by kind, and its models and tools, each with a way to add one.
 * A participant added while a
 * conversation (or a participant in one) is selected goes into that
 * conversation.
 */
import type { ReactElement } from "react";

import type { Id, JsonObject } from "../flow";
import {
    addConversation,
    addModel,
    addParticipant,
    addTool,
    type Changed,
    type NewKind,
    type NewTool,
} from "./changes";
import { getIn, isObject } from "./doc";
import type { Selection } from "./selection";

export interface LibraryProps {
    readonly doc: JsonObject;
    readonly selection: Selection;
    readonly select: (selection: Selection) => void;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

/** A section's entries: each id with the name it is shown as, and its kind when it has one. */
function entries(doc: JsonObject, section: string): [Id, string, string | undefined][] {
    const value = getIn(doc, [section]);
    if (!isObject(value)) {
        return [];
    }
    return Object.entries(value).map(([id, entry]) => {
        const name = isObject(entry) && typeof entry["name"] === "string" ? entry["name"] : "";
        const kind = isObject(entry) && typeof entry["kind"] === "string" ? entry["kind"] : undefined;
        return [id, name === "" ? id : name, kind];
    });
}

/** The conversation a new participant goes into: the one selected, or the one it was picked in. */
function into(selection: Selection): Id | undefined {
    if (selection.kind === "conversation") {
        return selection.id;
    }
    return selection.kind === "participant" ? selection.conversation : undefined;
}

const KINDS: readonly NewKind[] = ["llm", "human"];
const TOOLS: readonly NewTool[] = ["registered", "module", "mcp"];

export function Library({ doc, selection, select, change }: LibraryProps): ReactElement {
    const target = into(selection);
    const participants = entries(doc, "participants");
    const isPicked = (kind: Selection["kind"], id: Id): boolean =>
        selection.kind === kind && "id" in selection && selection.id === id;
    const list = (
        kind: "conversation" | "participant" | "model" | "tool",
        items: [Id, string, string | undefined][],
    ) => (
        <ul className="wz-library-list">
            {items.map(([id, name]) => (
                <li key={id}>
                    <button
                        type="button"
                        className="wz-library-item"
                        aria-current={isPicked(kind, id) ? "true" : undefined}
                        onClick={() => {
                            select({ kind, id });
                        }}
                    >
                        {name}
                        {name === id ? null : <code>{id}</code>}
                    </button>
                </li>
            ))}
        </ul>
    );
    return (
        <nav className="wz-library" aria-label="Library">
            <h3 className="wz-library-head">Conversations</h3>
            {list("conversation", entries(doc, "conversations"))}
            <button
                type="button"
                className="wz-library-add"
                onClick={() => {
                    change(addConversation);
                }}
            >
                + Conversation
            </button>
            <h3 className="wz-library-head">Participants</h3>
            {list("participant", participants)}
            <div className="wz-library-adds">
                {KINDS.map(kind => (
                    <button
                        key={kind}
                        type="button"
                        className="wz-library-add"
                        onClick={() => {
                            change(d => addParticipant(d, kind, target));
                        }}
                    >
                        + {kind}
                    </button>
                ))}
            </div>
            <p className="wz-field-hint">
                {target === undefined ? "Added to no conversation yet." : `Added to ${target}.`}
            </p>
            <h3 className="wz-library-head">Models</h3>
            {list("model", entries(doc, "models"))}
            <button
                type="button"
                className="wz-library-add"
                onClick={() => {
                    change(addModel);
                }}
            >
                + Model
            </button>
            <h3 className="wz-library-head">Tools</h3>
            {list("tool", entries(doc, "tools"))}
            <div className="wz-library-adds">
                {TOOLS.map(kind => (
                    <button
                        key={kind}
                        type="button"
                        className="wz-library-add"
                        onClick={() => {
                            change(d => addTool(d, kind));
                        }}
                    >
                        + {kind}
                    </button>
                ))}
            </div>
        </nav>
    );
}
