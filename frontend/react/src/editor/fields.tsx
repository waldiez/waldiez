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
}: TextFieldProps): ReactElement {
    const id = useId();
    const boxRef = useRef<HTMLTextAreaElement>(null);
    const text = value ?? "";
    const change = (next: string): void => {
        put(path, next === "" && !required ? undefined : next);
    };
    const insert = (expression: string): void => {
        const at = boxRef.current;
        const start = at?.selectionStart ?? text.length;
        const end = at?.selectionEnd ?? text.length;
        change(text.slice(0, start) + expression + text.slice(end));
        settle();
        // Back in the boxRef, the caret after what was put in, once the new text is there.
        requestAnimationFrame(() => {
            at?.focus();
            at?.setSelectionRange(start + expression.length, start + expression.length);
        });
    };
    return (
        <div className="wz-field">
            <label htmlFor={id}>{label}</label>
            {lines === undefined ? (
                <input
                    id={id}
                    type="text"
                    value={text}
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
                    rows={lines}
                    onChange={event => {
                        change(event.target.value);
                    }}
                    onBlur={settle}
                />
            )}
            {hint === undefined ? null : <p className="wz-field-hint">{hint}</p>}
            <Offers offers={offers} insert={insert} />
        </div>
    );
}

const NO_OFFERS: readonly Expression[] = [];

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
            <span className="wz-field-hint">Can use (click to insert):</span>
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
    /** What an empty field means. */
    readonly hint: string;
}

export function NumberField({ label, path, put, settle, hint, value, min }: NumberFieldProps): ReactElement {
    const id = useId();
    return (
        <div className="wz-field">
            <label htmlFor={id}>{label}</label>
            <input
                id={id}
                type="number"
                value={value ?? ""}
                min={min}
                onChange={event => {
                    const text = event.target.value;
                    put(path, text === "" ? undefined : Number(text));
                }}
                onBlur={settle}
            />
            <p className="wz-field-hint">{hint}</p>
        </div>
    );
}

export interface ChoiceFieldProps extends FieldProps {
    readonly hint: string;
    readonly value: string | undefined;
    /** The values to choose from, each with the words it is shown as. */
    readonly choices: readonly (readonly [string, string])[];
    /** The words for no value at all. */
    readonly unset: string;
}

export function ChoiceField({
    label,
    path,
    put,
    settle,
    hint,
    value,
    choices,
    unset,
}: ChoiceFieldProps): ReactElement {
    const id = useId();
    // A value the choices do not hold (a model since removed) is still shown, as what it is.
    const known = value === undefined || choices.some(([choice]) => choice === value);
    return (
        <div className="wz-field">
            <label htmlFor={id}>{label}</label>
            <select
                id={id}
                value={value ?? ""}
                onChange={event => {
                    const chosen = event.target.value;
                    put(path, chosen === "" ? undefined : chosen);
                    settle();
                }}
            >
                <option value="">{unset}</option>
                {known ? null : <option value={value}>{value} (not defined)</option>}
                {choices.map(([choice, words]) => (
                    <option key={choice} value={choice}>
                        {words}
                    </option>
                ))}
            </select>
            <p className="wz-field-hint">{hint}</p>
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
}

/** A choice that is not one path's value: a kind, which replaces the whole condition or target. */
export function Select({ label, value, options, onChange, unset }: SelectProps): ReactElement {
    const id = useId();
    const known = value === undefined || options.some(([option]) => option === value);
    return (
        <div className="wz-field">
            <label htmlFor={id}>{label}</label>
            <select
                id={id}
                value={value ?? ""}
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
