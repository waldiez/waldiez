/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The flow (its name, description and tags), and the wactorz agent it runs as (`agent`): its name and look,
 * how many runs at once and how long, which conversations a run goes through,
 * the topics it listens and answers on, when it runs by itself, the shape of
 * what comes in and goes out, and what it needs from the machine.
 */
import type { ReactElement } from "react";

import type { Id, JsonObject } from "../flow";
import { startWith, type Changed } from "./changes";
import { getIn, isObject, stringsAt, type Path } from "./doc";
import { NumberField, Select, TextField, type Put } from "./fields";
import { AgentAvatar, AgentPortrait } from "./Look";
import { SaidOf } from "./marks";
import { Members, moved } from "./Members";
import { choicesOf, wordsFor } from "./names";
import { ScheduleFields } from "./Schedule";
import type { Selection } from "./selection";
import { JsonField, ListField } from "./values";

export interface FlowFieldsProps {
    readonly doc: JsonObject;
    readonly put: Put;
    readonly settle: () => void;
    readonly select: (selection: Selection) => void;
    /** Makes a change larger than one field, one step to undo. */
    readonly change: (change: (doc: JsonObject) => Changed) => void;
}

/** The engines a flow may name besides the native one, each as it is shown (`waldiez.engine.engines`). */
const ENGINES = [
    ["ag2", "AG2"],
    ["langgraph", "LangGraph"],
] as const;

function text(doc: JsonObject, path: Path): string | undefined {
    const value = getIn(doc, path);
    return typeof value === "string" ? value : undefined;
}

function number(doc: JsonObject, path: Path): number | undefined {
    const value = getIn(doc, path);
    return typeof value === "number" ? value : undefined;
}

/** The strings at ``path``: a list's, or one string as a list of one. */
function strings(doc: JsonObject, path: Path): readonly string[] {
    const value = getIn(doc, path);
    return typeof value === "string" ? [value] : stringsAt(doc, path);
}

