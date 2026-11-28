/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a running flow says, in order: `speaking` when a participant's turn
 * begins, `turn` when it is taken, `end` when a conversation ends, and one
 * `done` when the run is over. A turn that fails has a `speaking` and no
 * `turn`: its conversation's `end` says why.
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
    const { event, run, conversation, depth } = payload;
    if (!isText(run)) {
        return undefined;
    }
    if (event === "done") {
        const { outcome, reason, output = null } = payload;
        const where = conversation === null || isText(conversation);
        if (where && (isOutcome(outcome) || outcome === "error") && typeof reason === "string") {
            return { event, run, outcome, conversation, reason, output };
        }
        return undefined;
    }
    if (!isText(conversation) || !isCount(depth)) {
        return undefined;
    }
    if (event === "speaking") {
        const { turn, speaker } = payload;
        if (isCount(turn) && isText(speaker)) {
            return { event, run, conversation, depth, turn, speaker };
        }
    } else if (event === "turn") {
        const { turn, speaker, text, cost_usd: cost } = payload;
        if (isCount(turn) && isText(speaker) && typeof text === "string" && isCost(cost)) {
            return { event, run, conversation, depth, turn, speaker, text, cost_usd: cost };
        }
    } else if (event === "end") {
        const { reason, outcome, result = null, context = {} } = payload;
        if (typeof reason === "string" && isOutcome(outcome) && isObject(context)) {
            return { event, run, conversation, depth, reason, outcome, result, context };
        }
    }
    return undefined;
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> & JsonObject {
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
