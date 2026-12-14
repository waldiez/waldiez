/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a running flow says, in order: `speaking` when a participant's turn
 * begins, `turn` when it is taken, `end` when a conversation ends, and one
 * `done` when the run is over. A turn that fails has a `speaking` and no
 * `turn`: its conversation's `end` says why. A run being stepped also says
 * `paused` each time it is held, until its next event.
 *
 * `cost_usd` on `speaking`, `turn` and `end` is what the conversation spent
 * since its previous event (choosing the speaker, the turn, then a summary or
 * a failed turn), so their sum is the run's cost; `done` gives the total.
 *
 * `seq` numbers a run's events from 1, in order, so a frame the broker delivers
 * twice is seen as one; an event without one is taken as it comes.
 *
 * The flow agent publishes each on `extensions/waldiez/<agent>/turns` with the id of the
 * run it belongs to (`waldiez/engine/events.py` and `waldiez/agent.py` on the
 * Python side). A payload comes from a broker, so it is read as untrusted
 * data: anything that is not an event of this shape is left out.
 */
import type { Id, JsonObject, JsonValue, Outcome } from "../flow";

/** What every event says of itself: its run, and its place in the run. */
interface Numbered {
    /** The run it is in: one input to the flow agent. */
    readonly run: string;
    /** Its place among the run's events, from 1, when the publisher numbers them. */
    readonly seq?: number;
}

/** A participant's turn began: a model call, a person or an actor is being waited on. */
export interface SpeakingEvent extends Numbered {
    readonly event: "speaking";
    readonly conversation: Id;
    readonly depth: number;
    /** The number the turn will have. */
    readonly turn: number;
    readonly speaker: Id;
    /** What choosing this speaker cost. */
    readonly cost_usd: number;
}

/** A participant took a turn. */
export interface TurnEvent extends Numbered {
    readonly event: "turn";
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
export interface EndEvent extends Numbered {
    readonly event: "end";
    readonly conversation: Id;
    readonly depth: number;
    readonly reason: string;
    readonly outcome: Outcome;
    readonly result: JsonValue;
    readonly context: JsonObject;
    /** What it spent since its last turn: its summary, a failed turn or pick. */
    readonly cost_usd: number;
}

/** How a run ended: as its conversations did, with an error that stopped it, or stopped (a debug run). */
export type RunOutcome = Outcome | "error" | "stopped";

/** The run is over: its last conversation ended, one of the sequence failed, or it broke. */
export interface DoneEvent extends Numbered {
    readonly event: "done";
    readonly outcome: RunOutcome;
    /** The conversation it ended in; null when it broke or was stopped. */
    readonly conversation: Id | null;
    readonly reason: string;
    /** What the run gives back; null when it broke or was stopped. */
    readonly output: JsonValue;
    /** What the whole run cost; null when it broke or was stopped. */
    readonly total_cost_usd: number | null;
}

/** Where a stepped run is held: what is about to happen, and in which conversation. */
export interface StopPlace {
    readonly conversation: Id;
    readonly depth: number;
    /** The turns the conversation has taken. */
    readonly turn: number;
    /** Who is about to speak (a start, a turn), or who spoke last (a transition, an end). */
    readonly speaker: Id;
    /** How it came to this: what chose the speaker, or how the conversation ended. */
    readonly why: string;
}

/** A stop before a conversation starts, a turn is taken, a transition is followed, or a conversation ends. */
export type RunStop =
    | (StopPlace & { readonly kind: "start" | "turn" | "end"; readonly transition: null })
    | (StopPlace & { readonly kind: "transition"; readonly transition: Id });

/** A conversation open in a held run, as it stands. */
export interface OpenConversation {
    readonly conversation: Id;
    readonly depth: number;
    readonly turn: number;
    readonly speaker: Id;
    readonly context: JsonObject;
}

/** A stepped run is held: where, and what the conversations open in it hold, outermost first. */
export interface PausedEvent extends Numbered {
    readonly event: "paused";
    readonly stop: RunStop;
    readonly open: readonly OpenConversation[];
    /** What the run has spent so far: told again by the events after it, so never added to a cost. */
    readonly spent_usd: number;
}

export type RunEvent = SpeakingEvent | TurnEvent | EndEvent | PausedEvent | DoneEvent;

/** The topic a flow agent's events are published on. */
export function eventsTopic(agent: string): string {
    return `extensions/waldiez/${agent}/turns`;
}

/** The event in a payload as published, or undefined when it is not one. */
export function readEvent(payload: unknown): RunEvent | undefined {
    if (!isObject(payload)) {
        return undefined;
    }
    const { event, run, seq } = payload;
    if (!isText(run) || !isKind(event) || !(seq === undefined || isPlace(seq))) {
        return undefined;
    }
    const read = readers[event](payload, run);
    return read === undefined || seq === undefined ? read : { ...read, seq };
}

type Payload = Readonly<Record<string, unknown>> & JsonObject;
type Reader = (payload: Payload, run: string) => RunEvent | undefined;

/** Each kind's reader, given a payload already known to be an object with a run. */
const readers: Readonly<Record<RunEvent["event"], Reader>> = {
    speaking: readSpeaking,
    turn: readTurn,
    end: readEnd,
    paused: readPaused,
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

function readPaused(payload: Payload, run: string): PausedEvent | undefined {
    const { stop: at, open: held, spent_usd: spent } = payload;
    if (!Array.isArray(held) || !isCost(spent)) {
        return undefined;
    }
    const stop = readStop(at);
    const open = held.flatMap(each => readOpen(each) ?? []);
    // One that cannot be read spoils the whole: what a run holds is not told in part.
    return stop === undefined || open.length !== held.length
        ? undefined
        : { event: "paused", run, stop, open, spent_usd: spent };
}

function readStop(value: unknown): RunStop | undefined {
    if (!isObject(value)) {
        return undefined;
    }
    const place = standing(value);
    const { kind, why, transition = null } = value;
    if (place === undefined || typeof why !== "string") {
        return undefined;
    }
    if (kind === "transition") {
        return isText(transition) ? { kind, ...place, why, transition } : undefined;
    }
    return kind === "start" || kind === "turn" || kind === "end"
        ? { kind, ...place, why, transition: null }
        : undefined;
}

function readOpen(value: unknown): OpenConversation | undefined {
    if (!isObject(value)) {
        return undefined;
    }
    const place = standing(value);
    const { context } = value;
    return place === undefined || !isObject(context) ? undefined : { ...place, context };
}

/** Where a conversation of a held run stands, or undefined when ``value`` does not say. */
function standing(value: Payload): Omit<OpenConversation, "context"> | undefined {
    const place = placeOf(value);
    const { turn, speaker } = value;
    return place !== undefined && isCount(turn) && isText(speaker) ? { ...place, turn, speaker } : undefined;
}

function readDone(payload: Payload, run: string): DoneEvent | undefined {
    const { conversation, outcome, reason, output = null, total_cost_usd: total = null } = payload;
    if (conversation !== null && !isText(conversation)) {
        return undefined;
    }
    if (!isRunOutcome(outcome) || typeof reason !== "string") {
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

function isPlace(value: unknown): value is number {
    return isCount(value) && value >= 1;
}

function isCost(value: unknown): value is number {
    return typeof value === "number" && Number.isFinite(value) && value >= 0;
}

function isOutcome(value: unknown): value is Outcome {
    return value === "success" || value === "failure";
}

function isRunOutcome(value: unknown): value is RunOutcome {
    return isOutcome(value) || value === "error" || value === "stopped";
}
