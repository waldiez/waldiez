/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** The format's rules that are not in its shape: what a reader needs to know to read a file. */
import type { Agent, Conversation, Flow, Id, Model } from "./types";

/**
 * The turns a conversation that names no `max_turns` stops at (the engine's
 * `DEFAULT_MAX_TURNS`), so an unbounded loop of model calls cannot run until
 * the cost limit.
 */
export const DEFAULT_MAX_TURNS = 10;

/** The conversations a run goes through, in order: `entry`, then `then`. */
export function sequence(agent: Agent): readonly Id[] {
    return [agent.entry, ...(agent.then ?? [])];
}

/** The conversation a run ends with: the last of `then`, else `entry`. */
export function lastOf(agent: Agent): Id {
    return agent.then?.at(-1) ?? agent.entry;
}

/** The turns ``conversation`` stops at. */
export function maxTurns(conversation: Conversation): number {
    return conversation.max_turns ?? DEFAULT_MAX_TURNS;
}

/**
 * The value under ``key`` in one of a file's records (participants, models,
 * placements), or undefined. Only the record's own keys count: an id such as
 * `constructor` names nothing in a file that does not define it.
 */
export function own<T>(record: Readonly<Record<string, T>> | undefined, key: string): T | undefined {
    return record !== undefined && Object.hasOwn(record, key) ? record[key] : undefined;
}

/**
 * The value under ``key`` in a map built to hold it. Missing, it is a bug in
 * how the map was built, and said as one.
 */
export function known<K, V>(map: ReadonlyMap<K, V>, key: K): V {
    const value = map.get(key);
    if (value === undefined) {
        throw new Error(`${String(key)} is not among ${[...map.keys()].map(String).join(", ")}`);
    }
    return value;
}

/**
 * The model a reference means (the engine's `Flow.model_for`): an id, or
 * undefined for the flow's default. A participant, choice or summary that names
 * no model uses the model with id `default` when the flow defines one, and the
 * system's model when it does not, which is undefined here.
 */
export function modelFor(flow: Flow, ref: Id | undefined): readonly [Id, Model] | undefined {
    const chosen = ref ?? "default";
    const model = own(flow.models, chosen);
    return model === undefined ? undefined : [chosen, model];
}
