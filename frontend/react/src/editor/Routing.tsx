/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A conversation's routing, edited: who starts and with what, its transitions
 * (tried highest priority first), and what happens when none holds.
 */
import type { ReactElement } from "react";

import type { Id, JsonObject, JsonValue } from "../flow";
import { ConditionEditor } from "./Condition";
import { getIn, isObject, type Path } from "./doc";
import { NumberField, Select, TextField, type Put } from "./fields";
import { fieldOf, newTransition, type Scope } from "./routing";
import { TargetEditor } from "./Target";

export interface RoutingProps {
    readonly doc: JsonObject;
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
}

function idsAt(doc: JsonObject, path: Path): Id[] {
    const value = getIn(doc, path);
    if (Array.isArray(value)) {
        return (value as readonly JsonValue[]).filter((v): v is string => typeof v === "string");
    }
    return isObject(value) ? Object.keys(value) : [];
}

/** What this conversation's routing can name. */
export function scopeOf(doc: JsonObject, id: Id): Scope {
    return {
        members: idsAt(doc, ["conversations", id, "participants"]),
        tools: idsAt(doc, ["tools"]),
        models: idsAt(doc, ["models"]),
        conversations: idsAt(doc, ["conversations"]).filter(cid => cid !== id),
    };
}

export function RoutingFields({ doc, id, put, settle }: RoutingProps): ReactElement {
    const scope = scopeOf(doc, id);
    const conv: Path = ["conversations", id];
    const speaker = getIn(doc, [...conv, "start", "speaker"]);
    const message = getIn(doc, [...conv, "start", "message"]);
    const routing: Path = [...conv, "routing"];
    const list = getIn(doc, [...routing, "transitions"]);
    const transitions = Array.isArray(list) ? (list as readonly JsonValue[]) : [];
    const common = { put, settle, scope };
    return (
        <>
            <h4 className="wz-inspector-sub">Start</h4>
            <Select
                label="Who speaks first"
                value={typeof speaker === "string" ? speaker : undefined}
                options={scope.members.map(m => [m, m] as const)}
                onChange={pid => {
                    put([...conv, "start", "speaker"], pid);
                    settle();
                }}
            />
            <TextField
                label="To the message"
                path={[...conv, "start", "message"]}
                value={typeof message === "string" ? message : undefined}
                put={put}
                settle={settle}
                lines={2}
                required
            />
            <h4 className="wz-inspector-sub">After each turn</h4>
            <p className="wz-field-hint">
                The transitions are tried highest priority first; the first that holds decides.
            </p>
            {transitions.map((transition, i) => (
                <TransitionCard
                    // A transition's id may be mid-edit; its place is what it is while it is.
                    // eslint-disable-next-line @eslint-react/no-array-index-key
                    key={i}
                    {...common}
                    value={transition}
                    path={[...routing, "transitions", i]}
                />
            ))}
            <button
                type="button"
                className="wz-library-add"
                onClick={() => {
                    const ids = transitions
                        .map(t => fieldOf(t, "id"))
                        .filter((t): t is string => typeof t === "string");
                    put([...routing, "transitions"], [...transitions, newTransition(ids)]);
                    settle();
                }}
            >
                + Transition
            </button>
            <TargetEditor
                {...common}
                value={getIn(doc, [...routing, "default"])}
                path={[...routing, "default"]}
                label="Otherwise"
                unset="not set: the conversation ends (no route)"
            />
        </>
    );
}

function TransitionCard({
    value,
    path,
    put,
    settle,
    scope,
}: {
    readonly value: JsonValue;
    readonly path: Path;
    readonly put: Put;
    readonly settle: () => void;
    readonly scope: Scope;
}): ReactElement {
    const id = fieldOf(value, "id");
    const priority = fieldOf(value, "priority");
    const set = fieldOf(value, "set");
    const common = { put, settle, scope };
    return (
        <section className="wz-transition" aria-label={`Transition ${typeof id === "string" ? id : ""}`}>
            <TextField
                label="Transition id"
                path={[...path, "id"]}
                value={typeof id === "string" ? id : undefined}
                put={put}
                settle={settle}
                required
            />
            <NumberField
                label="Priority"
                path={[...path, "priority"]}
                value={typeof priority === "number" ? priority : undefined}
                min={-1000}
                hint="Higher is tried first. Empty: 0."
                put={put}
                settle={settle}
            />
            <ConditionEditor
                {...common}
                value={fieldOf(value, "when")}
                path={[...path, "when"]}
                label="When"
            />
            <TargetEditor {...common} value={fieldOf(value, "then")} path={[...path, "then"]} label="Then" />
            {set === undefined ? null : (
                <p className="wz-field-hint">
                    Sets: <code>{JSON.stringify(set)}</code> (edited in the file for now).
                </p>
            )}
            <button
                type="button"
                className="wz-place wz-remove"
                onClick={() => {
                    put(path, undefined);
                    settle();
                }}
            >
                Delete transition
            </button>
        </section>
    );
}
