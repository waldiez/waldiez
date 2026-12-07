/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A model or tool renamed: its id is its name, so the entry moves to the new
 * key, in the same place among the others, and every reference to it follows:
 * a participant's model, tools and tool, a summary's model, a choice by a
 * model, and a `tool_called` condition, however deep in `all`, `any`, `not`
 * or a call's `return_to`. The document may be mid-edit, so it is walked as
 * JSON, each step read for what it is.
 *
 * The model `default` is also what every choice that names no model uses, so
 * renaming it names the new id in each of those: nothing runs another model
 * behind the user's back.
 */
import type { Id, JsonObject, JsonValue } from "../flow";
import type { Changed } from "./changes";
import { getIn, isObject, setIn, type Path } from "./doc";

/** What an id may be (the format's `$defs.id`). */
const ID = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/u;

export type Section = "models" | "tools";

/** The model a choice that names none uses, when the flow has one (Python's `Flow.model_for`). */
export const DEFAULT_MODEL = "default";

/** Why ``next`` cannot be the new id of ``id`` in ``section``, or undefined when it can. */
export function renameProblem(doc: JsonObject, section: Section, id: Id, next: string): string | undefined {
    if (!ID.test(next)) {
        return "An id starts with a letter, then letters, digits, - or _ (64 at most).";
    }
    const entries = getIn(doc, [section]);
    if (next !== id && isObject(entries) && Object.hasOwn(entries, next)) {
        return `There is a ${section === "models" ? "model" : "tool"} ${next} already.`;
    }
    return undefined;
}

function entriesOf(doc: JsonObject, path: Path): [string, JsonValue][] {
    const value = getIn(doc, path);
    return isObject(value) ? Object.entries(value) : [];
}

function itemsOf(value: JsonValue | undefined): readonly JsonValue[] {
    return Array.isArray(value) ? (value as readonly JsonValue[]) : [];
}

/** Where a target names model ``id``, nested `return_to` targets included. */
function modelInTarget(target: JsonValue | undefined, at: Path, id: Id): Path[] {
    if (!isObject(target)) {
        return [];
    }
    if (target["kind"] === "choose" && isObject(target["by"]) && target["by"]["model"] === id) {
        return [[...at, "by", "model"]];
    }
    return target["kind"] === "conversation"
        ? modelInTarget(target["return_to"], [...at, "return_to"], id)
        : [];
}

/** Where a condition names tool ``id``, inside `all`, `any` and `not`. */
function toolInCondition(condition: JsonValue | undefined, at: Path, id: Id): Path[] {
    if (!isObject(condition)) {
        return [];
    }
    if (condition["kind"] === "tool_called") {
        return condition["tool"] === id ? [[...at, "tool"]] : [];
    }
    if (condition["kind"] === "not") {
        return toolInCondition(condition["condition"], [...at, "condition"], id);
    }
    return itemsOf(condition["of"]).flatMap((part, i) => toolInCondition(part, [...at, "of", i], id));
}

/** Every place in a conversation's routing that ``look`` finds, given each transition's path. */
function inRouting(doc: JsonObject, look: (transition: JsonValue, at: Path) => Path[]): Path[] {
    return entriesOf(doc, ["conversations"]).flatMap(([cid]) => {
        const at: Path = ["conversations", cid, "routing"];
        return itemsOf(getIn(doc, [...at, "transitions"])).flatMap((tr, i) =>
            look(tr, [...at, "transitions", i]),
        );
    });
}

/** Where the flow names model ``id``. */
function modelReferences(doc: JsonObject, id: Id): Path[] {
    const found: Path[] = entriesOf(doc, ["participants"])
        .filter(([, part]) => isObject(part) && part["model"] === id)
        .map(([pid]) => ["participants", pid, "model"]);
    for (const [cid] of entriesOf(doc, ["conversations"])) {
        const at: Path = ["conversations", cid];
        if (getIn(doc, [...at, "result", "summary", "model"]) === id) {
            found.push([...at, "result", "summary", "model"]);
        }
        found.push(
            ...modelInTarget(getIn(doc, [...at, "routing", "default"]), [...at, "routing", "default"], id),
        );
    }
    found.push(
        ...inRouting(doc, (tr, at) => (isObject(tr) ? modelInTarget(tr["then"], [...at, "then"], id) : [])),
    );
    return found;
}

/** Where the flow names tool ``id``. */
function toolReferences(doc: JsonObject, id: Id): Path[] {
    const found: Path[] = entriesOf(doc, ["participants"]).flatMap(([pid, part]) => {
        if (!isObject(part)) {
            return [];
        }
        const at: Path = ["participants", pid];
        const listed = itemsOf(part["tools"]).flatMap((tool, i): Path[] =>
            tool === id ? [[...at, "tools", i]] : [],
        );
        return part["tool"] === id ? [...listed, [...at, "tool"]] : listed;
    });
    found.push(
        ...inRouting(doc, (tr, at) => (isObject(tr) ? toolInCondition(tr["when"], [...at, "when"], id) : [])),
    );
    return found;
}

/** Where the flow names no model, so `default` is used: an llm participant's and a summary's (Python's `model_refs`). */
function unsetModels(doc: JsonObject): Path[] {
    const found: Path[] = entriesOf(doc, ["participants"])
        .filter(([, part]) => isObject(part) && part["kind"] === "llm" && part["model"] === undefined)
        .map(([pid]) => ["participants", pid, "model"]);
    for (const [cid] of entriesOf(doc, ["conversations"])) {
        const at: Path = ["conversations", cid, "result", "summary"];
        const summary = getIn(doc, at);
        if (isObject(summary) && summary["model"] === undefined) {
            found.push([...at, "model"]);
        }
    }
    return found;
}

/**
 * What renaming ``id`` to ``next`` does beyond the rename, for the user to see
 * before it is taken: undefined when nothing more.
 */
export function renameNote(doc: JsonObject, section: Section, id: Id, next: string): string | undefined {
    if (section !== "models" || next === id) {
        return undefined;
    }
    const unset = unsetModels(doc).length;
    const choices = unset === 1 ? "1 choice names" : `${unset.toString()} choices name`;
    if (id === DEFAULT_MODEL) {
        return unset === 0
            ? undefined
            : `${choices} no model: each will name ${next}, so it keeps using this one.`;
    }
    if (next === DEFAULT_MODEL) {
        return unset === 0
            ? "Choices that name no model will use this one."
            : `${choices} no model: they will use this one instead of the system's.`;
    }
    return undefined;
}

/**
 * ``id`` in ``section`` renamed ``next`` (which `renameProblem` has passed),
 * with every reference to it; it stays selected. Renaming `default` names
 * ``next`` where no model was named.
 */
export function renameEntry(doc: JsonObject, section: Section, id: Id, next: Id): Changed {
    const kind = section === "models" ? "model" : "tool";
    const references =
        section === "models"
            ? [...modelReferences(doc, id), ...(id === DEFAULT_MODEL ? unsetModels(doc) : [])]
            : toolReferences(doc, id);
    const moved = Object.fromEntries(
        entriesOf(doc, [section]).map(([key, value]) => [key === id ? next : key, value]),
    );
    let renamed = setIn(doc, [section], moved);
    for (const path of references) {
        renamed = setIn(renamed, path, next);
    }
    return { doc: renamed, selection: { kind, id: next } };
}
