/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Fields for values that are not one line of text: a list of strings (topics,
 * packages), each taken out with ×, a new one typed and added; and a JSON
 * object (a schema, an output template), edited as text and put only when it
 * reads as an object, so a half-typed one never reaches the document.
 */
import { useId, useState, type ReactElement } from "react";

import type { JsonObject, JsonValue } from "../flow";
import { isObject, type Path } from "./doc";
import type { Put } from "./fields";
import { fieldClass, invalid, Said, useProblemsAt } from "./marks";

export interface ListFieldProps {
    readonly label: string;
    readonly values: readonly string[];
    /** Told the whole list after each change. */
    readonly onChange: (values: readonly string[]) => void;
    /** What a new one looks like, shown in the box. */
    readonly placeholder: string;
    readonly hint: string;
    /** Where the list is, for the problems there to be said at it. */
    readonly path?: Path;
}

export function ListField({
    label,
    values,
    onChange,
    placeholder,
    hint,
    path,
}: ListFieldProps): ReactElement {
    const id = useId();
    const problems = useProblemsAt(path);
    const [typed, setTyped] = useState("");
    const add = (): void => {
        const value = typed.trim();
        if (value !== "" && !values.includes(value)) {
            onChange([...values, value]);
        }
        setTyped("");
    };
    return (
        <div className={fieldClass(problems)}>
            <label htmlFor={id}>{label}</label>
            <ul className="wz-places">
                {values.map((value, index) => (
                    // By place: a file may name one twice, and × takes out that one only.
                    // eslint-disable-next-line @eslint-react/no-array-index-key -- rows are places in the list
                    <li key={index} className="wz-member">
                        <code className="wz-place">{value}</code>
                        <button
                            type="button"
                            className="wz-place wz-remove"
                            aria-label={`Take ${value} out`}
                            title={`Take ${value} out`}
                            onClick={() => {
                                onChange(values.filter((_, i) => i !== index));
                            }}
                        >
                            ×
                        </button>
                    </li>
                ))}
            </ul>
            <div className="wz-list-add">
                <input
                    id={id}
                    type="text"
                    value={typed}
                    placeholder={placeholder}
                    onChange={event => {
                        setTyped(event.target.value);
                    }}
                    onKeyDown={event => {
                        if (event.key === "Enter") {
                            event.preventDefault();
                            add();
                        }
                    }}
                />
                <button type="button" className="wz-library-add" onClick={add}>
                    Add
                </button>
            </div>
            <Said problems={problems} />
            <p className="wz-field-hint">{hint}</p>
        </div>
    );
}

export interface JsonFieldProps {
    readonly label: string;
    readonly path: Path;
    readonly value: JsonValue | undefined;
    readonly put: Put;
    readonly settle: () => void;
    /** What an empty box means, shown in it. */
    readonly placeholder: string;
    readonly hint?: string;
}

/** ``value`` as the box shows it: indented JSON, or nothing. */
function shown(value: JsonValue | undefined): string {
    return value === undefined ? "" : JSON.stringify(value, null, 2);
}

/** What the box's text is: an object, nothing, or why it is neither. */
function read(text: string): { readonly value: JsonObject | undefined } | { readonly wrong: string } {
    if (text.trim() === "") {
        return { value: undefined };
    }
    let value: JsonValue;
    try {
        value = JSON.parse(text) as JsonValue;
    } catch (error) {
        return { wrong: `Not JSON yet: ${(error as Error).message}` };
    }
    return isObject(value) ? { value } : { wrong: "Not an object: it is written {…}." };
}

/**
 * The text typed is kept while it is what was last put (or, when it does not
 * read, while the document still holds what it held then); a change from
 * elsewhere (undo) shows the document's value again.
 */
export function JsonField({
    label,
    path,
    value,
    put,
    settle,
    placeholder,
    hint,
}: JsonFieldProps): ReactElement {
    const id = useId();
    const now = shown(value);
    const [draft, setDraft] = useState<{ readonly text: string; readonly over: string } | undefined>(
        undefined,
    );
    const text = draft?.over === now ? draft.text : now;
    const reading = read(text);
    const problems = useProblemsAt(path);
    return (
        <div className={fieldClass(problems)}>
            <label htmlFor={id}>{label}</label>
            <textarea
                id={id}
                className="wz-json-box"
                value={text}
                {...invalid(problems)}
                rows={4}
                placeholder={placeholder}
                spellCheck={false}
                onChange={event => {
                    const typed = event.target.value;
                    const next = read(typed);
                    if ("value" in next) {
                        put(path, next.value);
                        setDraft({ text: typed, over: shown(next.value) });
                    } else {
                        setDraft({ text: typed, over: now });
                    }
                }}
                onBlur={() => {
                    settle();
                    if ("value" in reading) {
                        setDraft(undefined);
                    }
                }}
            />
            {"wrong" in reading ? <p className="wz-field-error">{reading.wrong}</p> : null}
            <Said problems={problems} />
            {hint === undefined ? null : <p className="wz-field-hint">{hint}</p>}
        </div>
    );
}

export interface LinesFieldProps {
    readonly label: string;
    readonly values: readonly string[];
    /** Told the lines after each change; undefined when the box is emptied. */
    readonly onChange: (values: readonly string[] | undefined) => void;
    readonly settle: () => void;
    readonly placeholder: string;
    readonly hint: string;
    /** Where the list is, for the problems there to be said at it. */
    readonly path?: Path;
}

/**
 * A list whose order and repeats matter (a program and its arguments), one to
 * a line. Each line is one item as it is, an empty one included, so what is
 * typed reads back the same.
 */
export function LinesField({
    label,
    values,
    onChange,
    settle,
    placeholder,
    hint,
    path,
}: LinesFieldProps): ReactElement {
    const id = useId();
    const problems = useProblemsAt(path);
    return (
        <div className={fieldClass(problems)}>
            <label htmlFor={id}>{label}</label>
            <textarea
                id={id}
                className="wz-json-box"
                value={values.join("\n")}
                {...invalid(problems)}
                rows={3}
                placeholder={placeholder}
                spellCheck={false}
                onChange={event => {
                    const text = event.target.value;
                    onChange(text === "" ? undefined : text.split("\n"));
                }}
                onBlur={settle}
            />
            <Said problems={problems} />
            <p className="wz-field-hint">{hint}</p>
        </div>
    );
}
