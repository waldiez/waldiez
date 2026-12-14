/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the flow has, to pick and to add to: its conversations (and patterns,
 * conversations made ready to fill), its participants by kind, and its models
 * and tools, each with a way to add one.
 * A participant added while a
 * conversation (or a participant in one) is selected goes into that
 * conversation.
 */
import { useId, type ReactElement } from "react";

import type { Id, JsonObject, Problem } from "../flow";
import {
    addConversation,
    addModel,
    addParticipant,
    addTool,
    cannotAddKind,
    NEW_KINDS,
    type Changed,
    type NewKind,
    type NewTool,
} from "./changes";
import { getIn, isObject } from "./doc";
import { carrying } from "./dragged";
import { wordsFor, type Named } from "./names";
import { insertPattern, PATTERNS } from "./patterns";
import type { ToolCatalog } from "./catalog";
import { runMark, type RunMark } from "./runnable";
import type { Selection } from "./selection";

export interface LibraryProps {
    readonly doc: JsonObject;
    readonly selection: Selection;
    readonly select: (selection: Selection) => void;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
    /** The host's catalog, if it gave one: with no registered tools in it, none is offered. */
    readonly catalog?: ToolCatalog | undefined;
    /** What the flow runner refuses of the flow, when it loads: each model and tool marked by it. */
    readonly refused?: readonly Problem[] | undefined;
    /** Whose settings ``refused`` was judged by, as the problem list says it. */
    readonly judgedBy?: string;
}

/** A model's or tool's mark, beside it: whether the flow runner takes it, and why not. */
function Mark({
    id,
    mark,
}: {
    readonly id: string;
    readonly mark: RunMark | undefined;
}): ReactElement | null {
    return mark === undefined ? null : (
        <span id={id} className={mark.runs ? "wz-run-mark" : "wz-run-mark wz-export-only"} title={mark.why}>
            {mark.words}
        </span>
    );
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

/** What each kind of participant is added as, and what it is. */
const KIND_WORDS: Readonly<Record<NewKind, readonly [string, string]>> = {
    llm: ["llm", "A model's turns, from its prompt"],
    human: ["human", "A person's turns: an answer in their words, or one of its options"],
    function: ["function", "One of the flow's tools, called with its arguments: no model"],
    agent: ["wactorz agent", "A wactorz actor, asked with the last turn's text: its answer is the turn"],
};
const TOOLS: readonly NewTool[] = ["registered", "module", "mcp"];

/** What each kind of tool is added as, and what it is. */
const TOOL_WORDS: Readonly<Record<NewTool, readonly [string, string]>> = {
    registered: ["wactorz tool", "A tool the wactorz the flow runs on has, by its name"],
    module: ["Python function", "A function of a Python file in the flow's folder (runs only exported)"],
    mcp: [
        "MCP server",
        "The tools of an MCP server: at an address, by a server's name, or a command started",
    ],
};

/** Why a kind of tool cannot be added: a registered one when the host's catalog has none. */
function cannotAdd(kind: NewTool, catalog: ToolCatalog | undefined): string | undefined {
    return kind === "registered" && catalog?.tools.length === 0
        ? "The wactorz this flow runs on registers no tools: add a module or an MCP server instead."
        : undefined;
}

export function Library({
    doc,
    selection,
    select,
    change,
    catalog,
    refused,
    judgedBy = "a flow runner's default settings",
}: LibraryProps): ReactElement {
    const target = into(selection);
    const markId = useId();
    const markOf = (kind: Selection["kind"], id: Id): RunMark | undefined =>
        kind === "model" || kind === "tool" ? runMark(`${kind}s`, id, refused, judgedBy) : undefined;
    const isPicked = (kind: Selection["kind"], id: Id): boolean =>
        selection.kind === kind && "id" in selection && selection.id === id;
    const list = (kind: "conversation" | "participant" | "model" | "tool", items: readonly Entry[]) => (
        <ul className="wz-library-list">
            {items.map(([id, words, beside]) => {
                const mark = markOf(kind, id);
                const marked = `${markId}-${kind}-${id}`;
                return (
                    <li key={id} className="wz-library-entry">
                        <button
                            type="button"
                            className="wz-library-item"
                            title={words === id ? undefined : `id: ${id}`}
                            aria-current={isPicked(kind, id) ? "true" : undefined}
                            aria-describedby={mark === undefined ? undefined : marked}
                            // A participant is dragged onto a frame to join its conversation.
                            {...(kind === "participant" ? carrying({ what: "participant", id }) : {})}
                            onClick={() => {
                                select({ kind, id });
                            }}
                        >
                            {words}
                            {beside === undefined ? null : <code>{beside}</code>}
                        </button>
                        <Mark id={marked} mark={mark} />
                    </li>
                );
            })}
        </ul>
    );
    return (
        <nav className="wz-library" aria-label="Library">
            <button
                type="button"
                className="wz-library-item wz-library-flow"
                aria-current={selection.kind === "flow" ? "true" : undefined}
                title="The flow's name, its agent on wactorz, and what a run goes through (Escape)"
                onClick={() => {
                    select({ kind: "flow" });
                }}
            >
                Flow settings
            </button>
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
            <details className="wz-library-patterns">
                <summary title="A conversation made for you, run after the others: fill in its prompts">
                    Patterns
                </summary>
                <div className="wz-library-adds">
                    {PATTERNS.map(([name, words, about]) => (
                        <button
                            key={name}
                            type="button"
                            className="wz-library-add"
                            title={`${about}. Or drag it: onto a conversation, it takes the turns this way.`}
                            {...carrying({ what: "pattern", pattern: name })}
                            onClick={() => {
                                change(d => insertPattern(d, name));
                            }}
                        >
                            + {words}
                        </button>
                    ))}
                </div>
            </details>
            <h3 className="wz-library-head">Participants</h3>
            {list("participant", named(doc, "participants"))}
            <div className="wz-library-adds">
                {NEW_KINDS.map(kind => {
                    const why = cannotAddKind(doc, kind);
                    return (
                        <button
                            key={kind}
                            type="button"
                            className="wz-library-add"
                            disabled={why !== undefined}
                            title={why ?? `${KIND_WORDS[kind][1]}. Or drag it onto a conversation.`}
                            {...(why === undefined ? carrying({ what: "kind", kind }) : {})}
                            onClick={() => {
                                change(d => addParticipant(d, kind, target));
                            }}
                        >
                            + {KIND_WORDS[kind][0]}
                        </button>
                    );
                })}
            </div>
            <p className="wz-field-hint">
                {target === undefined
                    ? "A new one joins no conversation: select one first to add it there."
                    : `A new one joins ${wordsFor(doc, "conversations")(target)}.`}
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
                {TOOLS.map(kind => {
                    const why = cannotAdd(kind, catalog);
                    return (
                        <button
                            key={kind}
                            type="button"
                            className="wz-library-add"
                            disabled={why !== undefined}
                            title={why ?? TOOL_WORDS[kind][1]}
                            onClick={() => {
                                change(d => addTool(d, kind));
                            }}
                        >
                            + {TOOL_WORDS[kind][0]}
                        </button>
                    );
                })}
            </div>
        </nav>
    );
}
