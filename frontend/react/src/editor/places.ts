/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Where a problem is, in words: its JSON pointer read step by step against the
 * document, participants and conversations by name, a transition by its id,
 * and fields by what the inspector calls them
 * (`/conversations/review/routing/transitions/0/when/of/0/participant` is
 * "Review → transition approved → when → part 1 → participant").
 */
import { own, type JsonObject, type JsonValue } from "../flow";
import { getIn, isObject, pathOf, type Path } from "./doc";
import { wordsFor } from "./names";

/** Fields whose words are not their key with `_` as a space. */
const FIELDS: Readonly<Record<string, string>> = {
    agent: "the agent",
    ui: "the layout",
    condition: "not",
    by: "chosen by",
    max_turns: "most turns",
    max_turns_outcome: "out of turns",
    max_run_turns: "most turns a run",
    timeout_s: "time limit",
    input_schema: "input schema",
    response_schema: "reply schema",
    schedule_input: "scheduled input",
    subscribes: "listens on",
    publishes: "publishes on",
    then: "then",
    to: "hands off to",
    at: "at",
    tz: "time zone",
    expr: "cron expression",
};

/** The words for one step that is a key. */
function field(key: string): string {
    return own(FIELDS, key) ?? key.replaceAll("_", " ");
}

/** The words for a place in ``doc``: "the file" for the whole of it. */
export function placeWords(doc: JsonObject, pointer: string): string {
    const path = pathOf(pointer);
    if (path.length === 0) {
        return "the file";
    }
    const [section, id] = path;
    if ((section === "participants" || section === "conversations") && typeof id === "string") {
        return [wordsFor(doc, section)(id), ...rest(doc, path, 2)].join(" → ");
    }
    if ((section === "models" || section === "tools") && typeof id === "string") {
        return [`${section === "models" ? "model" : "tool"} ${id}`, ...rest(doc, path, 2)].join(" → ");
    }
    return rest(doc, path, 0).join(" → ");
}

/** Two steps said as one: a conversation's start and default route. */
const PAIRS: Readonly<Record<string, string>> = {
    "start/speaker": "who speaks first",
    "start/message": "start message",
    "routing/default": "default route",
};

/** The words for the steps of ``path`` from ``from`` on. */
function rest(doc: JsonObject, path: Path, from: number): string[] {
    const words: string[] = [];
    for (let i = from; i < path.length; i += 1) {
        const [said, taken] = stepWords(doc, path, i);
        if (said.startsWith("part ") && path[i - 1] === "of") {
            words.pop();
        }
        words.push(said);
        i += taken - 1;
    }
    return words;
}

/** The words for the step of ``path`` at ``i``, and how many steps they say. */
function stepWords(doc: JsonObject, path: Path, i: number): [string, number] {
    const step = path[i];
    const pair = PAIRS[`${String(step)}/${String(path[i + 1])}`];
    if (pair !== undefined) {
        return [pair, 2];
    }
    const index = path[i + 2];
    if (step === "routing" && path[i + 1] === "transitions" && typeof index === "number") {
        return [transition(getIn(doc, path.slice(0, i + 3)), index), 3];
    }
    if (typeof step === "number") {
        return [
            path[i - 1] === "of" ? `part ${String(step + 1)}` : item(getIn(doc, path.slice(0, i + 1)), step),
            1,
        ];
    }
    return [field(String(step)), 1];
}

/** A transition by its id, or its place when it has none. */
function transition(value: JsonValue | undefined, index: number): string {
    const id = isObject(value) ? value["id"] : undefined;
    return typeof id === "string" && id !== "" ? `transition ${id}` : `transition ${String(index + 1)}`;
}

/** An item of a list: a short text in it as it is written (an id), else its place. */
function item(value: JsonValue | undefined, index: number): string {
    return typeof value === "string" && value.length <= 40 && !value.includes("\n")
        ? value
        : `#${String(index + 1)}`;
}
