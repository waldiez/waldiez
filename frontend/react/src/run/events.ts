/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a running flow says, in order: `speaking` when a participant's turn
 * begins, `turn` when it is taken, `end` when a conversation ends, and one
 * `done` when the run is over. A turn that fails has a `speaking` and no
 * `turn`: its conversation's `end` says why.
 *
 * `cost_usd` on `speaking`, `turn` and `end` is what the conversation spent
 * since its previous event (choosing the speaker, the turn, then a summary or
 * a failed turn), so their sum is the run's cost; `done` gives the total.
 *
 * The flow agent publishes each on `waldiez/<agent>/turns` with the id of the
 * run it belongs to (`waldiez/engine/events.py` and `waldiez/agent.py` on the
 * Python side). A payload comes from a broker, so it is read as untrusted
 * data: anything that is not an event of this shape is left out.
 */
import type { Id, JsonObject, JsonValue, Outcome } from "../flow";

/** A participant's turn began: a model call, a person or an actor is being waited on. */
export interface SpeakingEvent {
    readonly event: "speaking";
    readonly run: string;
    readonly conversation: Id;
    readonly depth: number;
    /** The number the turn will have. */
    readonly turn: number;
    readonly speaker: Id;
    /** What choosing this speaker cost. */
    readonly cost_usd: number;
}

/** A participant took a turn. */
export interface TurnEvent {
    readonly event: "turn";
    /** The run it is in: one input to the flow agent. */
    readonly run: string;
    readonly conversation: Id;
    /** 0 for a conversation of the sequence, one more per sub-conversation level. */
    readonly depth: number;
    /** The turn's number in its conversation, from 1. */
    readonly turn: number;
    readonly speaker: Id;
    readonly text: string;
    readonly cost_usd: number;
}

/** A conversation ended. */
export interface EndEvent {
    readonly event: "end";
    readonly run: string;
    readonly conversation: Id;
    readonly depth: number;
    readonly reason: string;
    readonly outcome: Outcome;
    readonly result: JsonValue;
    readonly context: JsonObject;
    /** What it spent since its last turn: its summary, a failed turn or pick. */
    readonly cost_usd: number;
}

/** How a run ended: as its conversations did, or with an error that stopped it. */
export type RunOutcome = Outcome | "error";

/** The run is over: its last conversation ended, one of the sequence failed, or it broke. */
export interface DoneEvent {
    readonly event: "done";
    readonly run: string;
    readonly outcome: RunOutcome;
    /** The conversation it ended in; null when it broke. */
    readonly conversation: Id | null;
    readonly reason: string;
    /** What the run gives back; null when it broke. */
    readonly output: JsonValue;
    /** What the whole run cost; null when it broke. */
    readonly total_cost_usd: number | null;
}

export type RunEvent = SpeakingEvent | TurnEvent | EndEvent | DoneEvent;

/** The topic a flow agent's events are published on. */
export function eventsTopic(agent: string): string {
    return `waldiez/${agent}/turns`;
}

/** The event in a payload as published, or undefined when it is not one. */
export function readEvent(payload: unknown): RunEvent | undefined {
    if (!isObject(payload)) {
        return undefined;
    }
    const { event, run } = payload;
    return isText(run) && isKind(event) ? readers[event](payload, run) : undefined;
}

type Payload = Readonly<Record<string, unknown>> & JsonObject;
type Reader = (payload: Payload, run: string) => RunEvent | undefined;

/** Each kind's reader, given a payload already known to be an object with a run. */
const readers: Readonly<Record<RunEvent["event"], Reader>> = {
    speaking: readSpeaking,
    turn: readTurn,
    end: readEnd,
    done: readDone,
};

function isKind(value: unknown): value is RunEvent["event"] {
    return typeof value === "string" && Object.hasOwn(readers, value);
}

/** Where an event in a conversation happened, or undefined when it does not say. */
function placeOf(payload: Payload): { conversation: Id; depth: number } | undefined {
    const { conversation, depth } = payload;
    return isText(conversation) && isCount(depth) ? { conversation, depth } : undefined;
}

function readSpeaking(payload: Payload, run: string): SpeakingEvent | undefined {
    const place = placeOf(payload);
    const { turn, speaker, cost_usd: cost = 0 } = payload;
    if (place === undefined || !isCount(turn) || !isText(speaker) || !isCost(cost)) {
        return undefined;
    }
    return { event: "speaking", run, ...place, turn, speaker, cost_usd: cost };
}

function readTurn(payload: Payload, run: string): TurnEvent | undefined {
    const place = placeOf(payload);
    const { turn, speaker, text, cost_usd: cost } = payload;
    if (place === undefined || !isCount(turn) || !isText(speaker)) {
        return undefined;
    }
    if (typeof text !== "string" || !isCost(cost)) {
        return undefined;
    }
    return { event: "turn", run, ...place, turn, speaker, text, cost_usd: cost };
}

function readEnd(payload: Payload, run: string): EndEvent | undefined {
    const place = placeOf(payload);
    const { reason, outcome, result = null, context = {}, cost_usd: cost = 0 } = payload;
    if (place === undefined || typeof reason !== "string") {
        return undefined;
    }
    if (!isOutcome(outcome) || !isObject(context) || !isCost(cost)) {
        return undefined;
    }
    return { event: "end", run, ...place, reason, outcome, result, context, cost_usd: cost };
}

function readDone(payload: Payload, run: string): DoneEvent | undefined {
    const { conversation, outcome, reason, output = null, total_cost_usd: total = null } = payload;
    if (conversation !== null && !isText(conversation)) {
        return undefined;
    }
    if (!(isOutcome(outcome) || outcome === "error") || typeof reason !== "string") {
        return undefined;
    }
    if (total !== null && !isCost(total)) {
        return undefined;
    }
    return { event: "done", run, outcome, conversation, reason, output, total_cost_usd: total };
}

function isObject(value: unknown): value is Payload {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isText(value: unknown): value is string {
    return typeof value === "string" && value !== "";
}

function isCount(value: unknown): value is number {
    return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function isCost(value: unknown): value is number {
    return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function isOutcome(value: unknown): value is Outcome {
    return value === "success" || value === "failure";
}
