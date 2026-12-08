/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The tab: the flow agents running here, one drawn at a time with its runs
 * live, and the editor. The address names the one shown (`#/waldiez/<agent>`),
 * so a refresh or a shared link opens the same one; `#/waldiez/_edit` is the
 * editor, a name no flow agent can have.
 */
import { eventsTopic, follow, NO_RUNS, readEvent, type JsonObject, type Runs } from "@waldiez/react";
import { useCallback, useEffect, useMemo, useReducer, useState, type ReactElement } from "react";

import { EditView, firstEdited, type Edited } from "./EditView";
import { agentOf, FLOWS_ROUTE, readListing, type Listed } from "./flows";
import type { PanelHost } from "./host";
import { Relister } from "./relist";
import { Running } from "./Running";
import { useHostScheme } from "./scheme";

/** The editor's place in the tab's address. */
export const EDIT = "_edit";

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
    const [edited, setEdited] = useState<Edited>(firstEdited);
    const openDoc = useCallback((doc: JsonObject) => {
        setEdited(before => ({ doc, openings: before.openings + 1 }));
    }, []);
    const keepDoc = useCallback((doc: JsonObject) => {
        setEdited(before => (before.doc === doc ? before : { ...before, doc }));
    }, []);
    const scheme = useHostScheme();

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
    const asked = route[0];
    const editing = asked === EDIT;
    const shown = editing ? undefined : pick(flows, asked);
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
                <button
                    type="button"
                    className="wz-panel-edit"
                    aria-current={editing ? "page" : undefined}
                    onClick={() => {
                        host.navigate([EDIT]);
                    }}
                >
                    Edit a flow
                </button>
            </nav>
            {editing ? (
                <EditView
                    host={host}
                    edited={edited}
                    onOpen={openDoc}
                    onChange={keepDoc}
                    colorMode={scheme}
                />
            ) : (
                <Shown
                    host={host}
                    entry={shown}
                    asked={asked}
                    runs={shown === undefined ? undefined : runs.get(shown.agent)}
                    onEdit={doc => {
                        openDoc(doc);
                        host.navigate([EDIT]);
                    }}
                />
            )}
        </div>
    );
}

/** The flow agent the address names, or the first when it names none. */
function pick(flows: readonly Listed[], asked: string | undefined): Listed | undefined {
    return asked === undefined ? flows[0] : flows.find(entry => entry.agent === asked);
}

function Shown({
    host,
    entry,
    asked,
    runs,
    onEdit,
}: {
    readonly host: PanelHost;
    readonly entry: Listed | undefined;
    readonly asked: string | undefined;
    readonly runs: Runs | undefined;
    /** Opens a copy of a flow in the editor. */
    readonly onEdit: (doc: JsonObject) => void;
}): ReactElement {
    const scheme = useHostScheme();
    if (entry === undefined) {
        return asked === undefined ? (
            <p className="wz-panel-note">
                No flow is running here. A flow runs as a wactorz agent: export it, or spawn the flow runner
                with it. Edit a flow to make one.
            </p>
        ) : (
            <p className="wz-panel-note">No flow agent called {asked} runs here.</p>
        );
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
            onEdit={() => {
                onEdit(entry.doc);
            }}
        />
    );
}
