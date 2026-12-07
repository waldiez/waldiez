/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * How a participant looks: its character beside its name, and the avatar
 * picker. The picker names parts (`ui.participants.<id>.avatar`), each one
 * left unset to keep what the participant's kind and name give it, which the
 * choice says. Its colour is not offered: colour marks a participant's kind,
 * on the canvas and here. What else a file's avatar names (a colour, a
 * wactorz `kind`) is kept as it is.
 */
import type { ReactElement } from "react";

import { avatarUrl, lookFor, PARTS, type Character, type CharacterKind, type Part } from "../avatars";
import type { Id, JsonObject } from "../flow";
import { getIn, isObject, type Path } from "./doc";
import { Select, type Put } from "./fields";

export interface LookProps {
    readonly doc: JsonObject;
    readonly id: Id;
}

const KINDS: readonly string[] = ["llm", "human", "function", "agent"];

/** Each part the picker offers, with its label, in the order a character is read top down. */
const LABELS: readonly (readonly [Part, string])[] = [
    ["top", "Hat"],
    ["ant", "Antennae"],
    ["specs", "Over its eyes"],
    ["face", "Mouth"],
    ["outfit", "Outfit"],
    ["neck", "At its collar"],
    ["prop", "Holds"],
];

/** The words for a part's value where they are not the value itself. */
const WORDS: Readonly<Record<string, string>> = {
    "top:": "none (a tuft)",
    "prop:": "nothing",
    "ant:0": "none",
    "ant:1": "one",
    "ant:2": "two",
    "specs:none": "nothing",
    "neck:none": "nothing",
};

function words(part: Part, value: string | number): string {
    return WORDS[`${part}:${String(value)}`] ?? String(value);
}

const lookAt = (id: Id): Path => ["ui", "participants", id];

/** Its avatar as the file has it: the parts that are a string or a number. */
function avatarOf(doc: JsonObject, id: Id): Readonly<Record<string, string | number>> {
    const avatar = getIn(doc, [...lookAt(id), "avatar"]);
    if (!isObject(avatar)) {
        return {};
    }
    return Object.fromEntries(
        Object.entries(avatar).filter(
            (entry): entry is [string, string | number] =>
                typeof entry[1] === "string" || typeof entry[1] === "number",
        ),
    );
}

/** Whom ``id`` is drawn as, without its avatar; undefined when it is no kind there is. */
function characterOf(doc: JsonObject, id: Id): Character | undefined {
    const kind = getIn(doc, ["participants", id, "kind"]);
    if (typeof kind !== "string" || !KINDS.includes(kind)) {
        return undefined;
    }
    const name = getIn(doc, ["participants", id, "name"]);
    return { name: typeof name === "string" ? name : id, kind: kind as CharacterKind };
}

/** Its character, as the canvas draws it when it is not speaking, with what it holds. */
export function Portrait({ doc, id }: LookProps): ReactElement | null {
    const character = characterOf(doc, id);
    if (character === undefined) {
        return null;
    }
    const look = lookFor({ ...character, avatar: avatarOf(doc, id) }, "idle");
    return <img className="wz-portrait" src={avatarUrl(look)} alt="" width={56} height={56} />;
}

/**
 * A choice's value for a part's value: prefixed, so that a part's own "" (the
 * tuft, nothing held) is not the choice's "" (unset).
 */
const encode = (value: string | number): string => `=${String(value)}`;

function decode(part: Part, chosen: string): string | number {
    const value = chosen.slice(1);
    return part === "ant" && /^\d$/u.test(value) ? Number(value) : value;
}

export function AvatarPicker({
    doc,
    id,
    put,
    settle,
}: LookProps & { readonly put: Put; readonly settle: () => void }): ReactElement | null {
    const character = characterOf(doc, id);
    if (character === undefined) {
        return null;
    }
    const own = lookFor(character, "idle");
    const avatar = avatarOf(doc, id);
    const write = (next: Readonly<Record<string, string | number>>): void => {
        const current = getIn(doc, lookAt(id));
        const { avatar: _old, ...rest } = isObject(current) ? current : {};
        const look = Object.keys(next).length === 0 ? rest : { ...rest, avatar: next };
        put(lookAt(id), Object.keys(look).length === 0 ? undefined : look);
        settle();
    };
    return (
        <details className="wz-avatar-picker">
            <summary>Avatar</summary>
            <div className="wz-avatar-parts">
                {LABELS.map(([part, label]) => {
                    const value = avatar[part];
                    return (
                        <Select
                            key={part}
                            label={label}
                            value={value === undefined ? undefined : encode(value)}
                            options={PARTS[part].map(
                                option => [encode(option), words(part, option)] as const,
                            )}
                            unset={`its own (${words(part, own[part])})`}
                            onChange={chosen => {
                                const { [part]: _part, ...others } = avatar;
                                write(chosen === "" ? others : { ...others, [part]: decode(part, chosen) });
                            }}
                        />
                    );
                })}
            </div>
            <div className="wz-actions">
                <button
                    type="button"
                    className="wz-library-add"
                    disabled={Object.keys(avatar).length === 0}
                    onClick={() => {
                        write({});
                    }}
                >
                    Back to its own
                </button>
            </div>
        </details>
    );
}
