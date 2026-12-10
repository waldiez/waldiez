/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The fields of the participants that call out rather than talk to a model
 * or a person: a function participant calls one of the flow's tools with its
 * arguments (each string in them a template), an agent participant asks a
 * wactorz actor with the last turn's text.
 */
import type { ReactElement } from "react";

import type { Id, JsonObject } from "../flow";
import { getIn, isObject, type Path } from "./doc";
import { NumberField, Select, TextField, type Put } from "./fields";
import { JsonField } from "./values";

export interface CallingProps {
    readonly doc: JsonObject;
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
}

const at = (id: Id, field: string): Path => ["participants", id, field];

function textAt(doc: JsonObject, path: Path): string | undefined {
    const value = getIn(doc, path);
    return typeof value === "string" ? value : undefined;
}

/** The flow's tools to pick from: each by its id, and its kind. */
function toolChoices(doc: JsonObject): (readonly [string, string])[] {
    const tools = getIn(doc, ["tools"]);
    return Object.entries(isObject(tools) ? tools : {}).map(([tool, value]) => {
        const kind = getIn(value, ["kind"]);
        return [tool, typeof kind === "string" ? `${tool} · ${kind}` : tool] as const;
    });
}

/** A function participant: the tool it calls, and what it calls it with. */
export function FunctionFields({ doc, id, put, settle }: CallingProps): ReactElement {
    const tool = textAt(doc, at(id, "tool"));
    return (
        <>
            <Select
                label="Calls"
                path={at(id, "tool")}
                value={tool}
                options={toolChoices(doc)}
                onChange={chosen => {
                    put(at(id, "tool"), chosen);
                    settle();
                }}
            />
            <JsonField
                label="With"
                path={at(id, "args")}
                value={getIn(doc, at(id, "args"))}
                put={put}
                settle={settle}
                placeholder='{"text": "{last.text}"}'
                hint={`The tool's arguments, an object; every string in it is a template ({last.text}, {input.…}, {context.…}). Empty: {"text": "{last.text}"}, the last turn's text.`}
            />
        </>
    );
}

/** An agent participant: the wactorz actor it asks, and how long it waits for the answer. */
export function AgentFields({ doc, id, put, settle }: CallingProps): ReactElement {
    const timeout = getIn(doc, at(id, "timeout_s"));
    return (
        <>
            <TextField
                put={put}
                settle={settle}
                label="Asks the actor"
                path={at(id, "actor")}
                value={textAt(doc, at(id, "actor"))}
                hint="A wactorz actor's name, sent the last turn's text; its answer is the turn. The flow runner may allow only some, and never wactorz's own."
                required
            />
            <NumberField
                put={put}
                settle={settle}
                label="Waits (seconds)"
                path={at(id, "timeout_s")}
                value={typeof timeout === "number" ? timeout : undefined}
                min={0}
                empty="wactorz's own wait"
            />
        </>
    );
}
