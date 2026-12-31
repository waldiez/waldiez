/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The inspector's fields: each shows the value at one path of the document
 * and puts what is typed there. An optional field left empty is removed from
 * the document, not kept as an empty string; a required one keeps what is
 * typed, so the problem list can say it is empty.
 */
import { useId, useRef, type ReactElement } from "react";

import type { Expression, JsonValue } from "../flow";
import { completed } from "./completing";
import { useCompletion } from "./Completion";
import { fieldMarks, Hint, invalid, Said, useProblemsAt } from "./marks";
import type { Path } from "./doc";

/** Puts a value at a path; undefined removes it. */
export type Put = (path: Path, value: JsonValue | undefined) => void;

interface FieldProps {
    readonly label: string;
    readonly path: Path;
    readonly put: Put;
    /** Told when the field is left, so the next edit is a step of its own to undo. */
    readonly settle: () => void;
    readonly hint?: string;
}

export interface TextFieldProps extends FieldProps {
    readonly value: string | undefined;
    readonly required?: boolean;
    /**
     * A box of at least this many lines, growing with what is in it, for text
     * that runs on (a description, a prompt); a single line when unset.
     */
    readonly lines?: number;
    /** The template expressions it can use, each a button that puts it in at the caret. */
    readonly offers?: readonly Expression[];
    /** What an empty field means, shown in it. */
    readonly placeholder?: string;
    /** Values to pick from as it is typed in (a one-line field); any other is taken too. */
    readonly choices?: readonly string[];
}

export function TextField({
    label,
    path,
    put,
    settle,
    hint,
    value,
    required = false,
    lines,
    offers = NO_OFFERS,
    placeholder,
    choices = NO_CHOICES,
}: TextFieldProps): ReactElement {
    const id = useId();
    const choicesId = useId();
    const boxRef = useRef<HTMLTextAreaElement>(null);
    const problems = useProblemsAt(path);
    const text = value ?? "";
    const change = (next: string): void => {
        put(path, next === "" && !required ? undefined : next);
    };
    // Puts ``next`` in, and the caret at ``caret`` in the box, once the new text is there.
    const putIn = (next: string, caret: number): void => {
        const at = boxRef.current;
        settle(); // a step of its own: undo takes it back, and leaves what was typed before
        change(next);
        settle();
        requestAnimationFrame(() => {
            at?.focus();
            at?.setSelectionRange(caret, caret);
        });
    };
    const insert = (expression: string): void => {
        const start = boxRef.current?.selectionStart ?? text.length;
        const end = boxRef.current?.selectionEnd ?? text.length;
        putIn(text.slice(0, start) + expression + text.slice(end), start + expression.length);
    };
    const completion = useCompletion(text, offers, (offer, begun) => {
        const next = completed(text, begun, offer);
        putIn(next.text, next.caret);
    });
    const { onCaret, onBlur, ...completing } = completion.field;
    return (
        <div {...fieldMarks(problems, path)}>
            <label htmlFor={id}>{label}</label>
            {lines === undefined ? (
                <input
                    id={id}
                    type="text"
                    value={text}
                    {...invalid(id, problems, hint)}
                    {...(placeholder === undefined ? {} : { placeholder })}
                    {...listOf(choices, choicesId)}
                    onChange={event => {
                        change(event.target.value);
                    }}
                    onBlur={settle}
                />
            ) : (
                <textarea
                    id={id}
                    ref={boxRef}
                    value={text}
                    {...invalid(id, problems, hint)}
                    rows={lines}
                    {...(placeholder === undefined ? {} : { placeholder })}
                    {...completing}
                    onChange={event => {
                        change(event.target.value);
                        onCaret(event);
                    }}
                    onSelect={onCaret}
                    onKeyUp={onCaret}
                    onClick={onCaret}
                    onBlur={() => {
                        onBlur();
                        settle();
                    }}
                />
            )}
            {completion.list}
            <Said problems={problems} of={id} />
            <Hint id={id} hint={hint} />
            <Offers offers={offers} insert={insert} />
            <Choices id={choicesId} choices={choices} />
        </div>
    );
}

const NO_OFFERS: readonly Expression[] = [];
const NO_CHOICES: readonly string[] = [];

/** The box's list of choices, when it has any. */
function listOf(choices: readonly string[], id: string): { list?: string } {
    return choices.length === 0 ? {} : { list: id };
}

function Choices({
    id,
    choices,
}: {
    readonly id: string;
    readonly choices: readonly string[];
}): ReactElement | null {
    if (choices.length === 0) {
        return null;
    }
    return (
        <datalist id={id}>
            {choices.map(choice => (
                <option key={choice} value={choice} />
            ))}
        </datalist>
    );
}

