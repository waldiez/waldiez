/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a run waits on a person for, each question with the message it
 * answers: one of its options picked, or, with none, an answer in words.
 * The host asks and answers them (a flow agent's questions on wactorz, or a
 * run of its own); the view only shows them and says what was picked. The
 * first takes the keyboard's focus as it is asked; Enter sends words, and
 * Shift+Enter starts a new line.
 */
import { useEffect, useId, useRef, useState, type ReactElement } from "react";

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
}

export interface QuestionsProps {
    readonly questions: readonly Asked[] | undefined;
    /** Told each answer; with none, the questions are not shown (nothing could answer them). */
    readonly onAnswer: ((id: string, answer: string) => void) | undefined;
}

export function Questions({ questions, onAnswer }: QuestionsProps): ReactElement | null {
    if (onAnswer === undefined || questions === undefined || questions.length === 0) {
        return null;
    }
    return (
        <div className="wz-questions">
            {questions.map((question, index) => (
                <Question key={question.id} question={question} onAnswer={onAnswer} first={index === 0} />
            ))}
        </div>
    );
}

function Question({
    question,
    onAnswer,
    first,
}: {
    readonly question: Asked;
    readonly onAnswer: (id: string, answer: string) => void;
    /** The first asked: it takes the focus as it becomes so. */
    readonly first: boolean;
}): ReactElement {
    const wordsId = useId();
    const [words, setWords] = useState("");
    const formRef = useRef<HTMLFormElement>(null);
    // As it becomes the first asked (shown, or the one before it answered), not again after.
    useEffect(() => {
        if (first) {
            formRef.current?.querySelector<HTMLElement>("textarea, button")?.focus();
        }
    }, [first]);
    const send = (): void => {
        if (words.trim() !== "") {
            onAnswer(question.id, words);
        }
    };
    return (
        <form
            ref={formRef}
            className="wz-question"
            aria-label={question.text}
            onSubmit={event => {
                event.preventDefault();
                send();
            }}
        >
            <p className="wz-question-text">{question.text}</p>
            {question.context === "" ? null : <blockquote>{question.context}</blockquote>}
            <div className="wz-question-answers">
                {question.options.length > 0 ? (
                    question.options.map(option => (
                        <button
                            key={option}
                            type="button"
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
                        <button type="submit" disabled={words.trim() === ""}>
                            Answer
                        </button>
                    </>
                )}
            </div>
        </form>
    );
}
