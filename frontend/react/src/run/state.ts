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
import type { EndEvent, RunEvent, TurnEvent } from "./events";

/** How many runs are kept; the oldest go first. */
export const MAX_RUNS = 20;

/** One turn of a run, as the timeline shows it. */
export interface Turn extends Omit<TurnEvent, "event" | "run"> {
    /** Its place in the run, from 1. */
    readonly seq: number;
}

/** How a conversation or a run ended. */
export interface Ending {
    readonly conversation: Id;
    readonly reason: string;
    readonly outcome: Outcome;
}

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
    /** What its model calls cost so far, in dollars. */
    readonly cost: number;
    readonly conversations: ReadonlyMap<Id, ConversationState>;
    /** How the run ended: its last conversation ended, or one ended in failure. */
    readonly ended?: Ending;
}

/** Every run kept, oldest first. */
export interface Runs {
    readonly order: readonly string[];
    readonly byId: ReadonlyMap<string, Run>;
}

export const NO_RUNS: Runs = { order: [], byId: new Map() };

/**
 * The runs after ``event``. ``sequence`` is the flow's conversations in the
 * order a run goes through them (`sequence(flow.agent)`): the run has ended
 * when the last of them ends, or when any of them ends in failure.
 */
export function follow(runs: Runs, event: RunEvent, sequence: readonly Id[]): Runs {
    const known = runs.byId.get(event.run);
    const run = known ?? { id: event.run, turns: [], cost: 0, conversations: new Map() };
    const next = event.event === "turn" ? withTurn(run, event) : withEnd(run, event, sequence);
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

function withTurn(run: Run, event: TurnEvent): Run {
    const { event: _event, run: _run, ...said } = event;
    const turn: Turn = { ...said, seq: run.turns.length + 1 };
    // A first turn starts the conversation again: a sub-conversation may run more than once.
    const earlier = turn.turn === 1 ? undefined : run.conversations.get(turn.conversation);
    const conversation: ConversationState = { ...earlier, turns: turn.turn };
    return {
        ...run,
        turns: [...run.turns, turn],
        cost: run.cost + turn.cost_usd,
        conversations: new Map(run.conversations).set(turn.conversation, conversation),
    };
}

function withEnd(run: Run, event: EndEvent, sequence: readonly Id[]): Run {
    const ending: Ending = {
        conversation: event.conversation,
        reason: event.reason,
        outcome: event.outcome,
    };
    const turns = run.conversations.get(event.conversation)?.turns ?? 0;
    const conversations = new Map(run.conversations).set(event.conversation, { turns, ended: ending });
    const last = event.depth === 0 && (event.outcome === "failure" || event.conversation === sequence.at(-1));
    return last ? { ...run, conversations, ended: ending } : { ...run, conversations };
}
