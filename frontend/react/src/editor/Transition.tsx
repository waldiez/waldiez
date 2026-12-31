/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * One transition of a conversation, on its own: its id and priority, when it
 * holds, where it goes, and the context values it sets. Opened from its row in the conversation, from its
 * edge on the canvas, or from a problem in it.
 */
import type { ReactElement } from "react";

import type { Flow, Id, JsonObject } from "../flow";
import type { Changed } from "./changes";
import { ConditionEditor } from "./Condition";
import { getIn, setIn, type Path } from "./doc";
import { NumberField, TextField, type Put } from "./fields";
import { SaidOf } from "./marks";
import { wordsFor } from "./names";
import { placesFollow } from "./rename";
import { fieldOf } from "./routes";
import { scopeOf, transitionsAt } from "./Routing";
import type { Selection } from "./selection";
import type { Follow } from "./store";
import { TargetEditor } from "./Target";
import { JsonField } from "./values";

export interface TransitionProps {
    readonly doc: JsonObject;
    readonly flow: Flow | undefined;
    readonly conversation: Id;
    readonly index: number;
    readonly put: Put;
    readonly settle: () => void;
    readonly settleWith: (follow: Follow) => void;
    readonly select: (selection: Selection) => void;
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

export function TransitionFields(props: TransitionProps): ReactElement {
    const { doc, flow, conversation, index, put, settle, settleWith, select, change } = props;
    const value = transitionsAt(doc, conversation)[index];
    const path: Path = ["conversations", conversation, "routing", "transitions", index];
    const id = fieldOf(value, "id");
    const priority = fieldOf(value, "priority");
    const common = { put, settle, scope: scopeOf(doc, conversation, flow) };
    return (
        <section aria-label={`Transition ${typeof id === "string" ? id : ""}`}>
            <h3 className="wz-inspector-head">
                Transition <code>{typeof id === "string" ? id : ""}</code>
            </h3>
            <SaidOf path={path} />
            <p className="wz-inspector-where">
                in{" "}
                <button
                    type="button"
                    className="wz-link"
                    onClick={() => {
                        select({ kind: "conversation", id: conversation });
                    }}
                >
                    {wordsFor(doc, "conversations")(conversation)}
                </button>
            </p>
            <div className="wz-row">
                <TextField
                    label="Id"
                    path={[...path, "id"]}
                    value={typeof id === "string" ? id : undefined}
                    put={put}
                    settle={() => {
                        settleWith({
                            at: [...path, "id"],
                            change: (before, now) => {
                                const [was, is] = [before, now].map(d => getIn(d, [...path, "id"]));
                                return typeof was === "string" && typeof is === "string" && was !== is
                                    ? {
                                          doc: placesFollow(now, conversation, was, is),
                                          selection: { kind: "transition", conversation, index },
                                      }
                                    : undefined;
                            },
                        });
                    }}
                    required
                />
                <NumberField
                    label="Priority"
                    path={[...path, "priority"]}
                    value={typeof priority === "number" ? priority : undefined}
                    min={-1000}
                    empty="0"
                    put={put}
                    settle={settle}
                />
            </div>
            <p className="wz-field-hint wz-field-note">
                Higher is tried first. A handoff the speaker chose comes before every transition.
            </p>
            <ConditionEditor
                {...common}
                value={fieldOf(value, "when")}
                path={[...path, "when"]}
                label="When"
            />
            <TargetEditor {...common} value={fieldOf(value, "then")} path={[...path, "then"]} label="Then" />
            <JsonField
                label="Sets"
                path={[...path, "set"]}
                value={fieldOf(value, "set")}
                put={put}
                settle={settle}
                placeholder='{"status": "{last.text}"}'
                hint="Context values written when it is taken, before Then: a name each, its value (a string is a template). Later turns read them as {context.name}. Empty: nothing is set."
            />
            <div className="wz-field wz-delete">
                <button
                    type="button"
                    title="Undo brings it back."
                    onClick={() => {
                        change(d => ({
                            doc: setIn(d, path, undefined),
                            selection: { kind: "conversation", id: conversation },
                        }));
                    }}
                >
                    Delete transition
                </button>
            </div>
        </section>
    );
}
