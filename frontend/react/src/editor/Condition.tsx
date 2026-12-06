/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** A transition's condition, edited: its kind, then what that kind needs, `all`, `any` and `not` holding others. */
import type { ReactElement } from "react";

import type { JsonValue } from "../flow";
import type { Path } from "./doc";
import { Check, Select, TextField, type Put } from "./fields";
import {
    CONDITION_KINDS,
    conditionOf,
    fieldOf,
    kindOf,
    textOfValue,
    valueOfText,
    type Scope,
} from "./routing";

export interface RuleProps {
    readonly value: JsonValue | undefined;
    readonly path: Path;
    readonly put: Put;
    readonly settle: () => void;
    readonly scope: Scope;
}

export function ConditionEditor(props: RuleProps & { readonly label: string }): ReactElement {
    const { value, path, put, settle, scope, label } = props;
    const kind = kindOf(value) ?? "always";
    const Fields = CONDITION_FIELDS[kind];
    return (
        <fieldset className="wz-rule">
            <legend>{label}</legend>
            <Select
                label="Kind"
                value={kind}
                options={CONDITION_KINDS}
                onChange={chosen => {
                    put(path, conditionOf(chosen, value, scope));
                    settle();
                }}
            />
            {Fields === undefined ? null : <Fields {...props} />}
        </fieldset>
    );
}

const at = (props: RuleProps, key: string): Path => [...props.path, key];
const options = (ids: readonly string[]): (readonly [string, string])[] => ids.map(id => [id, id] as const);

function TextFields(props: RuleProps): ReactElement {
    const { value, put, settle } = props;
    const text = fieldOf(value, "text");
    return (
        <>
            <TextField
                label="Text"
                path={at(props, "text")}
                value={typeof text === "string" ? text : undefined}
                put={put}
                settle={settle}
                required
            />
            <Check
                label="Match case"
                checked={fieldOf(value, "case_sensitive") === true}
                onChange={checked => {
                    put(at(props, "case_sensitive"), checked ? true : undefined);
                    settle();
                }}
            />
        </>
    );
}

function pick(props: RuleProps, key: string, label: string, ids: readonly string[]): ReactElement {
    const chosen = fieldOf(props.value, key);
    return (
        <Select
            label={label}
            value={typeof chosen === "string" ? chosen : undefined}
            options={options(ids)}
            onChange={id => {
                props.put(at(props, key), id);
                props.settle();
            }}
        />
    );
}

function FromFields(props: RuleProps): ReactElement {
    return pick(props, "participant", "Participant", props.scope.members);
}

function ToolFields(props: RuleProps): ReactElement {
    return pick(props, "tool", "Tool", props.scope.tools);
}

function ContextFields(props: RuleProps): ReactElement {
    const { value, put, settle } = props;
    const key = fieldOf(value, "key");
    return (
        <>
            <TextField
                label="Key"
                path={at(props, "key")}
                value={typeof key === "string" ? key : undefined}
                put={put}
                settle={settle}
                hint="A dotted path into the conversation's context."
                required
            />
            <TextField
                label="Value"
                path={at(props, "value")}
                value={textOfValue(fieldOf(value, "value"))}
                put={(path, text) => {
                    // A required field: what it puts is always the text typed.
                    put(path, valueOfText(text as string));
                }}
                settle={settle}
                hint="JSON (a number, true, a quoted string…), or else plain text."
                required
            />
        </>
    );
}

function ListFields(props: RuleProps): ReactElement {
    const { value, put, settle } = props;
    const list = fieldOf(value, "of");
    const items = Array.isArray(list) ? (list as readonly JsonValue[]) : [];
    const path = at(props, "of");
    return (
        <>
            {items.map((item, i) => (
                // A condition has no id of its own: its place in the list is what it is.
                // eslint-disable-next-line @eslint-react/no-array-index-key
                <div key={i} className="wz-rule-item">
                    <ConditionEditor
                        {...props}
                        value={item}
                        path={[...path, i]}
                        label={`Condition ${String(i + 1)}`}
                    />
                    {items.length > 1 ? (
                        <button
                            type="button"
                            className="wz-place wz-remove"
                            onClick={() => {
                                put([...path, i], undefined);
                                settle();
                            }}
                        >
                            Remove condition {i + 1}
                        </button>
                    ) : null}
                </div>
            ))}
            <button
                type="button"
                className="wz-library-add"
                onClick={() => {
                    put(path, [...items, { kind: "text_contains", text: "DONE" }]);
                    settle();
                }}
            >
                + condition
            </button>
        </>
    );
}

function NotFields(props: RuleProps): ReactElement {
    return (
        <ConditionEditor
            {...props}
            value={fieldOf(props.value, "condition")}
            path={at(props, "condition")}
            label="Not this"
        />
    );
}

const CONDITION_FIELDS: Readonly<Record<string, (props: RuleProps) => ReactElement>> = {
    text_contains: TextFields,
    text_equals: TextFields,
    from: FromFields,
    tool_called: ToolFields,
    context_equals: ContextFields,
    all: ListFields,
    any: ListFields,
    not: NotFields,
};