export function FlowFields({ doc, put, settle, select, change }: FlowFieldsProps): ReactElement {
    const common = { put, settle };
    return (
        <>
            <h3 className="wz-inspector-head">Flow</h3>
            <SaidOf path={[]} />
            <TextField {...common} label="Name" path={["name"]} value={text(doc, ["name"])} required />
            <TextField
                {...common}
                label="Description"
                path={["description"]}
                value={text(doc, ["description"])}
                lines={2}
            />
            <ListField
                label="Tags"
                path={["tags"]}
                values={stringsAt(doc, ["tags"])}
                placeholder="example"
                hint="Words to find the flow by."
                onChange={next => {
                    put(["tags"], next.length === 0 ? undefined : next);
                    settle();
                }}
            />
            <Select
                label="Engine"
                path={["engine"]}
                value={text(doc, ["engine"])}
                options={ENGINES}
                unset="wactorz (native)"
                onChange={chosen => {
                    put(["engine"], chosen === "" ? undefined : chosen);
                    settle();
                }}
            />
            <h4 className="wz-inspector-sub wz-inspector-head">
                <AgentPortrait doc={doc} />
                On wactorz
            </h4>
            <SaidOf path={["agent"]} />
            <AgentAvatar doc={doc} {...common} />
            <TextField
                {...common}
                label="Agent name"
                path={["agent", "name"]}
                value={text(doc, ["agent", "name"])}
                hint="The wactorz actor the flow runs as."
                required
            />
            <TextField
                {...common}
                label="What it does"
                path={["agent", "description"]}
                value={text(doc, ["agent", "description"])}
                placeholder="the flow's description"
                lines={2}
            />
            <div className="wz-row">
                <NumberField
                    {...common}
                    label="Runs at once"
                    path={["agent", "concurrency"]}
                    value={number(doc, ["agent", "concurrency"])}
                    min={1}
                    empty="1"
                />
                <NumberField
                    {...common}
                    label="Most turns in a run"
                    path={["agent", "max_run_turns"]}
                    value={number(doc, ["agent", "max_run_turns"])}
                    min={1}
                    empty="no cap"
                />
            </div>
            <Sequence doc={doc} put={put} settle={settle} select={select} change={change} />
            <h4 className="wz-inspector-sub">Topics</h4>
            <ListField
                label="Listens on"
                path={["agent", "subscribes"]}
                values={strings(doc, ["agent", "subscribes"])}
                placeholder="tickets/new"
                hint="A run for each message on these, the message its input. It also runs when asked by name."
                onChange={next => {
                    put(["agent", "subscribes"], next.length <= 1 ? next[0] : next);
                    settle();
                }}
            />
            <TextField
                {...common}
                label="Answers on"
                path={["agent", "publishes"]}
                value={text(doc, ["agent", "publishes"])}
                placeholder="none: the output only answers who asked"
            />
            <h4 className="wz-inspector-sub">Schedule</h4>
            <SaidOf path={["agent", "schedule"]} />
            <ScheduleFields doc={doc} {...common} />
            <h4 className="wz-inspector-sub">Input and output</h4>
            <JsonField
                {...common}
                label="Input schema"
                path={["agent", "input_schema"]}
                value={getIn(doc, ["agent", "input_schema"])}
                placeholder='{"type": "object", "properties": {"text": {"type": "string"}}}'
                hint="A run's input is checked against it; its fields are {input.<field>}."
            />
            <JsonField
                {...common}
                label="Output"
                path={["agent", "output"]}
                value={getIn(doc, ["agent", "output"])}
                placeholder='{"result": "{result}"}'
                hint="A template: its strings can use {result}, {results.<conversation>} and {input}."
            />
            <JsonField
                {...common}
                label="Output schema"
                path={["agent", "output_schema"]}
                value={getIn(doc, ["agent", "output_schema"])}
                placeholder='{"type": "object"}'
            />
            <h4 className="wz-inspector-sub">Needs</h4>
            <ListField
                label="Python packages"
                path={["agent", "requires", "packages"]}
                values={strings(doc, ["agent", "requires", "packages"])}
                placeholder="httpx>=0.28"
                hint="Installed with an export; the flow runner only checks they import."
                onChange={next => {
                    put(["agent", "requires", "packages"], next.length === 0 ? undefined : next);
                    settle();
                }}
            />
            <NumberField
                {...common}
                label="Memory (MB)"
                path={["agent", "requires", "ram_mb"]}
                value={number(doc, ["agent", "requires", "ram_mb"])}
                min={1}
                empty="any"
            />
        </>
    );
}

/** Which conversation a run starts with, and those run after it, in order. */
function Sequence({ doc, put, settle, select, change }: FlowFieldsProps): ReactElement {
    const conversations = getIn(doc, ["conversations"]);
    const all: readonly Id[] = isObject(conversations) ? Object.keys(conversations) : [];
    const entry = text(doc, ["agent", "entry"]);
    const then = strings(doc, ["agent", "then"]);
    const words = wordsFor(doc, "conversations");
    const putThen = (next: readonly Id[]): void => {
        put(["agent", "then"], next.length === 0 ? undefined : next);
    };
    return (
        <>
            <h4 className="wz-inspector-sub">What a run goes through</h4>
            <Select
                label="Starts with"
                path={["agent", "entry"]}
                value={entry}
                options={choicesOf(all, words)}
                onChange={chosen => {
                    // One step to undo: out of `then`, and given the run's input (`startWith`).
                    change(now => startWith(now, chosen));
                }}
            />
            <Members
                label="Then, in order"
                path={["agent", "then"]}
                ids={then}
                others={all.filter(cid => cid !== entry && !then.includes(cid))}
                adding="Run after them"
                words={words}
                pick={cid => {
                    select({ kind: "conversation", id: cid });
                }}
                add={cid => {
                    putThen([...then, cid]);
                    settle();
                }}
                remove={(_cid, index) => {
                    putThen(then.filter((_, i) => i !== index));
                    settle();
                }}
                move={(from, to) => {
                    putThen(moved(then, from, to));
                    settle();
                }}
            />
        </>
    );
}
