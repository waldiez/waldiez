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
import { wordsFor, type Named } from "./names";
import type { Selection } from "./selection";

export interface LibraryProps {
    readonly doc: JsonObject;
    readonly selection: Selection;
    readonly select: (selection: Selection) => void;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

/** One entry of a section: its id, the words it is shown as, and the id beside them, if shown. */
type Entry = readonly [Id, string, Id | undefined];

function idsOf(doc: JsonObject, section: string): Id[] {
    const value = getIn(doc, [section]);
    return isObject(value) ? Object.keys(value) : [];
}

/** Participants and conversations, by name: the id is for the Advanced field, and the tooltip. */
function named(doc: JsonObject, section: Named): Entry[] {
    const words = wordsFor(doc, section);
    return idsOf(doc, section).map(id => [id, words(id), undefined]);
}

/** Models and tools, by id: what a choice names them by; a registered tool's name beside it. */
function byId(doc: JsonObject, section: "models" | "tools"): Entry[] {
    return idsOf(doc, section).map(id => {
        const name = getIn(doc, [section, id, "name"]);
        return typeof name === "string" && name !== "" && name !== id ? [id, name, id] : [id, id, undefined];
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
    const isPicked = (kind: Selection["kind"], id: Id): boolean =>
        selection.kind === kind && "id" in selection && selection.id === id;
    const list = (kind: "conversation" | "participant" | "model" | "tool", items: readonly Entry[]) => (
        <ul className="wz-library-list">
            {items.map(([id, words, beside]) => (
                <li key={id}>
                    <button
                        type="button"
                        className="wz-library-item"
                        title={words === id ? undefined : `id: ${id}`}
                        aria-current={isPicked(kind, id) ? "true" : undefined}
                        onClick={() => {
                            select({ kind, id });
                        }}
                    >
                        {words}
                        {beside === undefined ? null : <code>{beside}</code>}
                    </button>
                </li>
            ))}
        </ul>
    );
    return (
        <nav className="wz-library" aria-label="Library">
            <h3 className="wz-library-head">Conversations</h3>
            {list("conversation", named(doc, "conversations"))}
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
            {list("participant", named(doc, "participants"))}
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
                {target === undefined
                    ? "Added to no conversation yet."
                    : `Added to ${wordsFor(doc, "conversations")(target)}.`}
            </p>
            <h3 className="wz-library-head">Models</h3>
            {list("model", byId(doc, "models"))}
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
            {list("tool", byId(doc, "tools"))}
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
