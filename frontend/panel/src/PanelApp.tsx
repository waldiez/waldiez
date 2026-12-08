/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The tab: the flow agents running here, one drawn at a time with its runs
 * live. The address names the one shown (`#/waldiez/<agent>`), so a refresh or
 * a shared link opens the same one.
 */
import { eventsTopic, follow, NO_RUNS, readEvent, type Runs } from "@waldiez/react";
import { useEffect, useMemo, useReducer, useState, type ReactElement } from "react";

import { agentOf, FLOWS_ROUTE, readListing, type Listed } from "./flows";
import type { PanelHost } from "./host";
import { Relister } from "./relist";
import { Running } from "./Running";
import { useHostScheme } from "./scheme";

type Loading =
    | { readonly state: "loading" }
    | { readonly state: "failed"; readonly error: string }
    | { readonly state: "listed"; readonly flows: readonly Listed[] };

/** Every flow agent's runs, by agent. */
type AllRuns = ReadonlyMap<string, Runs>;

type Change =
    | { readonly kind: "event"; readonly agent: string; readonly payload: unknown }
    | { readonly kind: "keep"; readonly agents: ReadonlySet<string> };

function changed(all: AllRuns, change: Change): AllRuns {
    if (change.kind === "keep") {
        return new Map([...all].filter(([agent]) => change.agents.has(agent)));
    }
    const event = readEvent(change.payload);
    if (event === undefined) {
        return all;
    }
    return new Map(all).set(change.agent, follow(all.get(change.agent) ?? NO_RUNS, event));
}

export function PanelApp({ host }: { readonly host: PanelHost }): ReactElement {
    const [loading, setLoading] = useState<Loading>({ state: "loading" });
    const [route, setRoute] = useState<readonly string[]>(() => host.route());
    const [runs, dispatch] = useReducer(changed, new Map<string, Runs>());

    const relister = useMemo(
        () =>
            new Relister({
                read: async () => {
                    const answer = await host.request(FLOWS_ROUTE);
                    if (!answer.ok) {
                        setLoading({ state: "failed", error: answer.error });
                        return undefined;
                    }
                    const flows = readListing(answer.value);
                    setLoading({ state: "listed", flows });
                    return flows.map(entry => entry.agent);
                },
                kept: agents => {
                    dispatch({ kind: "keep", agents });
                },
            }),
        [host],
    );

    useEffect(() => {
        void relister.readNow();
        const stop = host.onRoute(path => {
            setRoute(path);
        });
        return () => {
            stop();
            relister.stop();
        };
    }, [host, relister]);

    useEffect(
        () =>
            host.subscribe(eventsTopic("+"), (topic, payload) => {
                const agent = agentOf(topic);
                if (agent === undefined) {
                    return;
                }
                relister.heard(agent);
                dispatch({ kind: "event", agent, payload });
            }),
        [host, relister],
    );

    if (loading.state === "loading") {
        return <p className="wz-panel-note">Reading the flows running here…</p>;
    }
    if (loading.state === "failed") {
        return (
            <div className="wz-panel-note" role="alert">
                <p>The flows could not be read: {loading.error}</p>
                <button type="button" onClick={() => void relister.readNow()}>
                    Try again
                </button>
            </div>
        );
    }
    const { flows } = loading;
    if (flows.length === 0) {
        return (
            <p className="wz-panel-note">
                No flow is running here. A flow runs as a wactorz agent: export it, or spawn the flow runner
                with it.
            </p>
        );
    }
    const asked = route[0];
    const shown = asked === undefined ? flows[0] : flows.find(entry => entry.agent === asked);
    return (
        <div className="wz-panel">
            <nav className="wz-panel-tabs" aria-label="Flow agents">
                {flows.map(entry => (
                    <button
                        key={entry.agent}
                        type="button"
                        aria-current={entry === shown ? "page" : undefined}
                        onClick={() => {
                            host.navigate([entry.agent]);
                        }}
                    >
                        {entry.agent}
                        {entry.ok ? null : " (not a flow)"}
                    </button>
                ))}
            </nav>
            <Shown
                host={host}
                entry={shown}
                asked={asked}
                runs={shown === undefined ? undefined : runs.get(shown.agent)}
            />
        </div>
    );
}

function Shown({
    host,
    entry,
    asked,
    runs,
}: {
    readonly host: PanelHost;
    readonly entry: Listed | undefined;
    readonly asked: string | undefined;
    readonly runs: Runs | undefined;
}): ReactElement {
    const scheme = useHostScheme();
    if (entry === undefined) {
        return <p className="wz-panel-note">No flow agent called {asked} runs here.</p>;
    }
    if (!entry.ok) {
        return (
            <section className="wz-panel-note" aria-label={`${entry.agent}: not a flow`}>
                <p>The flow {entry.agent} runs is not one this tab can draw:</p>
                <ul>
                    {entry.problems.map(problem => (
                        <li key={`${problem.pointer}\n${problem.message}`}>
                            <code>{problem.pointer === "" ? "/" : problem.pointer}</code> {problem.message}
                        </li>
                    ))}
                </ul>
            </section>
        );
    }
    // Keyed by the agent, so what is typed and asked for one is not shown for another.
    return (
        <Running
            key={entry.agent}
            host={host}
            agent={entry.agent}
            flow={entry.flow}
            runs={runs}
            colorMode={scheme}
        />
    );
}