function Offers({
    offers,
    insert,
}: {
    readonly offers: readonly Expression[];
    readonly insert: (expression: string) => void;
}): ReactElement | null {
    if (offers.length === 0) {
        return null;
    }
    return (
        <div className="wz-offers" role="group" aria-label="Can use">
            <span className="wz-field-hint">Can use (click to insert, or type {"{"} in the box):</span>
            <ul className="wz-places">
                {offers.map(offer => (
                    <li key={offer.text}>
                        <button
                            type="button"
                            className={`wz-place wz-offer${offer.warning === undefined ? "" : " wz-offer-warn"}`}
                            title={
                                offer.warning === undefined ? offer.says : `${offer.says}. ${offer.warning}`
                            }
                            // Keep the caret where it is in the boxRef, rather than moving focus here first.
                            onMouseDown={event => {
                                event.preventDefault();
                            }}
                            onClick={() => {
                                insert(offer.text);
                            }}
                        >
                            <code>{offer.text}</code>
                        </button>
                    </li>
                ))}
            </ul>
        </div>
    );
}

export interface NumberFieldProps extends FieldProps {
    readonly value: number | undefined;
    readonly min: number;
    /** What an empty field means, shown in it. */
    readonly empty: string;
    /** The steps a value takes: 1 (whole numbers) unless said. */
    readonly step?: number;
}

export function NumberField({
    label,
    path,
    put,
    settle,
    hint,
    value,
    min,
    empty,
    step = 1,
}: NumberFieldProps): ReactElement {
    const id = useId();
    const problems = useProblemsAt(path);
    return (
        <div {...fieldMarks(problems, path)}>
            <label htmlFor={id}>{label}</label>
            <input
                id={id}
                type="number"
                value={value ?? ""}
                {...invalid(id, problems, hint)}
                min={min}
                step={step}
                placeholder={empty}
                onChange={event => {
                    const text = event.target.value;
                    put(path, text === "" ? undefined : Number(text));
                }}
                onBlur={settle}
            />
            <Said problems={problems} of={id} />
            <Hint id={id} hint={hint} />
        </div>
    );
}

export interface SelectProps {
    readonly label: string;
    readonly value: string | undefined;
    /** The values to choose from, each with the words it is shown as. */
    readonly options: readonly (readonly [string, string])[];
    readonly onChange: (value: string) => void;
    /** The words for no value, when there may be none (chosen, it is told as ""). */
    readonly unset?: string;
    /** Where its value is, for the problems there to be said at it. */
    readonly path?: Path;
}

/** A choice that is not one path's value: a kind, which replaces the whole condition or target. */
export function Select({ label, value, options, onChange, unset, path }: SelectProps): ReactElement {
    const id = useId();
    const problems = useProblemsAt(path);
    const known = value === undefined || options.some(([option]) => option === value);
    return (
        <div {...fieldMarks(problems, path)}>
            <label htmlFor={id}>{label}</label>
            <select
                id={id}
                value={value ?? ""}
                {...invalid(id, problems, undefined)}
                onChange={event => {
                    onChange(event.target.value);
                }}
            >
                {unset === undefined ? (
                    // With no value, nothing is chosen yet: not the first option, as a bare select would show.
                    <option value="" disabled hidden={value !== undefined}>
                        choose…
                    </option>
                ) : (
                    <option value="">{unset}</option>
                )}
                {known ? null : <option value={value}>{value} (not defined)</option>}
                {options.map(([option, words]) => (
                    <option key={option} value={option}>
                        {words}
                    </option>
                ))}
            </select>
            <Said problems={problems} of={id} />
        </div>
    );
}

export interface CheckProps {
    readonly label: string;
    readonly checked: boolean;
    readonly onChange: (checked: boolean) => void;
}

export function Check({ label, checked, onChange }: CheckProps): ReactElement {
    const id = useId();
    return (
        <div className="wz-check">
            <input
                id={id}
                type="checkbox"
                checked={checked}
                onChange={event => {
                    onChange(event.target.checked);
                }}
            />
            <label htmlFor={id}>{label}</label>
        </div>
    );
}

/**
 * Deleting what is shown: with it go its own memberships and places; what
 * else names it is left for the problems panel (decisions.md). Undo brings it back.
 */
export function Delete({ what, drop }: { readonly what: string; readonly drop: () => void }): ReactElement {
    return (
        <div className="wz-field wz-delete">
            <button
                type="button"
                title="What else names it is then listed under problems. Undo brings it back."
                onClick={drop}
            >
                Delete {what}
            </button>
        </div>
    );
}
