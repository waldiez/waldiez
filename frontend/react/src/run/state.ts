/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow's runs as the canvas shows them, built from their events.
 *
 * `follow` is a pure reducer: the state after one more event. A flow agent with
 * `concurrency` above 1 runs several inputs at once, so the state holds each
 * run apart, newest last, and keeps only the latest `MAX_RUNS`.
 *
 * Run and conversation ids arrive from a broker, so they are kept in maps,
 * where no id can be mistaken for something every object has.
 */
import type { Id, Outcome } from "../flow";
import type { DoneEvent, EndEvent, RunEvent, RunOutcome, SpeakingEvent, TurnEvent } from "./events";

/** How many runs are kept; the oldest go first. */
export const MAX_RUNS = 20;

/** One turn of a run, as the timeline shows it. */
export interface Turn extends Omit<TurnEvent, "event" | "run"> {
    /** Its place in the run, from 1. */
    readonly seq: number;
}

/** How a conversation ended. */
export interface Ending {
    readonly conversation: Id;
    readonly reason: string;
    readonly outcome: Outcome;
}

/** How a run ended: in which conversation (none when it broke), why, and how. */
export interface RunEnding {
    readonly conversation: Id | null;
    readonly reason: string;
    readonly outcome: RunOutcome;
}

/** The turn being made: who is speaking, where, and the number the turn will have. */
export type Speaking = Omit<SpeakingEvent, "event" | "run" | "cost_usd">;

/** Where one conversation of a run stands. */
export interface ConversationState {
    /** The turns taken in its latest run (a sub-conversation may run more than once). */
    readonly turns: number;
    /** How its latest run ended, once it has. */
    readonly ended?: Ending;
}

/** One run of a flow. */
export interface Run {
    readonly id: string;
    readonly turns: readonly Turn[];
    /** What its model calls cost so far, in dollars: every event's cost, or the run's total once done. */
    readonly cost: number;
    readonly conversations: ReadonlyMap<Id, ConversationState>;
    /** The turn being made, from its start until it is taken or its conversation ends. */
    readonly speaking?: Speaking;
    /** How the run ended, once its `done` came. */
    readonly ended?: RunEnding;
}

/** Every run kept, oldest first. */
export interface Runs {
    readonly order: readonly string[];
    readonly byId: ReadonlyMap<string, Run>;
}

export const NO_RUNS: Runs = { order: [], byId: new Map() };

/** The runs after ``event``. */
export function follow(runs: Runs, event: RunEvent): Runs {
    const known = runs.byId.get(event.run);
    const run = known ?? { id: event.run, turns: [], cost: 0, conversations: new Map() };
    const next = withEvent(run, event);
    const order = (known === undefined ? [...runs.order, event.run] : runs.order).slice(-MAX_RUNS);
    const kept = new Set(order);
    const byId = new Map(runs.byId).set(event.run, next);
    for (const id of byId.keys()) {
        if (!kept.has(id)) {
            byId.delete(id);
        }
    }
    return { order, byId };
}

/** The run's latest turn, if it has taken one. */
export function lastTurn(run: Run): Turn | undefined {
    return run.turns.at(-1);
}

function withEvent(run: Run, event: RunEvent): Run {
    switch (event.event) {
        case "speaking":
            return withSpeaking(run, event);
        case "turn":
            return withTurn(run, event);
        case "end":
            return withEnd(run, event);
        case "done":
            return withDone(run, event);
    }
}

/** ``run`` with no turn being made. */
function settled({ speaking: _speaking, ...run }: Run): Run {
    return run;
}

function withSpeaking(run: Run, event: SpeakingEvent): Run {
    const { event: _event, run: _run, cost_usd: cost, ...speaking } = event;
    // A first turn starts the conversation again: a sub-conversation may run more than once.
    const conversations =
        speaking.turn === 1
            ? new Map(run.conversations).set(speaking.conversation, { turns: 0 })
            : run.conversations;
    return { ...run, cost: run.cost + cost, conversations, speaking };
}

function withTurn(run: Run, event: TurnEvent): Run {
    const { event: _event, run: _run, ...said } = event;
    const turn: Turn = { ...said, seq: run.turns.length + 1 };
    const earlier = turn.turn === 1 ? undefined : run.conversations.get(turn.conversation);
    const conversation: ConversationState = { ...earlier, turns: turn.turn };
    return {
        ...settled(run),
        turns: [...run.turns, turn],
        cost: run.cost + turn.cost_usd,
        conversations: new Map(run.conversations).set(turn.conversation, conversation),
    };
}

function withEnd(run: Run, event: EndEvent): Run {
    const ending: Ending = {
        conversation: event.conversation,
        reason: event.reason,
        outcome: event.outcome,
    };
    const turns = run.conversations.get(event.conversation)?.turns ?? 0;
    const conversations = new Map(run.conversations).set(event.conversation, { turns, ended: ending });
    return { ...settled(run), cost: run.cost + event.cost_usd, conversations };
}

function withDone(run: Run, event: DoneEvent): Run {
    const { conversation, reason, outcome, total_cost_usd: total } = event;
    const cost = total ?? run.cost;
    return { ...settled(run), cost, ended: { conversation, reason, outcome } };
}
