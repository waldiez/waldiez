/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a run waits on a person for, each question with the message it
 * answers: one of its options picked, or, with none, an answer in words.
 * The host asks and answers them (a flow agent's questions on wactorz, or a
 * run of its own); the view only shows them and says what was picked. Enter
 * sends words, and Shift+Enter starts a new line.
 *
 * An answer is what a person means to give, so a question never puts a key
 * meant for something else on one. The first asked takes the keyboard's focus
 * only when nothing outside the view has it, nor a field in it; and with
 * options to pick, the question takes it, never an option. A screen reader is
 * told of it either way.
 */
import { useEffect, useId, useRef, useState, type ReactElement } from "react";

import { elapsed } from "./RunFigures";
import { useNow } from "./useNow";

/** A question a person is asked. */
export interface Asked {
    readonly id: string;
    /** The run that asks it; none, or one not among the runs: shown with the run shown. */
    readonly run?: string;
    readonly text: string;
    /** The answers to pick from; none: in their own words. */
    readonly options: readonly string[];
    /** The message they are answering. */
    readonly context: string;
    /** When it is no longer waited on (`Date.now()`'s clock), where its host says. */
    readonly until?: number;
    /** Its answer is on its way: it takes no other. */
    readonly sent?: boolean;
}

export interface QuestionsProps {
    readonly questions: readonly Asked[] | undefined;
    /** Told each answer; with none, the questions are not shown (nothing could answer them). */
    readonly onAnswer: ((id: string, answer: string) => void) | undefined;
    /** Whose they are, when not the run's on show: said over them, and none takes the focus. */
    readonly from?: string;
}

export function Questions({ questions, onAnswer, from }: QuestionsProps): ReactElement | null {
    if (onAnswer === undefined || questions === undefined || questions.length === 0) {
        return null;
    }
    return (
        <div className="wz-questions">
            {from === undefined ? null : <p className="wz-questions-from">{from}</p>}
            {questions.map((question, index) => (
                <Question
                    key={question.id}
                    question={question}
                    onAnswer={onAnswer}
                    first={index === 0 && from === undefined}
                />
            ))}
        </div>
    );
}

/** Whether the keyboard is in use: outside ``view``, or typing in a field of it. */
function inUse(view: Element | null): boolean {
    const active = document.activeElement;
    if (active === null || active === document.body) {
        return false;
    }
    // A field in a shadow root is said as what holds it, which is outside the view.
    return view?.contains(active) !== true || active.matches("input, textarea, select");
}

function TimeLeft({ until }: { readonly until: number }): ReactElement {
    const now = useNow(true);
    return (
        <p className="wz-question-left" role="timer">
            {`Time left to answer: ${elapsed(until - now)}`}
        </p>
    );
}

function Question({
    question,
    onAnswer,
    first,
}: {
    readonly question: Asked;
    readonly onAnswer: (id: string, answer: string) => void;
    /** The first asked: it takes the focus as it becomes so, if nothing else is using it. */
    readonly first: boolean;
}): ReactElement {
    const wordsId = useId();
    const [words, setWords] = useState("");
    const { sent = false } = question;
    const formRef = useRef<HTMLFormElement>(null);
    // As it becomes the first asked (shown, or the one before it answered), not again after.
    useEffect(() => {
        const form = formRef.current;
        if (first && form !== null && !inUse(form.closest(".waldiez"))) {
            (form.querySelector("textarea") ?? form).focus();
        }
    }, [first]);
    const send = (): void => {
        if (words.trim() !== "" && !sent) {
            onAnswer(question.id, words);
        }
    };
    return (
        <form
            ref={formRef}
            className="wz-question"
            tabIndex={-1}
            aria-label={question.text}
            onSubmit={event => {
                event.preventDefault();
                send();
            }}
        >
            <p className="wz-question-text" role="alert">
                {question.text}
            </p>
            {question.until === undefined ? null : <TimeLeft until={question.until} />}
            {question.context === "" ? null : <blockquote>{question.context}</blockquote>}
            <div className="wz-question-answers">
                {question.options.length > 0 ? (
                    question.options.map(option => (
                        <button
                            key={option}
                            type="button"
                            disabled={sent}
                            onClick={() => {
                                onAnswer(question.id, option);
                            }}
                        >
                            {option}
                        </button>
                    ))
                ) : (
                    <>
                        <label htmlFor={wordsId} className="wz-visually-hidden">
                            Your answer
                        </label>
                        <textarea
                            id={wordsId}
                            rows={2}
                            value={words}
                            readOnly={sent}
                            placeholder="Your answer (Enter sends, Shift+Enter: a new line)"
                            onChange={event => {
                                setWords(event.target.value);
                            }}
                            onKeyDown={event => {
                                if (
                                    event.key === "Enter" &&
                                    !event.shiftKey &&
                                    !event.nativeEvent.isComposing
                                ) {
                                    event.preventDefault();
                                    send();
                                }
                            }}
                        />
                        <button type="submit" disabled={sent || words.trim() === ""}>
                            Answer
                        </button>
                    </>
                )}
                {sent ? <span role="status">Sending…</span> : null}
            </div>
        </form>
    );
}
