/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** Where a transition (or the fallback after them) goes: its kind, then what that kind needs. */
import type { ReactElement } from "react";

import type { JsonValue } from "../flow";
import { isObject, type Path } from "./doc";
import type { RuleProps } from "./Condition";
import { Check, Select, TextField } from "./fields";
import { fieldOf, kindOf, TARGET_KINDS, targetOf } from "./routing";

export interface TargetProps extends RuleProps {
    readonly label: string;
    /** The words for no target at all, when there may be none (the fallback). */
    readonly unset?: string;
}

export function TargetEditor(props: TargetProps): ReactElement {
    const { value, path, put, settle, scope, label, unset } = props;
    const kind = kindOf(value);
    const Fields = kind === undefined ? undefined : TARGET_FIELDS[kind];
    return (
        <fieldset className="wz-rule">
            <legend>{label}</legend>
            <Select
                label="Kind"
                value={kind}
                options={TARGET_KINDS}
                {...(unset === undefined ? {} : { unset })}
                onChange={chosen => {
                    put(path, chosen === "" ? undefined : targetOf(chosen, scope));
                    settle();
                }}
            />
            {Fields === undefined ? null : <Fields {...props} />}
        </fieldset>
    );
}

const at = (props: RuleProps, key: string): Path => [...props.path, key];

function text(props: RuleProps, key: string): string | undefined {
    const value = fieldOf(props.value, key);
    return typeof value === "string" ? value : undefined;
}

function ParticipantFields(props: RuleProps): ReactElement {
    return (
        <Select
            label="Participant"
            value={text(props, "participant")}
            options={props.scope.members.map(id => [id, id] as const)}
            onChange={id => {
                props.put(at(props, "participant"), id);
                props.settle();
            }}
        />
    );
}

function TerminateFields(props: RuleProps): ReactElement {
    const { put, settle } = props;
    return (
        <>
            <TextField
                label="Reason"
                path={at(props, "reason")}
                value={text(props, "reason")}
                put={put}
                settle={settle}
            />
            <Select
                label="Outcome"
                value={text(props, "outcome") ?? "success"}
                options={[
                    ["success", "success"],
                    ["failure", "failure: stops the sequence"],
                ]}
                onChange={outcome => {
                    put(at(props, "outcome"), outcome === "success" ? undefined : outcome);
                    settle();
                }}
            />
        </>
    );
}

/** Who chooses, as the select names it: `random`, `model:<id>` or `participant:<id>`. */
function byOf(value: JsonValue | undefined): string | undefined {
    if (!isObject(value)) {
        return undefined;
    }
    if (typeof value["model"] === "string") {
        return `model:${value["model"]}`;
    }
    if (typeof value["participant"] === "string") {
        return `participant:${value["participant"]}`;
    }
    return value["random"] === true ? "random" : undefined;
}

function byValue(chosen: string): JsonValue {
    const [kind = "", ...rest] = chosen.split(":");
    return kind === "random" ? { random: true } : { [kind]: rest.join(":") };
}

function ChooseFields(props: RuleProps): ReactElement {
    const { value, put, settle, scope } = props;
    const list = fieldOf(value, "among");
    const among = Array.isArray(list) ? (list as readonly JsonValue[]) : [];
    return (
        <>
            <div className="wz-field">
                <span className="wz-field-label">Among</span>
                {scope.members.map(id => (
                    <Check
                        key={id}
                        label={id}
                        checked={among.includes(id)}
                        onChange={checked => {
                            put(at(props, "among"), checked ? [...among, id] : among.filter(m => m !== id));
                            settle();
                        }}
                    />
                ))}
            </div>
            <Select
                label="Chosen by"
                value={byOf(fieldOf(value, "by"))}
                options={[
                    ["random", "chance"],
                    ...scope.models.map(id => [`model:${id}`, `the model ${id}`] as const),
                    ...scope.members.map(id => [`participant:${id}`, `the participant ${id}`] as const),
                ]}
                onChange={chosen => {
                    put(at(props, "by"), byValue(chosen));
                    settle();
                }}
            />
            <TextField
                label="Prompt"
                path={at(props, "prompt")}
                value={text(props, "prompt")}
                put={put}
                settle={settle}
                lines={2}
                hint="What the chooser is asked. Empty: the default question."
            />
        </>
    );
}

function ConversationFields(props: RuleProps): ReactElement {
    const { value, put, settle, scope } = props;
    const back = fieldOf(value, "return_to");
    return (
        <>
            <Select
                label="Conversation"
                value={text(props, "conversation")}
                options={scope.conversations.map(id => [id, id] as const)}
                onChange={id => {
                    put(at(props, "conversation"), id);
                    settle();
                }}
            />
            <TextField
                label="Message"
                path={at(props, "message")}
                value={text(props, "message")}
                put={put}
                settle={settle}
                lines={2}
                hint="What it starts with. Empty: its own start message."
            />
            <TextField
                label="Writes"
                path={at(props, "writes")}
                value={text(props, "writes")}
                put={put}
                settle={settle}
                hint="The context key its result is kept under. Empty: none."
            />
            {back === undefined ? null : (
                <p className="wz-field-hint">
                    Returns to: <code>{JSON.stringify(back)}</code> (edited in the file for now).
                </p>
            )}
        </>
    );
}

const TARGET_FIELDS: Readonly<Record<string, (props: RuleProps) => ReactElement>> = {
    participant: ParticipantFields,
    terminate: TerminateFields,
    choose: ChooseFields,
    conversation: ConversationFields,
};
