/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a participant can do in its turn besides reply: the tools an llm may
 * call, and for an llm or a person, who it may hand the turn to and whether it
 * may finish the conversation. Each list is a list of ids in the flow; one
 * emptied is removed from the document, and `handoffs` with neither is too
 * (an empty object still counts as handing off, which a structured reply
 * refuses).
 */
import type { ReactElement } from "react";

import type { Id, JsonObject, JsonValue } from "../flow";
import { getIn, isObject, type Path } from "./doc";
import { Check, type Put } from "./fields";
import { Members } from "./Members";
import { wordsFor } from "./names";
import type { Selection } from "./selection";

export interface AbilitiesProps {
    readonly doc: JsonObject;
    /** The participant's id. */
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
    readonly select: (selection: Selection) => void;
}

/** The strings of the list at ``path``; anything else in it is left out. */
function idsAt(doc: JsonObject, path: Path): readonly Id[] {
    const value = getIn(doc, path);
    return Array.isArray(value)
        ? (value as readonly JsonValue[]).filter((item): item is string => typeof item === "string")
        : [];
}

function keysAt(doc: JsonObject, path: Path): readonly Id[] {
    const value = getIn(doc, path);
    return isObject(value) ? Object.keys(value) : [];
}

/** ``ids`` at ``path``, or nothing there when there are none. */
function putIds(put: Put, path: Path, ids: readonly Id[]): void {
    put(path, ids.length === 0 ? undefined : ids);
}

/** The tools an llm participant may call, each opening the tool; the flow's others to add. */
export function ToolsField({ doc, id, put, settle, select }: AbilitiesProps): ReactElement {
    const path: Path = ["participants", id, "tools"];
    const tools = idsAt(doc, path);
    return (
        <Members
            label="Tools"
            path={path}
            ids={tools}
            others={keysAt(doc, ["tools"]).filter(tid => !tools.includes(tid))}
            adding="Add a tool"
            pick={tid => {
                select({ kind: "tool", id: tid });
            }}
            add={tid => {
                putIds(put, path, [...tools, tid]);
                settle();
            }}
            remove={tid => {
                putIds(
                    put,
                    path,
                    tools.filter(t => t !== tid),
                );
                settle();
            }}
        />
    );
}

/** The conversations ``pid`` takes part in. */
function conversationsOf(doc: JsonObject, pid: Id): readonly Id[] {
    return keysAt(doc, ["conversations"]).filter(cid =>
        idsAt(doc, ["conversations", cid, "participants"]).includes(pid),
    );
}

/**
 * Who it may hand the turn to, and whether it may finish. A turn is offered only
 * the handoffs to those in its conversation, so one to a participant it shares
 * none with is said to be never offered.
 */
export function HandoffFields({ doc, id, put, settle, select }: AbilitiesProps): ReactElement {
    const at: Path = ["participants", id, "handoffs"];
    const handoffs = getIn(doc, at);
    const to = idsAt(doc, [...at, "to"]);
    const finish = isObject(handoffs) && handoffs["finish"] === true;
    const write = (nextTo: readonly Id[], nextFinish: boolean): void => {
        const next: JsonObject = {
            ...(nextTo.length === 0 ? {} : { to: nextTo }),
            ...(nextFinish ? { finish: true } : {}),
        };
        put(at, Object.keys(next).length === 0 ? undefined : next);
        settle();
    };
    const mine = conversationsOf(doc, id);
    const apart = to.filter(pid => !conversationsOf(doc, pid).some(cid => mine.includes(cid)));
    const words = wordsFor(doc, "participants");
    return (
        <>
            <Members
                label="Can pass the turn to"
                path={at}
                ids={to}
                others={keysAt(doc, ["participants"]).filter(pid => pid !== id && !to.includes(pid))}
                adding="Add one to pass to"
                words={words}
                pick={pid => {
                    select({ kind: "participant", id: pid });
                }}
                add={pid => {
                    write([...to, pid], finish);
                }}
                remove={pid => {
                    write(
                        to.filter(p => p !== pid),
                        finish,
                    );
                }}
            />
            {apart.length === 0 ? null : (
                <p className="wz-field-hint">
                    Never offered: {apart.map(pid => words(pid)).join(", ")}{" "}
                    {apart.length === 1 ? "is" : "are"} in no conversation with it.
                </p>
            )}
            <Check
                label="Can finish the conversation"
                checked={finish}
                onChange={checked => {
                    write(to, checked);
                }}
            />
        </>
    );
}
