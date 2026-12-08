/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow run from the page: its input, Start (and Run again), Stop, the
 * questions waiting on the person, and the run drawn live (`FlowView`). The
 * flow is the one the editor had when Run was pressed; editing waits until
 * the reader goes back to it.
 */
import { FlowView, type Flow } from "@waldiez/react";
import { useId, useState, type ReactElement } from "react";

import type { Asked, RunState } from "./runState";

export interface RunViewProps {
    readonly flow: Flow;
    readonly state: RunState;
    readonly onStart: (input: string) => void;
    readonly onAnswer: (id: string, answer: string) => void;
    readonly onStop: () => void;
    readonly onBack: () => void;
}

export function RunView({ flow, state, onStart, onAnswer, onStop, onBack }: RunViewProps): ReactElement {
    const inputId = useId();
    const [input, setInput] = useState("");
    const takes = required(flow);
    return (
        <section className="wz-run-view" aria-label={`Running ${flow.name}`}>
            <div className="wz-run-bar">
                {state.going ? (
                    <>
                        <span className="wz-run-going">Running…</span>
                        <button type="button" onClick={onStop}>
                            Stop
                        </button>
                    </>
                ) : (
                    <form
                        className="wz-run-start"
                        onSubmit={event => {
                            event.preventDefault();
                            onStart(input);
                        }}
                    >
                        <label htmlFor={inputId}>Input</label>
                        <textarea
                            id={inputId}
                            rows={1}
                            placeholder={
                                takes.length === 0
                                    ? "text, a JSON object, or nothing"
                                    : `takes ${takes.join(", ")}`
                            }
                            value={input}
                            onChange={event => {
                                setInput(event.target.value);
                            }}
                        />
                        <button type="submit">{state.runs.order.length === 0 ? "Start" : "Run again"}</button>
                    </form>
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
