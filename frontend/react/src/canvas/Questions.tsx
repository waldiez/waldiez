/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a run waits on a person for, each question with the message it
 * answers: one of its options picked, or, with none, an answer in words.
 * The host asks and answers them (a flow agent's questions on wactorz, or a
 * run of its own); the view only shows them and says what was picked.
 */
import { useId, useState, type ReactElement } from "react";

/** A question a person is asked. */
export interface Asked {
    readonly id: string;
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
            {questions.map(question => (
                <Question key={question.id} question={question} onAnswer={onAnswer} />
            ))}
        </div>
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
            className="wz-question"
            aria-label={question.text}
            onSubmit={event => {
                event.preventDefault();
                onAnswer(question.id, words);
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
                    </>
                )}
            </div>
        </form>
    );
}
