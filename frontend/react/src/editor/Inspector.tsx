/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What is selected, its fields to edit: a participant, a conversation, one of
 * its transitions, the flow and its agent, or a model or tool. It reads the
 * document as it is, which may be wrong while it is edited, so every value is
 * read for what it is and a field shows empty when it is something else.
 */
import type { ReactElement } from "react";

import {
    expressionsFor,
    type Expression,
    type Flow,
    type Id,
    type JsonObject,
    type JsonValue,
} from "../flow";
import {
    deleteConversation,
    deleteParticipant,
    duplicateParticipant,
    join,
    leave,
    type Changed,
} from "./changes";
import { HandoffFields, ToolsField, type AbilitiesProps } from "./Abilities";
import { getIn, isObject, stringsAt, type Path } from "./doc";
import { AdvancedId } from "./IdField";
import { Delete, NumberField, Select, TextField, type Put } from "./fields";
import { ParticipantAvatar, Portrait } from "./Look";
import { ModelFields, ToolFields } from "./Entries";
import { FlowFields } from "./FlowFields";
import { SaidOf } from "./marks";
import { followName } from "./following";
import { AgentFields, FunctionFields } from "./Calling";
import { LeavingFields } from "./Leaving";
import { JsonField, ListField } from "./values";
import { Members } from "./Members";
import { wordsFor } from "./names";
import { chosenModel, defaultModelWords, modelOptions } from "./models";
import { ResultFields } from "./Result";
import { roleIn } from "./roles";
import { RoutingFields, transitionsAt } from "./Routing";
import type { Selection } from "./selection";
import type { Follow } from "./store";
import { TransitionFields } from "./Transition";

