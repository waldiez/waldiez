/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Who is in what: a participant's conversations, or a conversation's
 * participants. Each is a button to select it, with one to take it out, and a
 * list of the others to add; where the order is what it says (`agent.then`),
 * buttons to move one earlier or later.
 */
import { useEffect, useId, useState, type ReactElement } from "react";

import { fieldMarks, Said, useProblemsAt } from "./marks";
import type { Path } from "./doc";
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
    /** Moves the one at ``from`` to ``to``: given, each can be moved earlier or later. */
    readonly move?: (from: number, to: number) => void;
}

/** ``list`` with the one at ``from`` put at ``to``. */
export function moved<T>(list: readonly T[], from: number, to: number): T[] {
    const rest = list.filter((_, i) => i !== from);
    return [...rest.slice(0, to), ...list.slice(from, from + 1), ...rest.slice(to)];
}

/** Which way one is moved: earlier (-1) or later (+1). */
type Way = -1 | 1;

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
    move,
}: MembersProps): ReactElement {
    const id = useId();
    const problems = useProblemsAt(path);
    // The button the focus goes to once one is moved: its way's, or the other's at an end.
    const [went, setWent] = useState<string | undefined>(undefined);
    useEffect(() => {
        if (went !== undefined) {
            document.getElementById(went)?.focus();
        }
    }, [went]);
    const moving =
        move === undefined
            ? undefined
            : (index: number, way: Way): void => {
                  const to = index + way;
                  const ended = way === -1 ? to === 0 : to === ids.length - 1;
                  move(index, to);
                  setWent(moveId(id, to, (way === 1) !== ended ? 1 : -1));
              };
    return (
        <div {...fieldMarks(problems, path)}>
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
                        {moving === undefined ? null : (
                            <Moves
                                ids={[moveId(id, index, -1), moveId(id, index, 1)]}
                                words={words(member)}
                                first={index === 0}
                                last={index === ids.length - 1}
                                onMove={way => {
                                    moving(index, way);
                                }}
                            />
                        )}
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

/** One's buttons to move it earlier and later; off where it cannot go further. */
/** The id of the button moving the one at ``index`` of list ``list`` ``way``. */
function moveId(list: string, index: number, way: Way): string {
    return `${list}-${String(index)}-${way === -1 ? "earlier" : "later"}`;
}

function Moves({
    ids,
    words,
    first,
    last,
    onMove,
}: {
    /** Its buttons' ids, earlier's and later's. */
    readonly ids: readonly [string, string];
    readonly words: string;
    readonly first: boolean;
    readonly last: boolean;
    readonly onMove: (way: Way) => void;
}): ReactElement {
    return (
        <>
            <button
                id={ids[0]}
                type="button"
                className="wz-place wz-move"
                aria-label={`Move ${words} earlier`}
                title={`Move ${words} earlier`}
                disabled={first}
                onClick={() => {
                    onMove(-1);
                }}
            >
                ←
            </button>
            <button
                id={ids[1]}
                type="button"
                className="wz-place wz-move"
                aria-label={`Move ${words} later`}
                title={`Move ${words} later`}
                disabled={last}
                onClick={() => {
                    onMove(1);
                }}
            >
                →
            </button>
        </>
    );
}

const NO_NOTE = (): string => "";

function Note({ text }: { readonly text: string }): ReactElement | null {
    return text === "" ? null : <span className="wz-member-note">{text}</span>;
}
