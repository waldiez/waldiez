/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The tab: the flow agents running here, one drawn at a time with its runs
 * live. The address names the one shown (`#/waldiez/<agent>`), so a refresh or
 * a shared link opens the same one.
 */
import { eventsTopic, FlowView, follow, NO_RUNS, readEvent, sequence, type Runs } from "@waldiez/react";
import { useCallback, useEffect, useReducer, useRef, useState, type ReactElement } from "react";

import { agentOf, FLOWS_ROUTE, readListing, type Listed } from "./flows";
import type { PanelHost } from "./host";
import { useHostScheme } from "./scheme";

type Loading =
    | { readonly state: "loading" }
    | { readonly state: "failed"; readonly error: string }
    | { readonly state: "listed"; readonly flows: readonly Listed[] };

/** Every flow agent's runs, by agent. */
type AllRuns = ReadonlyMap<string, Runs>;

interface Followed {
    readonly agent: string;
    readonly payload: unknown;
    readonly sequence: readonly string[];
}

function withEvent(all: AllRuns, { agent, payload, sequence: order }: Followed): AllRuns {
    const event = readEvent(payload);
    if (event === undefined) {
        return all;
    }
    return new Map(all).set(agent, follow(all.get(agent) ?? NO_RUNS, event, order));
}

export function PanelApp({ host }: { readonly host: PanelHost }): ReactElement {
    const [loading, setLoading] = useState<Loading>({ state: "loading" });
    const [route, setRoute] = useState<readonly string[]>(() => host.route());
    const [runs, dispatch] = useReducer(withEvent, new Map<string, Runs>());
    const listedRef = useRef<readonly Listed[]>([]);

    const load = useCallback(async (): Promise<void> => {
        const answer = await host.request(FLOWS_ROUTE);
        if (answer.ok) {
            listedRef.current = readListing(answer.value);
            setLoading({ state: "listed", flows: listedRef.current });
        } else {
            setLoading({ state: "failed", error: answer.error });
        }
    }, [host]);

    useEffect(() => {
        void load();
        return host.onRoute(path => {
            setRoute(path);
        });
    }, [host, load]);

    useEffect(
        () =>
            host.subscribe(eventsTopic("+"), (topic, payload) => {
                const agent = agentOf(topic);
                if (agent === undefined) {
                    return;
                }
                const known = listedRef.current.find(entry => entry.agent === agent);
                // An agent started since the list was read: read it again.
                if (known === undefined) {
                    void load();
                }
                const order = known?.ok === true ? sequence(known.flow.agent) : [];
                dispatch({ agent, payload, sequence: order });
            }),
        [host, load],
    );

    if (loading.state === "loading") {
        return <p className="wz-panel-note">Reading the flows running here…</p>;
    }
    if (loading.state === "failed") {
        return (
            <div className="wz-panel-note" role="alert">
                <p>The flows could not be read: {loading.error}</p>
                <button type="button" onClick={() => void load()}>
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
                entry={shown}
                asked={asked}
                runs={shown === undefined ? undefined : runs.get(shown.agent)}
            />
        </div>
    );
}

function Shown({
    entry,
    asked,
    runs,
}: {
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
    return (
        <div className="wz-panel-stage">
            <FlowView flow={entry.flow} colorMode={scheme} {...(runs === undefined ? {} : { runs })} />
        </div>
    );
}