export interface InspectorProps {
    readonly doc: JsonObject;
    /** The last document that was a flow: what the offered template expressions are read from. */
    readonly flow: Flow | undefined;
    readonly selection: Selection;
    readonly put: Put;
    readonly settle: () => void;
    /** Settles a field, and joins what its edits lead to to their step (a new thing's id following its name). */
    readonly settleWith: (follow: Follow) => void;
    readonly select: (selection: Selection) => void;
    /** Makes a change larger than one field, one step to undo. */
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

export function Inspector(props: InspectorProps): ReactElement {
    return (
        // Takes the focus when what had it is gone (`useFocusKept`), so the editor's keys go on.
        <aside className="wz-inspector" aria-label="Inspector" tabIndex={-1}>
            <Shown {...props} />
        </aside>
    );
}

function Shown(props: InspectorProps): ReactElement {
    const { doc, selection } = props;
    switch (selection.kind) {
        case "flow":
            return <FlowFields {...props} />;
        case "participant":
            return there(
                getIn(doc, ["participants", selection.id]),
                <ParticipantFields {...props} id={selection.id} pickedIn={selection.conversation} />,
                <Missing what="participant" id={selection.id} />,
            );
        case "conversation":
            return there(
                getIn(doc, ["conversations", selection.id]),
                <ConversationFields {...props} id={selection.id} />,
                <Missing what="conversation" id={selection.id} />,
            );
        case "transition":
            return there(
                transitionsAt(doc, selection.conversation)[selection.index],
                <TransitionFields {...props} conversation={selection.conversation} index={selection.index} />,
                <Missing
                    what="transition"
                    id={`${selection.conversation} #${String(selection.index + 1)}`}
                />,
            );
        case "model":
            return there(
                getIn(doc, ["models", selection.id]),
                <ModelFields {...props} id={selection.id} />,
                <Missing what="model" id={selection.id} />,
            );
        case "tool":
            return there(
                getIn(doc, ["tools", selection.id]),
                <ToolFields {...props} id={selection.id} />,
                <Missing what="tool" id={selection.id} />,
            );
    }
}

/** ``fields`` when what is selected is an object in the document, else ``missing``. */
function there(value: JsonValue | undefined, fields: ReactElement, missing: ReactElement): ReactElement {
    return isObject(value) ? fields : missing;
}

/** A string at ``path``, or undefined when what is there is not one. */
function text(doc: JsonObject, path: Path): string | undefined {
    const value = getIn(doc, path);
    return typeof value === "string" ? value : undefined;
}

function number(doc: JsonObject, path: Path): number | undefined {
    const value = getIn(doc, path);
    return typeof value === "number" ? value : undefined;
}

function keysOf(doc: JsonObject, path: Path): readonly string[] {
    const value = getIn(doc, path);
    return isObject(value) ? Object.keys(value) : [];
}

function Missing({ what, id }: { readonly what: string; readonly id: Id }): ReactElement {
    return (
        <p className="wz-inspector-empty">
            There is no {what} <code>{id}</code> in the flow now.
        </p>
    );
}

function ParticipantFields({
    doc,
    flow,
    put,
    settle,
    settleWith,
    select,
    change,
    selection,
    id,
    pickedIn,
}: InspectorProps & {
    readonly id: Id;
    /** The conversation it was picked in on the canvas, if it was. */
    readonly pickedIn: Id | undefined;
}): ReactElement {
    const at = (field: string): Path => ["participants", id, field];
    const kind = text(doc, at("kind"));
    const common = { put, settle };
    const offers = flow === undefined ? [] : expressionsFor(flow, id);
    const conversationWords = wordsFor(doc, "conversations");
    const conversations = keysOf(doc, ["conversations"]).filter(cid => {
        const members = getIn(doc, ["conversations", cid, "participants"]);
        return Array.isArray(members) && (members as readonly JsonValue[]).includes(id);
    });
    return (
        <>
            <h3 className="wz-inspector-head">
                <Portrait doc={doc} id={id} />
                {wordsFor(doc, "participants")(id)}
                <span className="wz-chip">{kind ?? "participant"}</span>
            </h3>
            <SaidOf path={["participants", id]} />
            <ParticipantAvatar doc={doc} id={id} {...common} />
            <TextField
                put={put}
                settle={() => {
                    settleWith({
                        at: at("name"),
                        change: (before, now) => {
                            const made = followName(before, now, "participants", id);
                            return made === undefined || pickedIn === undefined
                                ? made
                                : { ...made, selection: { ...made.selection, conversation: pickedIn } };
                        },
                    });
                }}
                label="Name"
                path={at("name")}
                value={text(doc, at("name"))}
                required
            />
            <TextField
                {...common}
                label="Description"
                path={at("description")}
                value={text(doc, at("description"))}
                lines={2}
            />
            <KindFields kind={kind} doc={doc} offers={offers} id={id} {...common} />
            {kind === "llm" ? <ToolsField doc={doc} id={id} select={select} {...common} /> : null}
            {kind === "llm" || kind === "human" ? (
                <Handing doc={doc} id={id} select={select} {...common} />
            ) : null}
            <TextField
                {...common}
                label="Keeps its answer as"
                path={at("writes")}
                value={text(doc, at("writes"))}
                hint="A name its last answer is kept under, for later turns to read as {context.name}. Empty: not kept."
            />
            <Members
                label="Takes part in"
                ids={conversations}
                others={keysOf(doc, ["conversations"]).filter(cid => !conversations.includes(cid))}
                adding="Add to conversation"
                note={cid => roleIn(doc, id, cid)}
                words={conversationWords}
                pick={cid => {
                    select({ kind: "conversation", id: cid });
                }}
                add={cid => {
                    change(d => ({ doc: join(d, id, cid), selection }));
                }}
                remove={cid => {
                    change(d => ({ doc: leave(d, id, cid), selection }));
                }}
            />
            <LeavingFields doc={doc} id={id} select={select} />
            <div className="wz-actions">
                <button
                    type="button"
                    className="wz-library-add"
                    title="A copy with the same prompt, description and settings, selected to edit."
                    onClick={() => {
                        change(d => duplicateParticipant(d, id, pickedIn));
                    }}
                >
                    {pickedIn === undefined ? "Duplicate" : `Duplicate into ${conversationWords(pickedIn)}`}
                </button>
            </div>
            <AdvancedId doc={doc} section="participants" id={id} change={change} pickedIn={pickedIn} />
            <Delete
                what="participant"
                drop={() => {
                    change(d => deleteParticipant(d, id));
                }}
            />
        </>
    );
}

/**
 * Its handoffs and finish; for an llm with a structured reply, which may do neither,
 * why not (unless it has them already, for the problem list to point at).
 */
function Handing(props: AbilitiesProps): ReactElement {
    const { doc, id } = props;
    const at: Path = ["participants", id];
    const structured = getIn(doc, [...at, "response_schema"]) !== undefined;
    if (structured && getIn(doc, [...at, "handoffs"]) === undefined) {
        return (
            <p className="wz-field-hint">
                Its reply is structured, so it does not hand off or finish: route on its reply with
                transitions.
            </p>
        );
    }
    return <HandoffFields {...props} />;
}

interface KindProps {
    readonly doc: JsonObject;
    /** The template expressions its prompt can use. */
    readonly offers: readonly Expression[];
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
}

/** The fields its kind has of its own: an llm's prompt and model, a person's question… */
function KindFields({
    kind,
    ...props
}: KindProps & { readonly kind: string | undefined }): ReactElement | null {
    switch (kind) {
        case "llm":
            return <LlmFields {...props} />;
        case "human":
            return <HumanFields {...props} />;
        case "function":
            return <FunctionFields {...props} />;
        case "agent":
            return <AgentFields {...props} />;
        case undefined:
        default:
            // A kind the file does not know (or none yet): the problem list says so.
            return null;
    }
}

function LlmFields({ doc, offers, id, put, settle }: KindProps): ReactElement {
    const at = (field: string): Path => ["participants", id, field];
    const common = { put, settle };
    const prompt = getIn(doc, at("prompt"));
    const model = text(doc, at("model"));
    return (
        <>
            {Array.isArray(prompt) ? (
                <p className="wz-field-hint">
                    Its prompt is a list of parts; edit those in the file for now.
                </p>
            ) : (
                <TextField
                    {...common}
                    label="Prompt"
                    path={at("prompt")}
                    value={text(doc, at("prompt"))}
                    lines={5}
                    offers={offers}
                    required
                />
            )}
            <Select
                label="Model"
                path={at("model")}
                value={chosenModel(model)}
                options={modelOptions(doc)}
                unset={defaultModelWords(doc)}
                onChange={chosen => {
                    put(at("model"), chosen === "" ? undefined : chosen);
                    settle();
                }}
            />
            <JsonField
                label="Reply schema"
                path={at("response_schema")}
                value={getIn(doc, at("response_schema"))}
                put={put}
                settle={settle}
                placeholder='{"type": "object", "properties": {"answer": {"type": "string"}}}'
                hint="A JSON Schema its reply must match: it replies with an object, whose fields later turns and transitions read when its answer is kept. Asked again, twice at most, when it does not match. Empty: it replies in text."
            />
        </>
    );
}

function HumanFields({ doc, offers, id, put, settle }: KindProps): ReactElement {
    const at = (field: string): Path => ["participants", id, field];
    const common = { put, settle };
    return (
        <>
            <TextField
                {...common}
                label="Asks"
                path={at("prompt")}
                value={text(doc, at("prompt"))}
                lines={3}
                offers={offers}
            />
            <ListField
                label="Options"
                path={at("options")}
                values={stringsAt(doc, at("options"))}
                placeholder="a new answer"
                hint="The answers the person picks from, in order; the turns it can pass and the finish are offered after them. None: the person answers in their own words."
                onChange={next => {
                    put(at("options"), next.length === 0 ? undefined : next);
                    settle();
                }}
            />
            <NumberField
                {...common}
                label="Waits (seconds)"
                path={at("timeout_s")}
                value={number(doc, at("timeout_s"))}
                min={0}
                empty="as long as it takes"
            />
        </>
    );
}

function ConversationFields({
    doc,
    flow,
    put,
    settle,
    settleWith,
    select,
    change,
    selection,
    id,
}: InspectorProps & { readonly id: Id }): ReactElement {
    const at = (field: string): Path => ["conversations", id, field];
    const common = { put, settle };
    const members = getIn(doc, at("participants"));
    const ids = Array.isArray(members)
        ? (members as readonly JsonValue[]).filter(m => typeof m === "string")
        : [];
    return (
        <>
            <h3 className="wz-inspector-head">
                {wordsFor(doc, "conversations")(id)}
                <span className="wz-chip">conversation</span>
                {getIn(doc, ["agent", "entry"]) === id ? (
                    <span className="wz-chip" title="A run of the flow starts here.">
                        entry
                    </span>
                ) : null}
            </h3>
            <SaidOf path={["conversations", id]} />
            <TextField
                {...common}
                settle={() => {
                    settleWith({
                        at: at("name"),
                        change: (before, now) => followName(before, now, "conversations", id),
                    });
                }}
                label="Name"
                path={at("name")}
                value={text(doc, at("name"))}
                placeholder={id}
            />
            <TextField
                {...common}
                label="Description"
                path={at("description")}
                value={text(doc, at("description"))}
                lines={2}
            />
            <Members
                label="Participants, in turn order"
                path={at("participants")}
                ids={ids}
                others={keysOf(doc, ["participants"]).filter(pid => !ids.includes(pid))}
                adding="Add a participant"
                words={wordsFor(doc, "participants")}
                pick={pid => {
                    select({ kind: "participant", id: pid, conversation: id });
                }}
                add={pid => {
                    change(d => ({ doc: join(d, pid, id), selection }));
                }}
                remove={pid => {
                    change(d => ({ doc: leave(d, pid, id), selection }));
                }}
            />
            <RoutingFields
                doc={doc}
                flow={flow}
                id={id}
                put={put}
                settle={settle}
                select={select}
                change={change}
            />
            <ResultFields doc={doc} flow={flow} id={id} put={put} settle={settle} />
            <div className="wz-row">
                <NumberField
                    {...common}
                    label="Most turns"
                    path={at("max_turns")}
                    value={number(doc, at("max_turns"))}
                    min={1}
                    empty="default"
                />
                <Select
                    label="Out of turns"
                    path={at("max_turns_outcome")}
                    value={text(doc, at("max_turns_outcome")) ?? "success"}
                    options={[
                        ["success", "success"],
                        ["failure", "failure"],
                    ]}
                    onChange={outcome => {
                        put(at("max_turns_outcome"), outcome === "success" ? undefined : outcome);
                        settle();
                    }}
                />
                <NumberField
                    {...common}
                    label="Time limit (s)"
                    path={at("timeout_s")}
                    value={number(doc, at("timeout_s"))}
                    min={0}
                    empty="none"
                />
            </div>
            <AdvancedId doc={doc} section="conversations" id={id} change={change} />
            <Delete
                what="conversation"
                drop={() => {
                    change(d => deleteConversation(d, id));
                }}
            />
        </>
    );
}
