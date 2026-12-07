/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Who is in what: a participant's conversations, or a conversation's
 * participants. Each is a button to select it, with one to take it out, and a
 * list of the others to add.
 */
import { useId, type ReactElement } from "react";

import type { Path } from "./doc";
import { fieldClass, Said, useProblemsAt } from "./marks";
import { asIs } from "./names";

export interface MembersProps {
    readonly label: string;
    /** Those in it, in order. */
    readonly ids: readonly string[];
    /** Those that could be added. */
    readonly others: readonly string[];
    /** What adding is called, as the list of others is labelled ("Add to conversation"). */
    readonly adding: string;
    readonly pick: (id: string) => void;
    readonly add: (id: string) => void;
    /** Takes one out, told its place too: a list may name one twice (`agent.then`). */
    readonly remove: (id: string, index: number) => void;
    /** What to say beside one, if anything ("starts it"). */
    readonly note?: (id: string) => string;
    /** The words one is shown as (its name); its id when not given. */
    readonly words?: (id: string) => string;
    /** Where the list is, for the problems there to be said at it. */
    readonly path?: Path;
}

export function Members({
    label,
    ids,
    others,
    adding,
    pick,
    add,
    remove,
    note = NO_NOTE,
    words = asIs,
    path,
}: MembersProps): ReactElement {
    const id = useId();
    const problems = useProblemsAt(path);
    return (
        <div className={fieldClass(problems)}>
            <span className="wz-field-label">{label}</span>
            {ids.length === 0 ? <p className="wz-field-hint">None yet.</p> : null}
            <ul className="wz-places">
                {ids.map((member, index) => (
                    // By place: a list may name one twice.
                    // eslint-disable-next-line @eslint-react/no-array-index-key -- rows are places in the list
                    <li key={index} className="wz-member">
                        <button
                            type="button"
                            className="wz-place"
                            onClick={() => {
                                pick(member);
                            }}
                        >
                            {words(member)}
                        </button>
                        <button
                            type="button"
                            className="wz-place wz-remove"
                            aria-label={`Take ${words(member)} out`}
                            title={`Take ${words(member)} out`}
                            onClick={() => {
                                remove(member, index);
                            }}
                        >
                            ×
                        </button>
                        <Note text={note(member)} />
                    </li>
                ))}
            </ul>
            {others.length === 0 ? null : (
                <>
                    <label htmlFor={id} className="wz-visually-hidden">
                        {adding}
                    </label>
                    <select
                        id={id}
                        value=""
                        onChange={event => {
                            add(event.target.value);
                        }}
                    >
                        <option value="" disabled>
                            {adding}…
                        </option>
                        {others.map(other => (
                            <option key={other} value={other}>
                                {words(other)}
                            </option>
                        ))}
                    </select>
                </>
            )}
            <Said problems={problems} />
        </div>
    );
}

const NO_NOTE = (): string => "";

function Note({ text }: { readonly text: string }): ReactElement | null {
    return text === "" ? null : <span className="wz-member-note">{text}</span>;
}
