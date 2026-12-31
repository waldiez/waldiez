/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The tab: the flow agents running here, one drawn at a time with its runs
 * live, and the editor. The address names the one shown (`#/waldiez/<agent>`),
 * so a refresh or a shared link opens the same one; `#/waldiez/_edit` is the
 * editor, a name no flow agent can have.
 */
import { eventsTopic, type JsonObject } from "@waldiez/react";
import { useEffect, useMemo, useState, type ReactElement } from "react";

import { EditView } from "./EditView";
import { agentOf, FLOWS_ROUTE, readListing, type Listed } from "./flows";
import type { PanelHost } from "./host";
import type { Memory } from "./memory";
import { Relister } from "./relist";
import { Running, type Followed } from "./Running";
import { useHostScheme } from "./scheme";
import type { Started } from "./started";
import { useEdited } from "./useEdited";
import { useRuns } from "./useRuns";

/** The editor's place in the tab's address. */
export const EDIT = "_edit";

/** How often the list is read again while the tab is looked at. */
export const RELIST_EVERY_MS = 30_000;

type Loading =
    | { readonly state: "loading" }
    | { readonly state: "failed"; readonly error: string }
    | {
          readonly state: "listed";
          readonly flows: readonly Listed[];
          /** Why the latest reading failed, when it did: the flows shown are the reading before. */
          readonly unread?: string;
      };

export interface PanelAppProps {
    readonly host: PanelHost;
    /** What outlives this view of the tab; the page's own unless a test says otherwise. */
    readonly memory?: Memory;
}

export function PanelApp({ host, memory }: PanelAppProps): ReactElement {
    const [loading, setLoading] = useState<Loading>({ state: "loading" });
    const [route, setRoute] = useState<readonly string[]>(() => host.route());
    const { runs, started, latest, inputs, heard, keep, onStarted } = useRuns(host, memory);
    const editing = useEdited();
    const scheme = useHostScheme();

    const relister = useMemo(
        () =>
            new Relister({
                read: async () => {
                    const answer = await host.request(FLOWS_ROUTE);
                    if (!answer.ok) {
                        // A listing already shown stays, said to be out of date; only the first read blanks the tab.
                        setLoading(before =>
                            before.state === "listed"
                                ? { ...before, unread: answer.error }
                                : { state: "failed", error: answer.error },
                        );
                        return undefined;
                    }
                    const flows = readListing(answer.value);
                    setLoading(before => ({ state: "listed", flows: sameWhere(before, flows) }));
                    return flows.map(entry => entry.agent);
                },
                kept: agents => {
                    keep(agents);
                },
            }),
        [host, keep],
    );

    // An agent started, stopped or given another flow says nothing until it runs.
    useEffect(() => {
        const again = (): void => {
            if (document.visibilityState === "visible") {
                void relister.readNow();
            }
        };
        const reading = setInterval(again, RELIST_EVERY_MS);
        window.addEventListener("focus", again);
        return () => {
            clearInterval(reading);
            window.removeEventListener("focus", again);
        };
    }, [relister]);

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
                heard(agent, payload);
            }),
        [host, relister, heard],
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
    const { flows, unread } = loading;
    const asked = route[0];
    const inEditor = asked === EDIT;
    const shown = inEditor ? undefined : pick(flows, asked);
    return (
        <div className="wz-panel">
            {unread === undefined ? null : (
                <p className="wz-panel-unread" role="alert">
                    <span>The flows could not be read again ({unread}): these are as last read.</span>{" "}
                    <button type="button" onClick={() => void relister.readNow()}>
                        Try again
                    </button>
                </p>
            )}
            {editing.asking ? (
                <div className="wz-panel-asking" role="alert">
                    <span>The flow in the editor has changes not downloaded.</span>{" "}
                    <button type="button" onClick={editing.discard}>
                        Discard them
                    </button>{" "}
                    <button type="button" onClick={editing.stay}>
                        Keep editing
                    </button>
                </div>
            ) : null}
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
                    aria-current={inEditor ? "page" : undefined}
                    title="Make a flow, or change one: a file, or a copy of a flow running here"
                    onClick={() => {
                        host.navigate([EDIT]);
                    }}
                >
                    Editor
                    {editing.unkept ? (
                        <span className="wz-panel-unkept" aria-hidden="true" title="Changes not downloaded">
                            {" "}
                            •
                        </span>
                    ) : null}
                </button>
            </nav>
            {inEditor ? (
                <EditView
                    host={host}
                    edited={editing.edited}
                    onOpen={doc => {
                        editing.open(doc);
                    }}
                    onChange={editing.change}
                    onDownload={editing.downloaded}
                    colorMode={scheme}
                />
            ) : (
                <Shown
                    host={host}
                    entry={shown}
                    asked={asked}
                    runs={shown === undefined ? undefined : runs.get(shown.agent)}
                    started={started}
                    latest={latest}
                    onStarted={onStarted}
                    inputs={inputs}
                    onEdit={doc => {
                        editing.open(doc, () => {
                            host.navigate([EDIT]);
                        });
                    }}
                />
            )}
        </div>
    );
}

/** ``flows``, each as it was before when nothing in it changed: a flow drawn is not drawn anew. */
function sameWhere(before: Loading, flows: readonly Listed[]): readonly Listed[] {
    const had = new Map(before.state === "listed" ? before.flows.map(each => [each.agent, each]) : []);
    return flows.map(each => {
        const old = had.get(each.agent);
        return old !== undefined && JSON.stringify(old) === JSON.stringify(each) ? old : each;
    });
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
    started,
    latest,
    onStarted,
    inputs,
    onEdit,
}: {
    readonly host: PanelHost;
    readonly entry: Listed | undefined;
    readonly asked: string | undefined;
    readonly runs: Followed | undefined;
    /** The runs this tab started, whichever agent's. */
    readonly started: Started;
    /** The one started last. */
    readonly latest: string | undefined;
    readonly onStarted: (agent: string, run: string, stepped: boolean) => void;
    /** What is typed as each agent's next input. */
    readonly inputs: Map<string, string>;
    /** Opens a copy of a flow in the editor. */
    readonly onEdit: (doc: JsonObject) => void;
}): ReactElement {
    const scheme = useHostScheme();
    if (entry === undefined) {
        return asked === undefined ? (
            <p className="wz-panel-note">
                No flow runs on this wactorz yet. Make one in the Editor and download it; then run it here as
                an agent of its own (<code>waldiez export</code>, then start that agent), or spawn the flow
                runner with it, which runs a flow given as data. Each running flow gets a tab here.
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
            started={started}
            latest={latest}
            onStarted={(run, stepped) => {
                onStarted(entry.agent, run, stepped);
            }}
            typed={inputs.get(entry.agent) ?? ""}
            onTyped={input => {
                inputs.set(entry.agent, input);
            }}
            colorMode={scheme}
            onEdit={() => {
                onEdit(entry.doc);
            }}
        />
    );
}
