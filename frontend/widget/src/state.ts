/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The widget's synced traits read into what `FlowView` takes: the events
 * followed into runs, the times by run, the questions open. Each item that is
 * not what it should be is left out.
 */
import { follow, NO_RUNS, readEvent, type Asked, type Runs, type RunTimes } from "@waldiez/react";

/** The runs the events tell, in order. */
export function runsOf(events: unknown): Runs {
    const told = Array.isArray(events) ? (events as unknown[]) : [];
    return told.reduce<Runs>((runs, payload) => {
        const event = readEvent(payload);
        return event === undefined ? runs : follow(runs, event);
    }, NO_RUNS);
}

/** The runs' times by run id: a start, and an end once over, in milliseconds. */
export function timesOf(times: unknown): ReadonlyMap<string, RunTimes> {
    const entries = isObject(times) ? Object.entries(times) : [];
    return new Map(
        entries.flatMap(([run, timed]): [string, RunTimes][] => {
            if (!isObject(timed) || typeof timed["began"] !== "number") {
                return [];
            }
            const ended = timed["ended"];
            const began = timed["began"];
            return [[run, typeof ended === "number" ? { began, ended } : { began }]];
        }),
    );
}

/** The questions open. */
export function questionsOf(questions: unknown): Asked[] {
    const open = Array.isArray(questions) ? (questions as unknown[]) : [];
    return open.flatMap((item): Asked[] => {
        if (!isObject(item)) {
            return [];
        }
        const { id, run, text, options, context } = item;
        if (typeof id !== "string" || typeof text !== "string" || !Array.isArray(options)) {
            return [];
        }
        return [
            {
                id,
                text,
                options: (options as unknown[]).filter(o => typeof o === "string"),
                context: typeof context === "string" ? context : "",
                ...(typeof run === "string" ? { run } : {}),
            },
        ];
    });
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
