/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a conversation yields: its last turn (also what no `result` means, so
 * one choice, kept unset), a participant's last turn, or a summary by a model.
 * Switching to a participant names the one who starts it, so the result is
 * whole at once; a summary starts with the default model and prompt.
 */
import type { ReactElement } from "react";

import { expressionsIn, type Flow, type Id, type JsonObject, type JsonValue } from "../flow";
import { getIn, isObject, type Path } from "./doc";
import { Select, TextField, type Put } from "./fields";
import { chosenModel, defaultModelWords, modelOptions } from "./models";
import { choicesOf, wordsFor } from "./names";

/** What a summary is asked for when its prompt is empty (the native runtime's `DEFAULT_SUMMARY_PROMPT`). */
export const DEFAULT_SUMMARY_PROMPT =
    "Summarize the conversation above: what was decided, and what is left open.";

export interface ResultProps {
    readonly doc: JsonObject;
    readonly flow: Flow | undefined;
    /** The conversation's id. */
    readonly id: Id;
    readonly put: Put;
    readonly settle: () => void;
}

const SOURCES: readonly (readonly [string, string])[] = [
    ["participant", "a participant's last turn"],
    ["summary", "a summary by a model"],
];

function textAt(doc: JsonObject, path: Path): string | undefined {
    const value = getIn(doc, path);
    return typeof value === "string" ? value : undefined;
}

/** Its participants, in turn order. */
function membersOf(doc: JsonObject, id: Id): readonly Id[] {
    const members = getIn(doc, ["conversations", id, "participants"]);
    return Array.isArray(members)
        ? (members as readonly JsonValue[]).filter((m): m is string => typeof m === "string")
        : [];
}

export function ResultFields({ doc, flow, id, put, settle }: ResultProps): ReactElement {
    const at: Path = ["conversations", id, "result"];
    const result = getIn(doc, at);
    const source = isObject(result) ? result["from"] : undefined;
    const members = membersOf(doc, id);
    const switchTo = (chosen: string): void => {
        if (chosen === "participant") {
            const first = textAt(doc, ["conversations", id, "start", "speaker"]) ?? members[0];
            put(at, { from: "participant", ...(first === undefined ? {} : { participant: first }) });
        } else {
            put(at, chosen === "summary" ? { from: "summary", summary: {} } : undefined);
        }
        settle();
    };
    return (
        <>
            <Select
                label="Result"
                value={source === "last" || typeof source !== "string" ? undefined : source}
                options={SOURCES}
                unset="its last turn"
                onChange={switchTo}
            />
            {source === "participant" ? (
                <Select
                    label="Whose last turn"
                    path={[...at, "participant"]}
                    value={textAt(doc, [...at, "participant"])}
                    options={choicesOf(members, wordsFor(doc, "participants"))}
                    onChange={chosen => {
                        put([...at, "participant"], chosen);
                        settle();
                    }}
                />
            ) : null}
            {source === "summary" ? (
                <>
                    <Select
                        label="Summary by"
                        path={[...at, "summary", "model"]}
                        value={chosenModel(textAt(doc, [...at, "summary", "model"]))}
                        options={modelOptions(doc)}
                        unset={defaultModelWords(doc)}
                        onChange={chosen => {
                            put([...at, "summary", "model"], chosen === "" ? undefined : chosen);
                            settle();
                        }}
                    />
                    <TextField
                        label="Summary prompt"
                        path={[...at, "summary", "prompt"]}
                        value={textAt(doc, [...at, "summary", "prompt"])}
                        put={put}
                        settle={settle}
                        lines={3}
                        placeholder={DEFAULT_SUMMARY_PROMPT}
                        offers={flow === undefined ? [] : expressionsIn(flow, id, true)}
                    />
                </>
            ) : null}
        </>
    );
}
