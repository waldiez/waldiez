/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * One flow agent, drawn with its runs live: a run started here on what is
 * typed, and the questions its runs wait on a person for, answered here. Its
 * questions are read every `ASK_EVERY_MS` while a run of it seen here is going,
 * and every `IDLE_ASK_EVERY_MS` otherwise: a run this tab did not see start (it
 * was opened, or reloaded, since) may be waiting on a person all the same. A run
 * not heard from for `QUIET_AFTER_MS` counts as going no more: its end may have
 * been missed (the tab was asleep), or it waits on a person, whose question is shown.
 * A run started here can be stopped here, and stepped when "Step through" started
 * it, while this tab is open: one a message started is wactorz's, never held, and
 * the route says so for any other. A question of a run
 * seen to end is not shown: wactorz keeps it open, but no answer to it is used.
 */
import {
    FlowView,
    givenInput,
    inputHint,
    type ColorScheme,
    type Flow,
    type Runs,
    type RunTimes,
} from "@waldiez/react";
import { useEffect, useId, useRef, useState, type ReactElement } from "react";

import {
    answerOf,
    debugRoute,
    posted,
    QUESTIONS_ROUTE,
    readOpen,
    runsRoute,
    startedRun,
    type Open,
} from "./asking";
import type { PanelHost } from "./host";
import { useStarted, type Started } from "./started";

/** How often the questions are read while a run is going. */
export const ASK_EVERY_MS = 1500;
/** How often they are read while no run seen here is. */
export const IDLE_ASK_EVERY_MS = 10_000;
/** How long a run is heard nothing from before it counts as going no more. */
export const QUIET_AFTER_MS = 60_000;

/** An agent's runs as its events tell them, and when each began and ended by this tab's clock. */
export interface Followed {
    readonly runs: Runs;
    readonly times: ReadonlyMap<string, RunTimes>;
}

export interface RunningProps {
    readonly host: PanelHost;
    readonly agent: string;
    readonly flow: Flow;
    readonly runs: Followed | undefined;
    /** The runs this tab started, kept by whoever shows this. */
    readonly started: Started;
    /** The run started here last: on show until the reader picks another. */
    readonly latest?: string | undefined;
    /** Told each run started here, and whether it is to be stepped. */
    readonly onStarted: (run: string, stepped: boolean) => void;
    /** The input typed before, when this was last shown. */
    readonly typed: string;
    /** Told the input as it is typed. */
    readonly onTyped: (input: string) => void;
    readonly colorMode: ColorScheme;
    /** How often the questions are read while a run is going. */
    readonly askEveryMs?: number;
    /** How often they are read otherwise. */
    readonly idleAskEveryMs?: number;
    /** How long the runs are heard nothing from before none counts as going. */
    readonly quietAfterMs?: number;
    /** Opens a copy of the agent's flow in the editor. */
    readonly onEdit: () => void;
}

export function Running({
    host,
    agent,
    flow,
    runs: followed,
    started,
    latest,
    onStarted,
    typed,
    onTyped,
    colorMode,
    askEveryMs = ASK_EVERY_MS,
    idleAskEveryMs = IDLE_ASK_EVERY_MS,
    quietAfterMs = QUIET_AFTER_MS,
    onEdit,
}: RunningProps): ReactElement {
    const inputId = useId();
    const [input, setInput] = useState(typed);
    const [trouble, setTrouble] = useState<string>();
    const [open, setOpen] = useState<readonly Open[]>([]);
    /** The questions whose answer is on its way. */
    const [sent, setSent] = useState<ReadonlySet<string>>(() => new Set());
    const runs = followed?.runs;
    // The runs as they were when they fell quiet: each event makes new ones.
    const [quiet, setQuiet] = useState<Runs>();
    useEffect(() => {
        const falling = setTimeout(() => {
            setQuiet(runs);
        }, quietAfterMs);
        return () => {
            clearTimeout(falling);
        };
    }, [runs, quietAfterMs]);
    const going =
        runs !== undefined && runs !== quiet && [...runs.byId.values()].some(run => run.ended === undefined);

    const every = going ? askEveryMs : idleAskEveryMs;
    useEffect(() => {
        const read = (): void => {
            void host.request(QUESTIONS_ROUTE).then(answer => {
                if (answer.ok) {
                    setOpen(readOpen(answer.value, agent));
                }
            });
        };
        read();
        const reading = setInterval(read, every);
        return () => {
            clearInterval(reading);
        };
    }, [every, host, agent]);

    const start = async (step: boolean): Promise<void> => {
        setTrouble(undefined);
        const body = JSON.stringify({ input: givenInput(input) });
        const answer = await host.request((step ? debugRoute : runsRoute)(agent), posted(body));
        if (!answer.ok) {
            setTrouble(`Not run: ${answer.error}`);
            return;
        }
        const run = startedRun(answer.value);
        if (run !== undefined) {
            onStarted(run, step);
        }
    };

    const { stop, stepping } = useStarted(host, agent, started, setTrouble);

    /** The same, known at once: a second press may come before the page is drawn again. */
    const sendingRef = useRef(new Set<string>());

    const reply = async (id: string, given: string): Promise<void> => {
        if (sendingRef.current.has(id)) {
            return;
        }
        sendingRef.current.add(id);
        // The question answered is one shown, so one open.
        for (const question of open.filter(q => q.id === id)) {
            const { path, body } = answerOf(question, given);
            setTrouble(undefined);
            setSent(before => new Set(before).add(id));
            const answer = await host.request(path, posted(body));
            setSent(before => new Set([...before].filter(each => each !== id)));
            sendingRef.current.delete(id);
            if (answer.ok) {
                setOpen(before => before.filter(q => q.id !== id));
            } else {
                setTrouble(`Not answered: ${answer.error}`);
            }
        }
    };

    return (
        <div className="wz-panel-running">
            <form
                className="wz-panel-start"
                onSubmit={event => {
                    event.preventDefault();
                    void start(false);
                }}
            >
                <label htmlFor={inputId}>Input</label>
                <textarea
                    id={inputId}
                    rows={1}
                    placeholder={inputHint(flow)}
                    value={input}
                    onChange={event => {
                        setInput(event.target.value);
                        onTyped(event.target.value);
                    }}
                />
                <button type="submit" className="wz-panel-primary">
                    Run
                </button>
                <button
                    type="button"
                    title="Start it paused, and go on a step at a time"
                    onClick={() => {
                        void start(true);
                    }}
                >
                    Step through
                </button>
                <button
                    type="button"
                    title="Opens this flow in the Editor, to change and download; what runs here stays as it is"
                    onClick={onEdit}
                >
                    Open a copy in the editor
                </button>
                {trouble === undefined ? null : (
                    <span className="wz-panel-trouble" role="alert">
                        {trouble}
                    </span>
                )}
            </form>
            <div className="wz-panel-stage">
                <FlowView
                    flow={flow}
                    colorMode={colorMode}
                    {...(followed === undefined ? {} : { runs: followed.runs, times: followed.times })}
                    show={latest}
                    stop={stop}
                    stepping={stepping}
                    questions={open
                        .filter(q => q.run === undefined || runs?.byId.get(q.run)?.ended === undefined)
                        .map(q => (sent.has(q.id) ? { ...q, sent: true } : q))}
                    onAnswer={(id, given) => void reply(id, given)}
                />
            </div>
        </div>
    );
}
