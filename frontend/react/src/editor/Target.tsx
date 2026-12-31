/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Where a transition (or the fallback after them) goes, edited as a row: its
 * kind, and on the same line who or which; what runs on (a message, a prompt,
 * the candidates of a choice) beneath it. A call's way back (`return_to`)
 * is a target of its own, edited the same way inside it.
 */
import type { ReactElement } from "react";

import type { JsonValue } from "../flow";
import type { RuleProps } from "./Condition";
import { isObject, type Path } from "./doc";
import { Check, Select, TextField } from "./fields";
import { Said, useProblemsAt } from "./marks";
import { choicesOf, type Words } from "./names";
import { fieldOf, kindOf, TARGET_KINDS, targetOf } from "./routes";

export interface TargetProps extends RuleProps {
    readonly label: string;
    /** The words for no target at all, when there may be none (the fallback). */
    readonly unset?: string;
}

export function TargetEditor(props: TargetProps): ReactElement {
    const { value, path, put, settle, scope, label, unset } = props;
    const kind = kindOf(value);
    const Inline = kind === undefined ? undefined : INLINE[kind];
    const Below = kind === undefined ? undefined : BELOW[kind];
    return (
        <fieldset className="wz-rule">
            <legend>{label}</legend>
            <div className="wz-rule-row">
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
                {Inline === undefined ? null : <Inline {...props} />}
            </div>
            {Below === undefined ? null : <Below {...props} />}
        </fieldset>
    );
}

const at = (props: RuleProps, key: string): Path => [...props.path, key];

function text(props: RuleProps, key: string): string | undefined {
    const value = fieldOf(props.value, key);
    return typeof value === "string" ? value : undefined;
}

function pick(
    props: RuleProps,
    key: string,
    label: string,
    ids: readonly string[],
    words: Words,
): ReactElement {
    return (
        <Select
            label={label}
            value={text(props, key)}
            options={choicesOf(ids, words)}
            path={at(props, key)}
            onChange={id => {
                props.put(at(props, key), id);
                props.settle();
            }}
        />
    );
}

function ParticipantFields(props: RuleProps): ReactElement {
    return pick(props, "participant", "Participant", props.scope.members, props.scope.words.participant);
}

function CallFields(props: RuleProps): ReactElement {
    return pick(
        props,
        "conversation",
        "Conversation",
        props.scope.conversations,
        props.scope.words.conversation,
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
                placeholder="reason"
            />
            <Select
                label="Outcome"
                value={text(props, "outcome") ?? "success"}
                options={[
                    ["success", "success"],
                    ["failure", "failure"],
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
    // Who was deleted, or left the conversation: shown, to be taken out.
    const gone = among.filter((id): id is string => typeof id === "string" && !scope.members.includes(id));
    return (
        <div className="wz-rule-nest">
            <div className="wz-rule-row" role="group" aria-label="Among">
                <span className="wz-rule-word">among</span>
                {scope.members.map(id => (
                    <Check
                        key={id}
                        label={scope.words.participant(id)}
                        checked={among.includes(id)}
                        onChange={checked => {
                            put(at(props, "among"), checked ? [...among, id] : among.filter(m => m !== id));
                            settle();
                        }}
                    />
                ))}
                {gone.map(id => (
                    <Check
                        key={id}
                        label={`${id} (not defined)`}
                        checked
                        onChange={() => {
                            put(
                                at(props, "among"),
                                among.filter(m => m !== id),
                            );
                            settle();
                        }}
                    />
                ))}
            </div>
            <Said problems={useProblemsAt(at(props, "among"))} />
            <div className="wz-rule-row">
                <span className="wz-rule-word">by</span>
                <Select
                    label="Chosen by"
                    path={at(props, "by")}
                    value={byOf(fieldOf(value, "by"))}
                    options={[
                        ["random", "chance"],
                        ...scope.models.map(id => [`model:${id}`, `the model ${id}`] as const),
                        ...scope.members.map(
                            id => [`participant:${id}`, scope.words.participant(id)] as const,
                        ),
                    ]}
                    onChange={chosen => {
                        put(at(props, "by"), byValue(chosen));
                        settle();
                    }}
                />
            </div>
            <TextField
                label="Asked"
                path={at(props, "prompt")}
                value={text(props, "prompt")}
                put={put}
                settle={settle}
                lines={2}
                offers={scope.offers}
                placeholder="the built-in question: who speaks next?"
            />
        </div>
    );
}

function CallBelow(props: RuleProps): ReactElement {
    const { value, put, settle, scope } = props;
    return (
        <div className="wz-rule-nest">
            <TextField
                label="Message"
                path={at(props, "message")}
                value={text(props, "message")}
                put={put}
                settle={settle}
                lines={2}
                offers={scope.offers}
                placeholder="its own start message"
            />
            <TextField
                label="Result kept as"
                path={at(props, "writes")}
                value={text(props, "writes")}
                put={put}
                settle={settle}
                placeholder="not kept in the context"
            />
            <TargetEditor
                {...props}
                value={fieldOf(value, "return_to")}
                path={at(props, "return_to")}
                label="Afterwards"
                unset="whoever called it speaks again"
            />
        </div>
    );
}

type Fields = (props: RuleProps) => ReactElement;

const INLINE: Readonly<Record<string, Fields>> = {
    participant: ParticipantFields,
    terminate: TerminateFields,
    conversation: CallFields,
};

const BELOW: Readonly<Record<string, Fields>> = {
    choose: ChooseFields,
    conversation: CallBelow,
};
