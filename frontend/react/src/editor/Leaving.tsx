/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A participant's routing, as its inspector shows it: the transitions that
 * leave from it, in every conversation it is in, each a line that opens it
 * ("approved p10 · in Review: ends: approved, when says “APPROVED”").
 *
 * A transition leaves from a participant by the canvas's rule (`split` in
 * `canvas/graph.ts`), read here from the document as it is now: its `when` is
 * a `from` naming it, an `any` of `from`s one of which does, or an `all` with
 * one such part, the other parts being when it holds.
 */
import type { ReactElement } from "react";

import type { Id, JsonObject, JsonValue } from "../flow";
import { getIn, isObject } from "./doc";
import { wordsFor } from "./names";
import { fieldOf, kindOf, sayCondition, sayTarget, triedOrder } from "./routing";
import type { Selection } from "./selection";

/** A transition that leaves from a participant, and what its line says. */
export interface Leaving {
    readonly conversation: Id;
    /** Its place in the conversation's transitions. */
    readonly index: number;
    readonly id: string;
    readonly priority: number;
    /** Where it goes, then when it holds beyond who spoke: "ends: approved, when says “APPROVED”". */
    readonly says: string;
}

/** The participants a condition is "after": a `from`, or an `any` made only of `from`s. */
function sourcesOf(condition: JsonValue | undefined): readonly JsonValue[] | undefined {
    if (kindOf(condition) === "from") {
        return [fieldOf(condition, "participant") ?? null];
    }
    const of = kindOf(condition) === "any" ? fieldOf(condition, "of") : undefined;
    const parts = Array.isArray(of) ? (of as readonly JsonValue[]) : [];
    return parts.length > 0 && parts.every(part => kindOf(part) === "from")
        ? parts.map(part => fieldOf(part, "participant") ?? null)
        : undefined;
}

/** Whether ``when`` is after ``id``, and the rest of it when it is: undefined when it is not. */
function after(when: JsonValue | undefined, id: Id): readonly JsonValue[] | undefined {
    if (sourcesOf(when)?.includes(id) === true) {
        return [];
    }
    const of = kindOf(when) === "all" ? fieldOf(when, "of") : undefined;
    const parts = Array.isArray(of) ? (of as readonly JsonValue[]) : [];
    const index = parts.findIndex(part => sourcesOf(part) !== undefined);
    return index !== -1 && sourcesOf(parts[index])?.includes(id) === true
        ? parts.filter((_, i) => i !== index)
        : undefined;
}

/** The transitions of ``doc`` that leave from ``id``, by conversation, each in the order they are tried. */
export function leavingFrom(doc: JsonObject, id: Id): Leaving[] {
    const conversations = getIn(doc, ["conversations"]);
    return Object.keys(isObject(conversations) ? conversations : {}).flatMap(cid => {
        const list = getIn(doc, ["conversations", cid, "routing", "transitions"]);
        const transitions = Array.isArray(list) ? (list as readonly JsonValue[]) : [];
        return triedOrder(transitions).flatMap((index): Leaving[] => {
            const transition = transitions[index];
            const rest = after(fieldOf(transition, "when"), id);
            if (rest === undefined) {
                return [];
            }
            const name = fieldOf(transition, "id");
            const priority = fieldOf(transition, "priority");
            const target = sayTarget(fieldOf(transition, "then"));
            const when = rest.map(sayCondition).join(" and ");
            return [
                {
                    conversation: cid,
                    index,
                    id: typeof name === "string" && name !== "" ? name : "(no id)",
                    priority: typeof priority === "number" ? priority : 0,
                    says: when === "" ? target : `${target}, when ${when}`,
                },
            ];
        });
    });
}

export interface LeavingProps {
    readonly doc: JsonObject;
    readonly id: Id;
    readonly select: (selection: Selection) => void;
}

/** "Routing from <name>": the transitions that leave from a participant, each opening it. */
export function LeavingFields({ doc, id, select }: LeavingProps): ReactElement {
    const leaving = leavingFrom(doc, id);
    const conversations = wordsFor(doc, "conversations");
    return (
        <div className="wz-field">
            <span className="wz-field-label">Routing from {wordsFor(doc, "participants")(id)}</span>
            {leaving.length === 0 ? (
                <p className="wz-field-hint">
                    No transition leaves from it: what follows its turns is its conversations&apos; own.
                </p>
            ) : (
                <ol className="wz-transitions">
                    {leaving.map(({ conversation, index, id: name, priority, says }) => (
                        <li key={`${conversation}\t${String(index)}`}>
                            <button
                                type="button"
                                className="wz-transition-row"
                                aria-label={`Transition ${name} in ${conversations(conversation)}`}
                                onClick={() => {
                                    select({ kind: "transition", conversation, index });
                                }}
                            >
                                <span className="wz-transition-id">
                                    {name}
                                    {priority === 0 ? null : <span className="wz-chip">p{priority}</span>}
                                    <span className="wz-transition-in">in {conversations(conversation)}</span>
                                </span>
                                <span className="wz-transition-says">{says}</span>
                            </button>
                        </li>
                    ))}
                </ol>
            )}
        </div>
    );
}
