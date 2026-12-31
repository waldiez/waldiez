/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Something renamed by its id: the entry moves to the new key, in the same
 * place among the others, and every reference to it follows.
 *
 * A model or tool (its id is its name): a participant's model, tools and tool,
 * a summary's model, a choice by a model, and a `tool_called` condition,
 * however deep in `all`, `any`, `not` or a call's `return_to`. The document
 * may be mid-edit, so it is walked as JSON, each step read for what it is.
 *
 * A participant or conversation: every reference the checks follow
 * (`flow/references.ts`), the templates reading a conversation's result
 * (`{results.<id>}`), and its look and places on the canvas (`ui`). Those
 * are many, so they are found in the flow the document is, and a document
 * that is not one yet is not renamed in, unless nothing in it names the entry
 * (a participant added before any conversation, in a flow cleared to start
 * over): then there is nothing to follow, and only the entry and its places move.
 *
 * The model `default` is also what every choice that names no model uses, so
 * renaming it names the new id in each of those: nothing runs another model
 * behind the user's back.
 */
import {
    conversationReferences,
    namesResultsOf,
    parseFlow,
    participantReferences,
    readingResultsOf,
    resultReaders,
    type Flow,
    type Id,
    type JsonObject,
    type JsonValue,
} from "../flow";
import type { Changed } from "./changes";
import { getIn, isObject, pathOf, setIn, type Path } from "./doc";
import type { Selection } from "./selection";

/** What an id may be (the format's `$defs.id`). */
const ID = /^[A-Za-z][A-Za-z0-9_-]{0,63}$/u;

export type Section = "models" | "tools" | "participants" | "conversations";

/** What one entry of each section is called, and selected as. */
const ONE: Readonly<Record<Section, "model" | "tool" | "participant" | "conversation">> = {
    models: "model",
    tools: "tool",
    participants: "participant",
    conversations: "conversation",
};

/** The model a choice that names none uses, when the flow has one (Python's `Flow.model_for`). */
export const DEFAULT_MODEL = "default";

/** Why ``next`` cannot be the new id of ``id`` in ``section``, or undefined when it can. */
export function renameProblem(doc: JsonObject, section: Section, id: Id, next: string): string | undefined {
    if (!ID.test(next)) {
        return "An id starts with a letter, then letters, digits, - or _ (64 at most).";
    }
    const entries = getIn(doc, [section]);
    if (next !== id && isObject(entries) && Object.hasOwn(entries, next)) {
        return `There is a ${ONE[section]} ${next} already.`;
    }
    if (next !== id && isPart(section) && !parseFlow(doc).ok && !unnamed(doc, section, id)) {
        return "The flow has problems in its shape (below): an id is renamed once those are fixed.";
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
    const selection = { kind: ONE[section], id: next } satisfies Selection;
    if (isPart(section)) {
        const parsed = parseFlow(doc);
        if (parsed.ok) {
            return { doc: renamePart(doc, parsed.flow, section, id, next), selection };
        }
        const moved = movePlaces(moveKey(doc, [section], id, next), section, id, next);
        return { doc: unnamed(doc, section, id) ? moved : doc, selection };
    }
    const references =
        section === "models"
            ? [...modelReferences(doc, id), ...(id === DEFAULT_MODEL ? unsetModels(doc) : [])]
            : toolReferences(doc, id);
    let renamed = moveKey(doc, [section], id, next);
    for (const path of references) {
        renamed = setIn(renamed, path, next);
    }
    return { doc: renamed, selection };
}

function isPart(section: Section): section is "participants" | "conversations" {
    return section === "participants" || section === "conversations";
}

/** A participant or conversation of ``flow`` (which ``doc`` is) renamed, with its references and places. */
function renamePart(
    doc: JsonObject,
    flow: Flow,
    section: "participants" | "conversations",
    id: Id,
    next: Id,
): JsonObject {
    const isParticipant = section === "participants";
    let renamed = moveKey(doc, [section], id, next);
    for (const at of isParticipant ? participantReferences(flow, id) : conversationReferences(flow, id)) {
        renamed = setIn(renamed, pathOf(at), next);
    }
    if (!isParticipant) {
        for (const [at, text] of resultReaders(flow, id)) {
            renamed = setIn(renamed, pathOf(at), readingResultsOf(text, id, next));
        }
    }
    return movePlaces(renamed, section, id, next);
}

/** ``doc``, where a transition of ``conversation`` was renamed: its choices' places on the canvas follow. */
export function placesFollow(doc: JsonObject, conversation: Id, id: string, next: string): JsonObject {
    const at: Path = ["ui", "conversations", conversation, "nodes"];
    // `placeName` in canvas/layout.ts: the choice it hands to, and the one that is come back to.
    return ["", ":return"].reduce((moved, rest) => {
        const [from, to] = [id, next].map(each => `@choose:transition:${each}${rest}`) as [string, string];
        return getIn(moved, [...at, to]) === undefined ? moveKey(moved, at, from, to) : moved;
    }, doc);
}

/** ``doc`` with the look and places on the canvas of ``id`` (in ``section``) under ``next``. */
function movePlaces(
    doc: JsonObject,
    section: "participants" | "conversations",
    id: Id,
    next: Id,
): JsonObject {
    if (section === "conversations") {
        return moveKey(doc, ["ui", "conversations"], id, next);
    }
    let moved = moveKey(doc, ["ui", "participants"], id, next);
    for (const [cid] of entriesOf(moved, ["ui", "conversations"])) {
        moved = moveKey(moved, ["ui", "conversations", cid, "nodes"], id, next);
    }
    return moved;
}

/**
 * Whether nothing in ``doc`` names ``id`` of ``section`` but its own entry and its places on
 * the canvas: no text anywhere else is the id, and none reads a conversation's result
 * (`{results.<id>}`). A document that is not a flow yet is read as JSON, so any such text
 * counts, a reference or not: when in doubt, it is named.
 */
function unnamed(doc: JsonObject, section: "participants" | "conversations", id: Id): boolean {
    const others = setIn(setIn(doc, [section, id], undefined), ["ui"], undefined);
    if (section === "conversations" && namesResultsOf(others, id)) {
        return false;
    }
    return !JSON.stringify(others).includes(JSON.stringify(id));
}

/** ``doc`` with the key ``id`` of the object at ``path`` named ``next``, in its place; as it was when there is none. */
function moveKey(doc: JsonObject, path: Path, id: Id, next: Id): JsonObject {
    const entries = getIn(doc, path);
    if (!isObject(entries) || !Object.hasOwn(entries, id)) {
        return doc;
    }
    return setIn(
        doc,
        path,
        Object.fromEntries(Object.entries(entries).map(([key, value]) => [key === id ? next : key, value])),
    );
}
