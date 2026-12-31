/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A transition's condition, edited as a row: its kind, then on the same line
 * what that kind needs. `all` and `any` hold a list of rows beneath it, `not`
 * holds one. The labels are there for whoever reads by them, not shown: the
 * row reads as a sentence ("the turn says DONE").
 */
import { useState, type ReactElement } from "react";

import type { JsonValue } from "../flow";
import type { Path } from "./doc";
import { Check, Select, TextField, type Put } from "./fields";
import { asIs, choicesOf, type Words } from "./names";
import {
    CONDITION_KINDS,
    conditionOf,
    fieldOf,
    kindOf,
    textOfValue,
    valueOfText,
    type Scope,
} from "./routes";

export interface RuleProps {
    readonly value: JsonValue | undefined;
    readonly path: Path;
    readonly put: Put;
    readonly settle: () => void;
    readonly scope: Scope;
}

/** A condition under its label ("When"). */
export function ConditionEditor(props: RuleProps & { readonly label: string }): ReactElement {
    const { label, ...rule } = props;
    return (
        <fieldset className="wz-rule">
            <legend>{label}</legend>
            <ConditionRow {...rule} />
        </fieldset>
    );
}

function ConditionRow(props: RuleProps): ReactElement {
    const { value, path, put, settle, scope } = props;
    const kind = kindOf(value) ?? "always";
    const Inline = INLINE[kind];
    const Below = BELOW[kind];
    return (
        <>
            <div className="wz-rule-row">
                <Select
                    label="Kind"
                    value={kind}
                    options={CONDITION_KINDS}
                    onChange={chosen => {
                        put(path, conditionOf(chosen, value, scope));
                        settle();
                    }}
                />
                {Inline === undefined ? null : <Inline {...props} />}
            </div>
            {Below === undefined ? null : <Below {...props} />}
        </>
    );
}

const at = (props: RuleProps, key: string): Path => [...props.path, key];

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
                placeholder="text"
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

function pick(
    props: RuleProps,
    key: string,
    label: string,
    ids: readonly string[],
    words: Words = asIs,
): ReactElement {
    const chosen = fieldOf(props.value, key);
    return (
        <Select
            label={label}
            value={typeof chosen === "string" ? chosen : undefined}
            options={choicesOf(ids, words)}
            path={at(props, key)}
            onChange={id => {
                props.put(at(props, key), id);
                props.settle();
            }}
        />
    );
}

function FromFields(props: RuleProps): ReactElement {
    return pick(props, "participant", "Participant", props.scope.members, props.scope.words.participant);
}

function ToolFields(props: RuleProps): ReactElement {
    return pick(props, "tool", "Tool", props.scope.tools);
}

/**
 * The text typed is kept while the document holds what it says: `1.0` or
 * `"5"` is not rewritten as it is typed, only once the field is left.
 */
function ContextFields(props: RuleProps): ReactElement {
    const { value, put, settle } = props;
    const key = fieldOf(value, "key");
    const held = fieldOf(value, "value");
    const now = JSON.stringify(held ?? null);
    const [draft, setDraft] = useState<{ readonly text: string; readonly over: string }>();
    return (
        <>
            <TextField
                label="Key"
                path={at(props, "key")}
                value={typeof key === "string" ? key : undefined}
                put={put}
                settle={settle}
                placeholder="key.path"
                required
            />
            <TextField
                label="Value"
                path={at(props, "value")}
                value={draft?.over === now ? draft.text : textOfValue(held)}
                put={(path, typed) => {
                    // A required field: what it puts is always the text typed.
                    const text = typed as string;
                    const next = valueOfText(text);
                    setDraft({ text, over: JSON.stringify(next) });
                    put(path, next);
                }}
                settle={() => {
                    setDraft(undefined);
                    settle();
                }}
                placeholder="value"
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
        <div className="wz-rule-nest">
            {items.map((item, i) => (
                // A condition has no id of its own: its place in the list is what it is.
                // eslint-disable-next-line @eslint-react/no-array-index-key
                <div key={i} className="wz-rule-item" role="group" aria-label={`Condition ${String(i + 1)}`}>
                    <ConditionRow {...props} value={item} path={[...path, i]} />
                    {items.length > 1 ? (
                        <button
                            type="button"
                            className="wz-rule-remove"
                            aria-label={`Remove condition ${String(i + 1)}`}
                            title="Remove this condition"
                            onClick={() => {
                                put([...path, i], undefined);
                                settle();
                            }}
                        >
                            ×
                        </button>
                    ) : null}
                </div>
            ))}
            <button
                type="button"
                className="wz-rule-add"
                onClick={() => {
                    put(path, [...items, { kind: "text_contains", text: "DONE" }]);
                    settle();
                }}
            >
                + condition
            </button>
        </div>
    );
}

function NotFields(props: RuleProps): ReactElement {
    return (
        <div className="wz-rule-nest" role="group" aria-label="Not this">
            <ConditionRow
                {...props}
                value={fieldOf(props.value, "condition")}
                path={at(props, "condition")}
            />
        </div>
    );
}

type Fields = (props: RuleProps) => ReactElement;

/** What each kind needs, on its row. */
const INLINE: Readonly<Record<string, Fields>> = {
    text_contains: TextFields,
    text_equals: TextFields,
    from: FromFields,
    tool_called: ToolFields,
    context_equals: ContextFields,
};

/** The conditions a kind holds, beneath its row. */
const BELOW: Readonly<Record<string, Fields>> = {
    all: ListFields,
    any: ListFields,
    not: NotFields,
};
