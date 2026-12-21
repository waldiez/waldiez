/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A conversation's routing, as its inspector shows it: who starts and with
 * what, and the context it starts with; its transitions, a row each in the order they are tried, each opened
 * on its own to edit (as picking its edge on the canvas does); and what
 * happens when none holds.
 */
import type { ReactElement } from "react";

import { expressionsIn, type Flow, type Id, type JsonObject, type JsonValue } from "../flow";
import type { Changed } from "./changes";
import { getIn, isObject, setIn, type Path } from "./doc";
import { Select, TextField, type Put } from "./fields";
import { choicesOf, wordsFor } from "./names";
import { fieldOf, newTransition, sayCondition, sayTarget, triedOrder, type Scope } from "./routes";
import type { Selection } from "./selection";
import { TargetEditor } from "./Target";
import { JsonField } from "./values";

export interface RoutingProps {
    readonly doc: JsonObject;
    /** The last document that was a flow: what the offered template expressions are read from. */
    readonly flow: Flow | undefined;
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
    readonly select: (selection: Selection) => void;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

function idsAt(doc: JsonObject, path: Path): Id[] {
    const value = getIn(doc, path);
    if (Array.isArray(value)) {
        return (value as readonly JsonValue[]).filter((v): v is string => typeof v === "string");
    }
    return isObject(value) ? Object.keys(value) : [];
}

/** What conversation ``id``'s routing can name, and the expressions its texts can use after a turn. */
export function scopeOf(doc: JsonObject, id: Id, flow?: Flow): Scope {
    return {
        members: idsAt(doc, ["conversations", id, "participants"]),
        tools: idsAt(doc, ["tools"]),
        models: idsAt(doc, ["models"]),
        conversations: idsAt(doc, ["conversations"]).filter(cid => cid !== id),
        offers: flow === undefined ? [] : expressionsIn(flow, id, true),
        words: { participant: wordsFor(doc, "participants"), conversation: wordsFor(doc, "conversations") },
    };
}

/** The transitions of conversation ``id``, as the document has them. */
export function transitionsAt(doc: JsonObject, id: Id): readonly JsonValue[] {
    const list = getIn(doc, ["conversations", id, "routing", "transitions"]);
    return Array.isArray(list) ? (list as readonly JsonValue[]) : [];
}

export function RoutingFields({ doc, flow, id, put, settle, select, change }: RoutingProps): ReactElement {
    const scope = scopeOf(doc, id, flow);
    const conv: Path = ["conversations", id];
    const speaker = getIn(doc, [...conv, "start", "speaker"]);
    const message = getIn(doc, [...conv, "start", "message"]);
    const transitions = transitionsAt(doc, id);
    const routing: Path = [...conv, "routing"];
    return (
        <>
            <div className="wz-field">
                <div className="wz-rule-row">
                    <span className="wz-field-label">Start:</span>
                    <Select
                        label="Who speaks first"
                        path={[...conv, "start", "speaker"]}
                        value={typeof speaker === "string" ? speaker : undefined}
                        options={choicesOf(scope.members, scope.words.participant)}
                        onChange={pid => {
                            put([...conv, "start", "speaker"], pid);
                            settle();
                        }}
                    />
                    <span className="wz-rule-word">is told</span>
                </div>
                <TextField
                    label="Start message"
                    path={[...conv, "start", "message"]}
                    value={typeof message === "string" ? message : undefined}
                    put={put}
                    settle={settle}
                    lines={2}
                    offers={flow === undefined ? [] : expressionsIn(flow, id, false)}
                    required
                />
            </div>
            <JsonField
                label="Starting context"
                path={[...conv, "context"]}
                value={getIn(doc, [...conv, "context"])}
                put={put}
                settle={settle}
                placeholder='{"status": "open"}'
                hint="The context when the conversation starts: a name each, its value. Turns read them as {context.name}; a transition's Sets and a participant's Keeps change them. Empty: it starts empty."
            />
            <div className="wz-field">
                <span className="wz-field-label">After each turn, the first that holds</span>
                {transitions.length === 0 ? <p className="wz-field-hint">No transitions yet.</p> : null}
                <ol className="wz-transitions">
                    {triedOrder(transitions).map(i => (
                        <TransitionRow
                            key={i}
                            value={transitions[i]}
                            open={() => {
                                select({ kind: "transition", conversation: id, index: i });
                            }}
                        />
                    ))}
                </ol>
                <button
                    type="button"
                    className="wz-rule-add"
                    onClick={() => {
                        change(d => {
                            // From the document the change is made on, as every change is.
                            const listed = transitionsAt(d, id);
                            const ids = listed
                                .map(t => fieldOf(t, "id"))
                                .filter((t): t is string => typeof t === "string");
                            return {
                                doc: setIn(d, [...routing, "transitions"], [...listed, newTransition(ids)]),
                                selection: { kind: "transition", conversation: id, index: listed.length },
                            };
                        });
                    }}
                >
                    + transition
                </button>
            </div>
            <TargetEditor
                value={getIn(doc, [...routing, "default"])}
                path={[...routing, "default"]}
                put={put}
                settle={settle}
                scope={scope}
                label="Otherwise"
                unset="the conversation ends (no route)"
            />
        </>
    );
}

/** A transition in a line: its id and priority, when it holds, and where it goes. Opens it. */
function TransitionRow({
    value,
    open,
}: {
    readonly value: JsonValue | undefined;
    readonly open: () => void;
}): ReactElement {
    const id = fieldOf(value, "id");
    const priority = fieldOf(value, "priority");
    const name = typeof id === "string" && id !== "" ? id : "(no id)";
    return (
        <li>
            <button
                type="button"
                className="wz-transition-row"
                aria-label={`Transition ${name}`}
                onClick={open}
            >
                <span className="wz-transition-id">
                    {name}
                    {typeof priority === "number" && priority !== 0 ? (
                        <span className="wz-chip">p{priority}</span>
                    ) : null}
                </span>
                <span className="wz-transition-says">
                    {sayCondition(fieldOf(value, "when"))} → {sayTarget(fieldOf(value, "then"))}
                </span>
            </button>
        </li>
    );
}
