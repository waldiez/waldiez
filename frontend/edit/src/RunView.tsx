/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow run from the page: its input, where it runs (here, or on a wactorz
 * started for it, which a flow asking actors needs), Start (and Run again), Stop, the
 * questions waiting on the person, and the run drawn live (`FlowView`). The
 * flow is the one the editor had when Run was pressed; editing waits until
 * the reader goes back to it.
 */
import { actorsAsked, FlowView, type Flow } from "@waldiez/react";
import { useId, useState, type ReactElement } from "react";

import type { Asked, RunState, Where } from "./runState";

export interface RunViewProps {
    readonly flow: Flow;
    readonly state: RunState;
    readonly onStart: (input: string, where: Where) => void;
    readonly onAnswer: (id: string, answer: string) => void;
    readonly onStop: () => void;
    readonly onBack: () => void;
}

export function RunView({ flow, state, onStart, onAnswer, onStop, onBack }: RunViewProps): ReactElement {
    // What the reader chose is kept here, across the runs: the form goes while one runs.
    const [input, setInput] = useState("");
    // Only wactorz runs the actors a flow asks: its runs go there.
    const [where, setWhere] = useState<Where>(() => (actorsAsked(flow).length > 0 ? "wactorz" : "here"));
    return (
        <section className="wz-run-view" aria-label={`Running ${flow.name}`}>
            <div className="wz-run-bar">
                {state.going ? (
                    <>
                        <span className="wz-run-going">
                            {state.starting ? "Starting wactorz…" : "Running…"}
                        </span>
                        <button type="button" onClick={onStop}>
                            Stop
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
                    <p>Not run: {state.refused.message}</p>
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
            {state.questions.map(question => (
                <Question key={question.id} question={question} onAnswer={onAnswer} />
            ))}
            <div className="wz-run-stage">
                <FlowView flow={flow} runs={state.runs} />
            </div>
        </section>
    );
}

/** The next run's input and where it goes. */
interface Chosen {
    readonly input: string;
    readonly where: Where;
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
    readonly onStart: (input: string, where: Where) => void;
}): ReactElement {
    const inputId = useId();
    const whereId = useId();
    const { input, where } = chosen;
    const asks = actorsAsked(flow).length > 0;
    const takes = required(flow);
    return (
        <form
            className="wz-run-start"
            onSubmit={event => {
                event.preventDefault();
                onStart(input, where);
            }}
        >
            <label htmlFor={inputId}>Input</label>
            <textarea
                id={inputId}
                rows={1}
                placeholder={
                    takes.length === 0 ? "text, a JSON object, or nothing" : `takes ${takes.join(", ")}`
                }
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
        </form>
    );
}

function Question({
    question,
    onAnswer,
}: {
    readonly question: Asked;
    readonly onAnswer: (id: string, answer: string) => void;
}): ReactElement {
    const wordsId = useId();
    const [words, setWords] = useState("");
    return (
        <form
            className="wz-run-question"
            aria-label={question.text}
            onSubmit={event => {
                event.preventDefault();
                onAnswer(question.id, words);
            }}
        >
            <p className="wz-run-asked">{question.text}</p>
            {question.context === "" ? null : <blockquote>{question.context}</blockquote>}
            {question.options.length > 0 ? (
                <div className="wz-run-options">
                    {question.options.map(option => (
                        <button
                            key={option}
                            type="button"
                            onClick={() => {
                                onAnswer(question.id, option);
                            }}
                        >
                            {option}
                        </button>
                    ))}
                </div>
            ) : (
                <div className="wz-run-options">
                    <label htmlFor={wordsId}>Your answer</label>
                    <textarea
                        id={wordsId}
                        rows={2}
                        value={words}
                        onChange={event => {
                            setWords(event.target.value);
                        }}
                    />
                    <button type="submit">Answer</button>
                </div>
            )}
        </form>
    );
}

/** The input properties the flow requires, by name. */
function required(flow: Flow): string[] {
    const names = flow.agent.input_schema?.["required"];
    return Array.isArray(names) ? names.filter((n): n is string => typeof n === "string") : [];
}
