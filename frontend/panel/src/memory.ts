/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the tab remembers while the reader is elsewhere. The dashboard takes the
 * tab off the page for its Inbox or its Settings, and puts a new one back: the
 * runs followed and the inputs typed are kept in memory for it, and which runs
 * this tab started in the session's storage too, so a reload leaves none that
 * is held with nothing to let it go on.
 *
 * Nothing is heard meanwhile, so on coming back the runs started here are looked
 * up (`missed`): one still held is shown held, and one that ended is said to have.
 */
import type { RunEvent, RunOutcome } from "@waldiez/react";

import { recordedRoute, runRoute } from "./asking";
import type { PanelHost } from "./host";
import type { Followed } from "./Running";
import type { Started } from "./started";
import { sessionStore } from "./useEdited";

/** Each agent's runs seen here, by the agent's name. */
export type AllRuns = ReadonlyMap<string, Followed>;

export interface Memory {
    readonly runs: () => AllRuns;
    readonly keep: (runs: AllRuns) => void;
    /** What is typed as the next run's input, by agent. */
    readonly inputs: Map<string, string>;
}

/** Nothing remembered yet. */
export function newMemory(): Memory {
    let kept: AllRuns = new Map();
    return {
        runs: () => kept,
        keep: runs => {
            kept = runs;
        },
        inputs: new Map(),
    };
}

/** The page's: it lasts until the page is closed or loaded again. */
export const MEMORY = newMemory();

/** Where the runs started here are kept in session storage. */
export const STARTED_KEY = "waldiez:started";
/** How many are kept: the latest. */
const MOST_STARTED = 50;
/** Why a run that ended unseen is said to have ended. */
const UNSEEN = "it ended while this tab was not shown";

/** The runs this tab started, as kept. */
export function startedBefore(storage: Storage | null = sessionStore()): Started {
    try {
        const kept: unknown = JSON.parse(storage?.getItem(STARTED_KEY) ?? "[]");
        return new Map(Array.isArray(kept) ? kept.flatMap(startedOf) : []);
    } catch {
        return new Map();
    }
}

function startedOf(kept: unknown): [string, { agent: string; stepped: boolean }][] {
    if (!Array.isArray(kept)) {
        return [];
    }
    const [run, agent, stepped] = kept as unknown[];
    return typeof run === "string" && typeof agent === "string"
        ? [[run, { agent, stepped: stepped === true }]]
        : [];
}

/** Keeps which runs this tab started; storage that refuses keeps none. */
export function keepStarted(started: Started, storage: Storage | null = sessionStore()): void {
    const latest = [...started].slice(-MOST_STARTED);
    try {
        storage?.setItem(
            STARTED_KEY,
            JSON.stringify(latest.map(([run, { agent, stepped }]) => [run, agent, stepped])),
        );
    } catch {
        // They are known as long as the tab is shown then.
    }
}

/** What happened to the runs started here while nothing was heard: each agent with an event to follow. */
export async function missed(
    host: PanelHost,
    started: Started,
    runs: AllRuns,
): Promise<readonly { readonly agent: string; readonly payload: unknown }[]> {
    const going = [...started].flatMap(([run, { agent, stepped }]) => {
        const known = runs.get(agent)?.runs.byId.get(run);
        // One not followed (the page was loaded again) is worth showing only if it is held.
        const wanted = known === undefined ? stepped : known.ended === undefined;
        return wanted ? [{ run, agent, stepped, known: known !== undefined }] : [];
    });
    const recorded = new Map<string, Promise<ReadonlyMap<string, RunOutcome>>>();
    for (const { agent, known } of going) {
        if (known && !recorded.has(agent)) {
            recorded.set(agent, outcomes(host, agent));
        }
    }
    const found = await Promise.all(
        going.map(async ({ run, agent, stepped }) => {
            const payload = (stepped ? await held(host, agent, run) : undefined) ?? {
                ...ended(run, (await recorded.get(agent))?.get(run)),
            };
            return { agent, payload };
        }),
    );
    return found.filter(({ payload }) => "event" in payload);
}

/** The run's pause, as its event says it, if it is held now. */
async function held(host: PanelHost, agent: string, run: string): Promise<object | undefined> {
    const answer = await host.request(runRoute(agent, run));
    const paused = answer.ok ? fieldOf(answer.value, "paused") : undefined;
    return typeof paused === "object" && paused !== null ? { ...paused, event: "paused", run } : undefined;
}

/** How each of the agent's recorded runs ended. */
async function outcomes(host: PanelHost, agent: string): Promise<ReadonlyMap<string, RunOutcome>> {
    const answer = await host.request(recordedRoute(agent));
    const runs = fieldOf(answer.ok ? answer.value : undefined, "runs");
    return new Map(
        (Array.isArray(runs) ? runs : []).flatMap((item: unknown): [string, RunOutcome][] => {
            const run = fieldOf(item, "run");
            const outcome = fieldOf(item, "outcome");
            return typeof run === "string" && isOutcome(outcome) ? [[run, outcome]] : [];
        }),
    );
}

/** The end of a run nobody saw end, as its event would say it; nothing for one not known to have. */
function ended(run: string, outcome: RunOutcome | undefined): object {
    return outcome === undefined
        ? {}
        : ({
              event: "done",
              run,
              outcome,
              conversation: null,
              reason: UNSEEN,
              output: null,
              total_cost_usd: null,
          } satisfies RunEvent);
}

function isOutcome(value: unknown): value is RunOutcome {
    return value === "success" || value === "failure" || value === "error" || value === "stopped";
}

function fieldOf(value: unknown, key: string): unknown {
    return typeof value === "object" && value !== null ? (value as Record<string, unknown>)[key] : undefined;
}
