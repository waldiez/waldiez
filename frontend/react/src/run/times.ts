/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * When each run began and ended, by the host's own clock: events carry no
 * time, so whoever follows the runs times them as their events come.
 */
import type { RunEvent } from "./events";
import type { Runs } from "./state";

/** When a run was first heard of and last, in milliseconds since the epoch (`Date.now()`). */
export interface RunTimes {
    readonly began: number;
    /** Unset while it goes. */
    readonly ended?: number;
}

/**
 * The runs' times once ``event`` is heard at ``now``, given ``runs`` as `follow`
 * made them of it. A run is timed from its first event, and only when that is
 * the first it sent (numbered 1, or not numbered): one joined part way through
 * is not timed at all, rather than said to have gone for less than it has. Its
 * `done` ends it; a run no longer kept drops its times.
 */
export function clocked(
    times: ReadonlyMap<string, RunTimes>,
    runs: Runs,
    event: RunEvent,
    now: number,
): ReadonlyMap<string, RunTimes> {
    const kept = new Map([...times].filter(([run]) => runs.byId.has(run)));
    const first = event.seq === undefined || event.seq === 1;
    const timed = times.get(event.run) ?? (first ? { began: now } : undefined);
    if (timed === undefined || !runs.byId.has(event.run)) {
        return kept;
    }
    const ends = event.event === "done" && timed.ended === undefined;
    return kept.set(event.run, ends ? { ...timed, ended: now } : timed);
}

/** The times once nothing more will be heard (the connection is gone), at ``now``: every run going ends. */
export function allEnded(times: ReadonlyMap<string, RunTimes>, now: number): ReadonlyMap<string, RunTimes> {
    return new Map([...times].map(([run, timed]) => [run, { ended: now, ...timed }]));
}
