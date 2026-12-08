/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page's runs, as the run socket tells them (`waldiez/edit/runs.py`): the
 * events the live canvas follows, the questions waiting on the person, and why
 * a run did not start. A pure reducer, as the library's `follow` is.
 */
import { follow, NO_RUNS, readEvent, type Runs } from "@waldiez/react";

/** A question a person is asked: pick one of ``options``, or with none, answer in words. */
export interface Asked {
    readonly id: string;
    readonly text: string;
    readonly options: readonly string[];
    /** The message they are answering. */
    readonly context: string;
}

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
    readonly refused?: Refusal;
    /** What the server could not take, or that the socket is gone. */
    readonly trouble?: string;
}

export const NOTHING_RUN: RunState = { runs: NO_RUNS, questions: [], going: false };

/** The state once a run is asked for: going, with nothing refused yet. */
export function asked(state: RunState): RunState {
    return { runs: state.runs, questions: [], going: true };
}

/** The state after the socket said ``message``; anything it does not know leaves it as it was. */
export function heard(state: RunState, message: unknown): RunState {
    if (typeof message !== "object" || message === null) {
        return state;
    }
    const said = message as Readonly<Record<string, unknown>>;
    switch (said["type"]) {
        case "event":
            return withEvent(state, said["event"]);
        case "question":
            return withQuestion(state, said);
        case "asked":
            return { ...state, questions: state.questions.filter(q => q.id !== said["id"]) };
        case "refused":
            return { ...state, going: false, refused: refusalOf(said) };
        case "error":
            return { ...state, trouble: text(said["message"]) };
        default:
            return state;
    }
}

/** The state once the socket is gone: nothing more will come for a run going. */
export function lost(state: RunState): RunState {
    return {
        ...state,
        going: false,
        questions: [],
        trouble: "The connection to waldiez edit was lost: is it still running?",
    };
}

function withEvent(state: RunState, payload: unknown): RunState {
    const event = readEvent(payload);
    if (event === undefined) {
        return state;
    }
    const runs = follow(state.runs, event);
    return event.event === "done" ? { ...state, runs, going: false, questions: [] } : { ...state, runs };
}

function withQuestion(state: RunState, said: Readonly<Record<string, unknown>>): RunState {
    const { id, options } = said;
    if (typeof id !== "string") {
        return state;
    }
    const picks = Array.isArray(options) ? options.filter((o): o is string => typeof o === "string") : [];
    const question = { id, text: text(said["text"]), options: picks, context: text(said["context"]) };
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
