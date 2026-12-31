/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Every flow agent's runs as the tab has them: followed by their events, kept while the
 * tab is not shown (`memory.ts`), and what those started here did meanwhile looked up.
 */
import { clocked, follow, NO_RUNS, readEvent } from "@waldiez/react";
import { useCallback, useEffect, useReducer, useState } from "react";

import type { PanelHost } from "./host";
import { keepStarted, MEMORY, missed, startedBefore, type AllRuns, type Memory } from "./memory";
import type { Followed } from "./Running";
import type { Started } from "./started";

const NOTHING_FOLLOWED: Followed = { runs: NO_RUNS, times: new Map() };

type Change =
    | { readonly kind: "event"; readonly agent: string; readonly payload: unknown; readonly at: number }
    /** What a run did unheard, looked up: nothing to one heard to end since. */
    | { readonly kind: "missed"; readonly agent: string; readonly payload: unknown; readonly at: number }
    | { readonly kind: "keep"; readonly agents: ReadonlySet<string> };

function changed(all: AllRuns, change: Change): AllRuns {
    if (change.kind === "keep") {
        return new Map([...all].filter(([agent]) => change.agents.has(agent)));
    }
    const event = readEvent(change.payload);
    if (event === undefined) {
        return all;
    }
    const before = all.get(change.agent) ?? NOTHING_FOLLOWED;
    if (change.kind === "missed" && before.runs.byId.get(event.run)?.ended !== undefined) {
        return all;
    }
    const runs = follow(before.runs, event);
    return new Map(all).set(change.agent, { runs, times: clocked(before.times, runs, event, change.at) });
}

export interface TabRuns {
    readonly runs: AllRuns;
    /** The runs this tab started, whichever agent's. */
    readonly started: Started;
    /** The one started last, on show until the reader picks another. */
    readonly latest: string | undefined;
    /** What is typed as each agent's next input. */
    readonly inputs: Map<string, string>;
    /** Follows what ``agent`` published. */
    readonly heard: (agent: string, payload: unknown) => void;
    /** Forgets the runs of any agent but ``agents``. */
    readonly keep: (agents: ReadonlySet<string>) => void;
    readonly onStarted: (agent: string, run: string, stepped: boolean) => void;
}

export function useRuns(host: PanelHost, memory: Memory = MEMORY): TabRuns {
    const [runs, dispatch] = useReducer(changed, undefined, () => memory.runs());
    const [started, setStarted] = useState<Started>(() => startedBefore());
    const [latest, setLatest] = useState<string>();
    useEffect(() => {
        memory.keep(runs);
    }, [memory, runs]);
    useEffect(() => {
        keepStarted(started);
    }, [started]);
    useEffect(() => {
        // What was started before this view of the tab, and not heard of while there was none.
        void missed(host, startedBefore(), memory.runs()).then(found => {
            for (const { agent, payload } of found) {
                dispatch({ kind: "missed", agent, payload, at: Date.now() });
            }
        });
    }, [host, memory]);
    const heard = useCallback((agent: string, payload: unknown) => {
        dispatch({ kind: "event", agent, payload, at: Date.now() });
    }, []);
    const keep = useCallback((agents: ReadonlySet<string>) => {
        dispatch({ kind: "keep", agents });
    }, []);
    const onStarted = useCallback((agent: string, run: string, stepped: boolean) => {
        setStarted(before => new Map(before).set(run, { agent, stepped }));
        setLatest(run);
    }, []);
    return { runs, started, latest, inputs: memory.inputs, heard, keep, onStarted };
}
