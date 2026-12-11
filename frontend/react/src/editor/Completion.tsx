/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Completion in a text field as a template is typed: once `{` begins one, the
 * field's offers that match what follows it are listed under the field (a
 * listbox the field controls, as a combobox's). Up and Down move through them,
 * Enter or Tab puts the one marked in place of what was typed, Escape closes
 * the list until another expression is begun; a click picks one too. Leaving
 * the field closes it.
 */
import { useId, useState, type KeyboardEvent, type ReactElement, type SyntheticEvent } from "react";

import type { Expression } from "../flow";
import { begunAt, matching, type Begun } from "./completing";

/** Puts ``offer`` in place of the expression ``begun``. */
export type Pick = (offer: Expression, begun: Begun) => void;

/** What the field takes to complete as it is typed in. */
export interface FieldCompletion {
    readonly "aria-autocomplete"?: "list";
    readonly "aria-controls"?: string;
    readonly "aria-activedescendant"?: string;
    readonly onKeyDown: (event: KeyboardEvent<HTMLTextAreaElement>) => void;
    /** The caret moved, or the text changed: where it is now. */
    readonly onCaret: (event: SyntheticEvent<HTMLTextAreaElement>) => void;
    readonly onBlur: () => void;
}

/** How far Up and Down move the mark. */
const STEPS: Readonly<Record<string, number>> = { ArrowDown: 1, ArrowUp: -1 };

/** Where the caret is, while the field has it (unset once it is left), and the expression the list was closed at. */
interface Typing {
    readonly caret?: number | undefined;
    readonly closedAt?: number | undefined;
}

/** The expression being completed and the offers that match it, while the list is open. */
interface Open {
    readonly begun: Begun;
    readonly matches: readonly Expression[];
    /** Names the expression, so a mark is kept only while it is the one typed. */
    readonly key: string;
}

function openAt(text: string, offers: readonly Expression[], typing: Typing): Open | undefined {
    const begun = typing.caret === undefined ? undefined : begunAt(text, typing.caret);
    if (begun === undefined || begun.from === typing.closedAt) {
        return undefined;
    }
    const matches = matching(offers, begun.typed);
    return matches.length === 0 ? undefined : { begun, matches, key: `${String(begun.from)}:${begun.typed}` };
}

export function useCompletion(
    text: string,
    offers: readonly Expression[],
    pick: Pick,
): { readonly field: FieldCompletion; readonly list: ReactElement | null } {
    const listId = useId();
    const [typing, setTyping] = useState<Typing>({});
    const [marked, setMarked] = useState({ key: "", index: 0 });
    const open = openAt(text, offers, typing);
    // Each expression typed starts from its first match.
    const index = marked.key === open?.key ? marked.index : 0;
    const optionId = (n: number): string => `${listId}-${String(n)}`;

    const onKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>): void => {
        if (open === undefined || event.nativeEvent.isComposing) {
            return;
        }
        const step = STEPS[event.key];
        if (step !== undefined) {
            setMarked({ key: open.key, index: (index + step + open.matches.length) % open.matches.length });
        } else if (event.key === "Enter" || (event.key === "Tab" && !event.shiftKey)) {
            for (const chosen of open.matches.slice(index, index + 1)) {
                pick(chosen, open.begun);
            }
        } else if (event.key === "Escape") {
            setTyping(before => ({ ...before, closedAt: open.begun.from }));
        } else {
            return;
        }
        event.preventDefault();
        event.stopPropagation();
    };

    const field: FieldCompletion = {
        ...(open === undefined
            ? {}
            : {
                  "aria-autocomplete": "list",
                  "aria-controls": listId,
                  "aria-activedescendant": optionId(index),
              }),
        onKeyDown,
        onCaret: event => {
            const caret = event.currentTarget.selectionStart;
            setTyping(before => ({ ...before, caret }));
        },
        onBlur: () => {
            setTyping(before => ({ closedAt: before.closedAt }));
        },
    };
    const list =
        open === undefined ? null : (
            <Completions
                id={listId}
                optionId={optionId}
                matches={open.matches}
                index={index}
                onPick={offer => {
                    pick(offer, open.begun);
                }}
            />
        );
    return { field, list };
}

function Completions({
    id,
    optionId,
    matches,
    index,
    onPick,
}: {
    readonly id: string;
    readonly optionId: (n: number) => string;
    readonly matches: readonly Expression[];
    readonly index: number;
    readonly onPick: (offer: Expression) => void;
}): ReactElement {
    return (
        <div id={id} role="listbox" aria-label="Templates" className="wz-completions">
            {matches.map((offer, n) => (
                // The keys are the field's, which keeps the focus (the list marks the active option).
                // eslint-disable-next-line jsx-a11y/click-events-have-key-events
                <div
                    key={offer.text}
                    id={optionId(n)}
                    role="option"
                    tabIndex={-1}
                    aria-selected={n === index}
                    className={offer.warning === undefined ? undefined : "wz-offer-warn"}
                    title={offer.warning}
                    // Keep the caret in the field, rather than moving focus here first.
                    onMouseDown={event => {
                        event.preventDefault();
                    }}
                    onClick={() => {
                        onPick(offer);
                    }}
                >
                    <code>{offer.text}</code> <span>{offer.says}</span>
                </div>
            ))}
        </div>
    );
}
