/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What is selected, its fields to edit: a participant, a conversation, one of
 * its transitions, the flow and its agent, or (to read, for now) a model or tool. It reads the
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
import { getIn, isObject, type Path } from "./doc";
import { NumberField, Select, TextField, type Put } from "./fields";
import { AvatarPicker, Portrait } from "./Look";
import { Members } from "./Members";
import { roleIn } from "./roles";
import { RoutingFields, transitionsAt } from "./Routing";
import type { Selection } from "./selection";
import { TransitionFields } from "./Transition";

export interface InspectorProps {
    readonly doc: JsonObject;
    /** The last document that was a flow: what the offered template expressions are read from. */
    readonly flow: Flow | undefined;
    readonly selection: Selection;
    readonly put: Put;
    readonly settle: () => void;
    readonly select: (selection: Selection) => void;
    /** Makes a change larger than one field, one step to undo. */
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

export function Inspector(props: InspectorProps): ReactElement {
    return (
        <aside className="wz-inspector" aria-label="Inspector">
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
            return isObject(getIn(doc, ["participants", selection.id])) ? (
                <ParticipantFields {...props} id={selection.id} pickedIn={selection.conversation} />
            ) : (
                <Missing what="participant" id={selection.id} />
            );
        case "conversation":
            return isObject(getIn(doc, ["conversations", selection.id])) ? (
                <ConversationFields {...props} id={selection.id} />
            ) : (
                <Missing what="conversation" id={selection.id} />
            );
        case "transition":
            return isObject(transitionsAt(doc, selection.conversation)[selection.index]) ? (
                <TransitionFields {...props} conversation={selection.conversation} index={selection.index} />
            ) : (
                <Missing what="transition" id={`${selection.conversation} #${String(selection.index + 1)}`} />
            );
        case "model":
        case "tool":
            return <LibraryEntry doc={doc} section={`${selection.kind}s`} id={selection.id} />;
    }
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

function FlowFields({ doc, put, settle }: InspectorProps): ReactElement {
    const common = { put, settle };
    return (
        <>
            <h3 className="wz-inspector-head">Flow</h3>
            <TextField {...common} label="Name" path={["name"]} value={text(doc, ["name"])} required />
            <TextField
                {...common}
                label="Description"
                path={["description"]}
                value={text(doc, ["description"])}
                lines={2}
            />
            <h4 className="wz-inspector-sub">Its agent</h4>
            <TextField
                {...common}
                label="Agent name"
                path={["agent", "name"]}
                value={text(doc, ["agent", "name"])}
                hint="The wactorz actor the flow runs as."
                required
            />
            <NumberField
                {...common}
                label="Most turns in a run"
                path={["agent", "max_run_turns"]}
                value={number(doc, ["agent", "max_run_turns"])}
                min={1}
                empty="no cap"
                hint="Every turn of every conversation counts."
            />
        </>
    );
}

function ParticipantFields({
    doc,
    flow,
    put,
    settle,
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
    const conversations = keysOf(doc, ["conversations"]).filter(cid => {
        const members = getIn(doc, ["conversations", cid, "participants"]);
        return Array.isArray(members) && (members as readonly JsonValue[]).includes(id);
    });
    return (
        <>
            <h3 className="wz-inspector-head">
                <Portrait doc={doc} id={id} />
                Participant <code>{id}</code>
                {kind === undefined ? null : <span className="wz-chip">{kind}</span>}
            </h3>
            <AvatarPicker doc={doc} id={id} {...common} />
            <TextField {...common} label="Name" path={at("name")} value={text(doc, at("name"))} required />
            <TextField
                {...common}
                label="Description"
                path={at("description")}
                value={text(doc, at("description"))}
                lines={2}
            />
            {kind === "llm" ? <LlmFields doc={doc} offers={offers} id={id} {...common} /> : null}
            {kind === "human" ? <HumanFields doc={doc} offers={offers} id={id} {...common} /> : null}
            {kind === "llm" ? <ToolsField doc={doc} id={id} select={select} {...common} /> : null}
            {kind === "llm" || kind === "human" ? (
                <Handing doc={doc} id={id} select={select} {...common} />
            ) : null}
            <TextField
                {...common}
                label="Writes"
                path={at("writes")}
                value={text(doc, at("writes"))}
                hint="The context key its turns write. Empty: none."
            />
            <Members
                label="Takes part in"
                ids={conversations}
                others={keysOf(doc, ["conversations"]).filter(cid => !conversations.includes(cid))}
                adding="Add to conversation"
                note={cid => roleIn(doc, id, cid)}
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
            <div className="wz-actions">
                <button
                    type="button"
                    className="wz-library-add"
                    title="A copy with the same prompt, description and settings, selected to edit."
                    onClick={() => {
                        change(d => duplicateParticipant(d, id, pickedIn));
                    }}
                >
                    {pickedIn === undefined ? "Duplicate" : `Duplicate into ${pickedIn}`}
                </button>
            </div>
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

function LlmFields({ doc, offers, id, put, settle }: KindProps): ReactElement {
    const at = (field: string): Path => ["participants", id, field];
    const common = { put, settle };
    const prompt = getIn(doc, at("prompt"));
    const model = text(doc, at("model"));
    const named = keysOf(doc, ["models"]).includes("default");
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
                // Unset runs the model with id `default` (`Flow.model_for`), as naming it does: one choice, kept unset.
                value={model === "default" ? undefined : model}
                options={keysOf(doc, ["models"])
                    .filter(mid => mid !== "default")
                    .map(mid => [mid, modelWords(doc, mid)] as const)}
                unset={named ? modelWords(doc, "default") : "system (what wactorz runs on)"}
                onChange={chosen => {
                    put(at("model"), chosen === "" ? undefined : chosen);
                    settle();
                }}
            />
        </>
    );
}

/** A model as the choice names it: its id, and what it is. */
function modelWords(doc: JsonObject, mid: Id): string {
    const provider = text(doc, ["models", mid, "provider"]);
    if (provider === "system") {
        return `${mid} · system (what wactorz runs on)`;
    }
    const name = text(doc, ["models", mid, "model"]);
    return name === undefined ? mid : `${mid} · ${provider ?? "?"} ${name}`;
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
                Conversation <code>{id}</code>
            </h3>
            <TextField
                {...common}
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
                ids={ids}
                others={keysOf(doc, ["participants"]).filter(pid => !ids.includes(pid))}
                adding="Add a participant"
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
            <div className="wz-row">
                <NumberField
                    {...common}
                    label="Most turns"
                    path={at("max_turns")}
                    value={number(doc, at("max_turns"))}
                    min={1}
                    empty="default"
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
            <Delete
                what="conversation"
                drop={() => {
                    change(d => deleteConversation(d, id));
                }}
            />
        </>
    );
}

/**
 * Deleting what is shown: with it go its own memberships and places; what
 * else names it is left for the problems panel (decisions.md). Undo brings it back.
 */
function Delete({ what, drop }: { readonly what: string; readonly drop: () => void }): ReactElement {
    return (
        <div className="wz-field wz-delete">
            <button
                type="button"
                title="What else names it is then listed under problems. Undo brings it back."
                onClick={drop}
            >
                Delete {what}
            </button>
        </div>
    );
}

function LibraryEntry({
    doc,
    section,
    id,
}: {
    readonly doc: JsonObject;
    readonly section: string;
    readonly id: Id;
}): ReactElement {
    const entry = getIn(doc, [section, id]);
    const what = section.slice(0, -1);
    if (entry === undefined) {
        return <Missing what={what} id={id} />;
    }
    return (
        <>
            <h3 className="wz-inspector-head">
                {what === "model" ? "Model" : "Tool"} <code>{id}</code>
            </h3>
            <p className="wz-field-hint">Edited in the file for now.</p>
            <pre className="wz-json">{JSON.stringify(entry, null, 2)}</pre>
        </>
    );
}
