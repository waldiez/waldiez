/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A run panel's runs, as its link tells them (`waldiez/edit/runs.py`): the
 * events the live canvas follows, the questions waiting on the person, and why
 * a run did not start. A pure reducer, as `follow` is.
 */
import type { Asked } from "../canvas";
import { allEnded, clocked, cutOff, follow, NO_RUNS, readEvent, type Runs, type RunTimes } from "../run";

/** Where a run goes: in the host's own process, or on a wactorz started for it. */
export type Where = "here" | "wactorz";

/** Why a run did not start. */
export interface Refusal {
    readonly message: string;
    readonly problems: readonly string[];
}

export interface RunState {
    readonly runs: Runs;
    readonly questions: readonly Asked[];
    /** Whether a run was asked for and has not ended (nor been refused). */
    readonly going: boolean;
    /** A run on wactorz that has told nothing yet: wactorz is starting. */
    readonly starting: boolean;
    /** The run asked for last was asked to be stepped. */
    readonly stepped: boolean;
    readonly refused?: Refusal;
    /** What the server could not take, or that the link is gone. */
    readonly trouble?: string;
    /** When each run was heard of first, and last once done: this page's own clock (events carry none). */
    readonly times: ReadonlyMap<string, RunTimes>;
}

export const NOTHING_RUN: RunState = {
    runs: NO_RUNS,
    questions: [],
    going: false,
    starting: false,
    stepped: false,
    times: new Map(),
};

/** The state once a run is asked for, ``where``, to ``step`` it or not: going, with nothing refused yet. */
export function asked(state: RunState, where: Where, step: boolean): RunState {
    return {
        runs: state.runs,
        times: state.times,
        questions: [],
        going: true,
        starting: where === "wactorz",
        stepped: step,
    };
}

/** Whether ``run`` is the panel's to step: the one going (the newest, as one goes at a time), asked to be. */
export function steppable(state: RunState, run: string): boolean {
    return state.going && state.stepped && state.runs.order.at(-1) === run;
}

/**
 * The state after the link said ``message``, at ``now`` (`Date.now()`);
 * anything it does not know leaves it as it was.
 */
export function heard(state: RunState, message: unknown, now: number): RunState {
    if (typeof message !== "object" || message === null) {
        return state;
    }
    const said = message as Readonly<Record<string, unknown>>;
    switch (said["type"]) {
        case "event":
            return withEvent(state, said["event"], now);
        case "question":
            return withQuestion(state, said, now);
        case "asked":
            return { ...state, questions: state.questions.filter(q => q.id !== said["id"]) };
        case "refused":
            return { ...state, going: false, starting: false, refused: refusalOf(said) };
        case "error":
            return { ...state, trouble: text(said["message"]) };
        default:
            return state;
    }
}

/**
 * Whether the link's ``message`` says that what the run was told reached it:
 * it went on (an event), or the server could not (an error); undefined for neither.
 */
export function reached(message: unknown): boolean | undefined {
    const type: unknown =
        typeof message === "object" && message !== null && "type" in message ? message.type : undefined;
    return type === "event" ? true : type === "error" ? false : undefined;
}

/** The state once the link is gone, at ``now``, ``why`` said: nothing more will come for a run going. */
export function lost(state: RunState, now: number, why: string): RunState {
    return {
        ...state,
        runs: cutOff(state.runs, "connection lost"),
        times: allEnded(state.times, now),
        going: false,
        starting: false,
        questions: [],
        trouble: why,
    };
}

function withEvent(state: RunState, payload: unknown, now: number): RunState {
    const event = readEvent(payload);
    if (event === undefined) {
        return state;
    }
    // What went wrong with a message is over once the run goes on.
    const { trouble: _trouble, ...rest } = state;
    const runs = follow(state.runs, event);
    const told = { ...rest, runs, times: clocked(state.times, runs, event, now), starting: false };
    return event.event === "done" ? { ...told, going: false, questions: [] } : told;
}

function withQuestion(state: RunState, said: Readonly<Record<string, unknown>>, now: number): RunState {
    const { id, options } = said;
    if (typeof id !== "string") {
        return state;
    }
    const picks = Array.isArray(options) ? options.filter((o): o is string => typeof o === "string") : [];
    const limit = said["timeout_s"];
    const question = {
        id,
        text: text(said["text"]),
        options: picks,
        context: text(said["context"]),
        ...(typeof limit === "number" ? { until: now + limit * 1000 } : {}),
    };
    return { ...state, questions: [...state.questions, question] };
}

function refusalOf(said: Readonly<Record<string, unknown>>): Refusal {
    const problems = Array.isArray(said["problems"])
        ? said["problems"].filter((p): p is string => typeof p === "string")
        : [];
    return { message: text(said["message"]), problems };
}

function text(value: unknown): string {
    return typeof value === "string" ? value : "";
}
