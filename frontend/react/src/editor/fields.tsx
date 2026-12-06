/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The inspector's fields: each shows the value at one path of the document
 * and puts what is typed there. An optional field left empty is removed from
 * the document, not kept as an empty string; a required one keeps what is
 * typed, so the problem list can say it is empty.
 */
import { useId, type ReactElement } from "react";

import type { JsonValue } from "../flow";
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
    readonly multiline?: boolean;
}

export function TextField({
    label,
    path,
    put,
    settle,
    hint,
    value,
    required = false,
    multiline = false,
}: TextFieldProps): ReactElement {
    const id = useId();
    const change = (text: string): void => {
        put(path, text === "" && !required ? undefined : text);
    };
    return (
        <div className="wz-field">
            <label htmlFor={id}>{label}</label>
            {multiline ? (
                <textarea
                    id={id}
                    value={value ?? ""}
                    rows={5}
                    onChange={event => {
                        change(event.target.value);
                    }}
                    onBlur={settle}
                />
            ) : (
                <input
                    id={id}
                    type="text"
                    value={value ?? ""}
                    onChange={event => {
                        change(event.target.value);
                    }}
                    onBlur={settle}
                />
            )}
            {hint === undefined ? null : <p className="wz-field-hint">{hint}</p>}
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

export interface ChoiceFieldProps extends Omit<FieldProps, "hint"> {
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
        </div>
    );
}
