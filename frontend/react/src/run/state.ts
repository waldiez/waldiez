/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow's runs as the canvas shows them, built from their events.
 *
 * `follow` is a pure reducer: the state after one more event. A flow agent with
 * `concurrency` above 1 runs several inputs at once, so the state holds each
 * run apart, newest last, and keeps at most `MAX_RUNS`: past that, the oldest
 * that has ended goes first, and a running one only when none has ended: what
 * that one does from then on is not followed (`unfollowed`), as half of it would be
 * told as a run of its own. Each
 * run keeps the number it was given when it started. An event numbered
 * no later than the last its run took (`seq`) was delivered twice, and changes
 * nothing.
 *
 * Run and conversation ids arrive from a broker, so they are kept in maps,
 * where no id can be mistaken for something every object has.
 */
import type { Id, JsonValue, Outcome } from "../flow";
import type {
    DoneEvent,
    EndEvent,
    PausedEvent,
    RunEvent,
    RunOutcome,
    SpeakingEvent,
    TurnEvent,
} from "./events";

/** How many runs are kept; the oldest ended ones go first. */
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
    /** What the run gave back (its last result, or its output fields); null for none. */
    readonly output: JsonValue;
}

/** The turn being made: who is speaking, where, and the number the turn will have. */
export type Speaking = Omit<SpeakingEvent, "event" | "run" | "cost_usd">;

/** Where a stepped run is held, and what its open conversations hold. */
export type Paused = Pick<PausedEvent, "stop" | "open">;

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
    /** Its place among the runs seen, from 1: kept while older runs are let go. */
    readonly number: number;
    readonly turns: readonly Turn[];
    /** What its model calls cost so far, in dollars: every event's cost, or the run's total once done. */
    readonly cost: number;
    readonly conversations: ReadonlyMap<Id, ConversationState>;
    /** The turn being made, from its start until it is taken or its conversation ends. */
    readonly speaking?: Speaking;
    /** Where it is held, while it is: from its `paused` until its next event. */
    readonly paused?: Paused;
    /** How many times it has been held, once it has. */
    readonly pauses?: number;
    /** How the run ended, once its `done` came. */
    readonly ended?: RunEnding;
    /** Whether its start was not seen: the first event of it heard was not its first. */
    readonly joined?: true;
    /** The number of the latest event it took, when its events are numbered. */
    readonly seq?: number;
}

/** Every run kept, oldest first. */
export interface Runs {
    readonly order: readonly string[];
    /** The same runs by id, in the same order (a map keeps its insertion order). */
    readonly byId: ReadonlyMap<string, Run>;
    /** How many runs have started, kept or not: the number the latest was given. */
    readonly started: number;
    /** The runs going that are followed no more, there being `MAX_RUNS` newer ones. */
    readonly unfollowed: ReadonlySet<string>;
}

export const NO_RUNS: Runs = { order: [], byId: new Map(), started: 0, unfollowed: new Set() };

/** The runs after ``event``. */
export function follow(runs: Runs, event: RunEvent): Runs {
    if (runs.unfollowed.has(event.run)) {
        return event.event === "done" ? { ...runs, unfollowed: without(runs.unfollowed, event.run) } : runs;
    }
    const known = runs.byId.get(event.run);
    if (isRepeated(known, event)) {
        return runs;
    }
    const started = known === undefined ? runs.started + 1 : runs.started;
    const run = known ?? begun(event, started);
    const taken = withEvent(goneOn(run), event);
    const next = event.seq === undefined ? taken : { ...taken, seq: event.seq };
    const byId = new Map(runs.byId).set(event.run, next);
    const order = known === undefined ? [...runs.order, event.run] : runs.order;
    return order.length > MAX_RUNS
        ? fewer({ ...runs, order, byId, started })
        : { ...runs, order, byId, started };
}

/** Whether ``run`` took this event, or a later one, before: it was delivered twice. */
function isRepeated(run: Run | undefined, event: RunEvent): boolean {
    return run?.seq !== undefined && event.seq !== undefined && event.seq <= run.seq;
}

/** ``runs`` with no more than are kept: the oldest ended go first, then the oldest going. */
function fewer({ order, byId, started, unfollowed }: Runs): Runs {
    const isGoing = (id: string): boolean => byId.get(id)?.ended === undefined;
    const ended = order.filter(id => !isGoing(id));
    const gone = new Set([...ended, ...order.filter(isGoing)].slice(0, order.length - MAX_RUNS));
    return {
        order: order.filter(id => !gone.has(id)),
        byId: new Map([...byId].filter(([id]) => !gone.has(id))),
        started,
        unfollowed: new Set([...unfollowed, ...[...gone].filter(isGoing)]),
    };
}

function without(ids: ReadonlySet<string>, id: string): ReadonlySet<string> {
    return new Set([...ids].filter(each => each !== id));
}

/** A run none of whose events was heard before ``event``. */
function begun({ run: id, seq }: RunEvent, number: number): Run {
    const run: Run = { id, number, turns: [], cost: 0, conversations: new Map() };
    return seq === undefined || seq === 1 ? run : { ...run, joined: true };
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
        case "paused":
            return withPaused(run, event);
        case "done":
            return withDone(run, event);
    }
}

/** ``run`` with no turn being made. */
function settled({ speaking: _speaking, ...run }: Run): Run {
    return run;
}

/** ``run`` held no longer: any event after a pause says it went on. */
function goneOn({ paused: _paused, ...run }: Run): Run {
    return run;
}

function withPaused(run: Run, { stop, open }: PausedEvent): Run {
    // Its turns as the stop has them: none at its start, when it may have run (and ended) before.
    const conversations = new Map(run.conversations).set(stop.conversation, { turns: stop.turn });
    return { ...settled(run), conversations, paused: { stop, open }, pauses: (run.pauses ?? 0) + 1 };
}

function withSpeaking(run: Run, event: SpeakingEvent): Run {
    const { event: _event, run: _run, seq: _seq, cost_usd: cost, ...speaking } = event;
    // A first turn starts the conversation again: a sub-conversation may run more than once.
    const conversations =
        speaking.turn === 1
            ? new Map(run.conversations).set(speaking.conversation, { turns: 0 })
            : run.conversations;
    return { ...run, cost: run.cost + cost, conversations, speaking };
}

function withTurn(run: Run, event: TurnEvent): Run {
    const { event: _event, run: _run, seq: _seq, ...said } = event;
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

/** The runs once nothing more will be heard of them: each one going was stopped, ``reason`` said. */
export function cutOff(runs: Runs, reason: string): Runs {
    const byId = new Map(
        [...runs.byId].map(([id, run]) => [
            id,
            run.ended === undefined
                ? {
                      ...settled(run),
                      ended: { conversation: null, reason, outcome: "stopped" as const, output: null },
                  }
                : run,
        ]),
    );
    return { ...runs, byId };
}

function withDone(run: Run, event: DoneEvent): Run {
    const { conversation, reason, outcome, output, total_cost_usd: total } = event;
    const cost = total ?? run.cost;
    return { ...settled(run), cost, ended: { conversation, reason, outcome, output } };
}
