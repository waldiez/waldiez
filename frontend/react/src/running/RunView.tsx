/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow run from its host's page: its input (the flow's own example to start with), where it runs (here, or on a wactorz
 * started for it, which a flow asking actors needs), Start (and Run again), Step
 * through (the run held at its every stop until the reader says), Stop, the
 * questions waiting on the person, and the run drawn live (`FlowView`). The
 * flow is the one the editor had when Run was pressed; editing waits until
 * the reader goes back to it.
 */
import { useId, useState, type ReactElement } from "react";

import { FlowView, type ColorScheme, type Stepping } from "../canvas";
import { actorsAsked, type Flow } from "../flow";
import { exampleInput, inputHint } from "../run";
import type { RunState, Where } from "./state";

export interface RunViewProps {
    readonly flow: Flow;
    readonly state: RunState;
    /** Light or dark, as its page is: "system" (the default) follows the reader's setting. */
    readonly colorMode?: ColorScheme;
    readonly onStart: (input: string, where: Where, step: boolean) => void;
    readonly stepping: Stepping;
    readonly onAnswer: (id: string, answer: string) => void;
    readonly onStop: () => void;
    readonly onBack: () => void;
}

export function RunView({
    flow,
    state,
    colorMode = "system",
    onStart,
    stepping,
    onAnswer,
    onStop,
    onBack,
}: RunViewProps): ReactElement {
    // What the reader chose is kept here, across the runs: the form goes while one runs.
    const [input, setInput] = useState(() => exampleInput(flow));
    // Only wactorz runs the actors a flow asks: its runs go there.
    const [where, setWhere] = useState<Where>(() => (actorsAsked(flow).length > 0 ? "wactorz" : "here"));
    return (
        <section
            className="waldiez wz-run-view"
            data-color-mode={colorMode}
            aria-label={`Running ${flow.name}`}
        >
            <div className="wz-run-bar">
                {state.going ? (
                    <>
                        <span className="wz-run-going">
                            {state.starting ? "Starting wactorz…" : "Running · read-only"}
                        </span>
                        <button type="button" onClick={onStop}>
                            Stop run
                        </button>
                    </>
                ) : (
                    <StartForm
                        flow={flow}
                        again={state.runs.order.length > 0}
                        chosen={{ input, where }}
                        onChoose={(next: Chosen) => {
                            setInput(next.input);
                            setWhere(next.where);
                        }}
                        onStart={onStart}
                    />
                )}
                <button type="button" className="wz-run-back" disabled={state.going} onClick={onBack}>
                    Back to editing
                </button>
            </div>
            {state.refused === undefined ? null : (
                <div className="wz-run-refused" role="alert">
                    <Said prefix="Not run: " message={state.refused.message} />
                    {state.refused.problems.length === 0 ? null : (
                        <ul>
                            {state.refused.problems.map(problem => (
                                <li key={problem}>{problem}</li>
                            ))}
                        </ul>
                    )}
                </div>
            )}
            {state.trouble === undefined ? null : (
                <p className="wz-run-refused" role="alert">
                    {state.trouble}
                </p>
            )}
            <div className="wz-run-stage">
                <FlowView
                    flow={flow}
                    colorMode={colorMode}
                    runs={state.runs}
                    times={state.times}
                    questions={state.questions}
                    show={state.runs.order.at(-1)}
                    onAnswer={onAnswer}
                    stepping={stepping}
                />
            </div>
        </section>
    );
}

/** The next run's input and where it goes. */
interface Chosen {
    readonly input: string;
    readonly where: Where;
}

/** A message's first line; what follows it (wactorz's log, when it did not start) folded away. */
function Said({ prefix, message }: { readonly prefix: string; readonly message: string }): ReactElement {
    const [first = "", ...rest] = message.split("\n");
    return (
        <>
            <p>
                {prefix}
                {first}
            </p>
            {rest.length === 0 ? null : (
                <details className="wz-run-details">
                    <summary>Details</summary>
                    <pre>{rest.join("\n")}</pre>
                </details>
            )}
        </>
    );
}

function StartForm({
    flow,
    again,
    chosen,
    onChoose,
    onStart,
}: {
    readonly flow: Flow;
    /** Whether a run was made already. */
    readonly again: boolean;
    readonly chosen: Chosen;
    readonly onChoose: (chosen: Chosen) => void;
    readonly onStart: (input: string, where: Where, step: boolean) => void;
}): ReactElement {
    const inputId = useId();
    const whereId = useId();
    const { input, where } = chosen;
    const asks = actorsAsked(flow).length > 0;
    return (
        <form
            className="wz-run-start"
            onSubmit={event => {
                event.preventDefault();
                onStart(input, where, false);
            }}
        >
            <label htmlFor={inputId}>Input</label>
            <textarea
                id={inputId}
                rows={1}
                placeholder={inputHint(flow)}
                value={input}
                onChange={event => {
                    onChoose({ input: event.target.value, where });
                }}
            />
            <label htmlFor={whereId}>Run</label>
            <select
                id={whereId}
                value={where}
                title={asks ? "It asks wactorz actors, which run only on wactorz" : undefined}
                onChange={event => {
                    onChoose({ input, where: event.target.value as Where });
                }}
            >
                <option value="here" disabled={asks}>
                    here
                </option>
                <option value="wactorz">on a wactorz started for it</option>
            </select>
            <button type="submit">{again ? "Run again" : "Start"}</button>
            <button
                type="button"
                title="Start it paused, and go on a step at a time"
                onClick={() => {
                    onStart(input, where, true);
                }}
            >
                Step through
            </button>
        </form>
    );
}
