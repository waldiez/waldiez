/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Template completion as it is typed: an expression begun (`{` and what
 * follows it, up to the caret) is matched against the field's offers, and one
 * picked replaces it whole. The grammar is the templates' own
 * (`flow/templates.ts`): a lower-case root, then `.`-separated fields.
 */
import type { Expression } from "../flow";

/** An expression being typed: where its `{` is, and what follows it up to the caret. */
export interface Begun {
    /** The index of its `{`. */
    readonly from: number;
    /** The caret's index. */
    readonly to: number;
    /** What is typed after the `{`, up to the caret. */
    readonly typed: string;
}

/** The text before a caret that ends in an expression begun: `{`, a root, and fields. */
const BEGUN = /\{([a-z_]*(?:\.[A-Za-z0-9_-]*)*)$/;
/** What an expression's root and fields are not made of. */
const NOT_NAME = /[^A-Za-z0-9_.-]/;

/** The expression begun at ``caret`` in ``text``, if one is. */
export function begunAt(text: string, caret: number): Begun | undefined {
    const found = BEGUN.exec(text.slice(0, caret));
    return found === null
        ? undefined
        : { from: found.index, to: caret, typed: text.slice(found.index + 1, caret) };
}

/**
 * The offers that complete ``typed``, case aside: those it begins first, then
 * those it is in, each in the order offered. Nothing typed matches them all.
 */
export function matching(offers: readonly Expression[], typed: string): Expression[] {
    const wanted = typed.toLowerCase();
    const inner = (offer: Expression): string => offer.text.slice(1, -1).toLowerCase();
    const begins = offers.filter(offer => inner(offer).startsWith(wanted));
    const within = offers.filter(offer => !inner(offer).startsWith(wanted) && inner(offer).includes(wanted));
    return [...begins, ...within];
}

/**
 * ``text`` with the expression begun at ``begun`` replaced by ``offer`` (what
 * follows the caret of it too, its `}` included), and the caret after it.
 */
export function completed(
    text: string,
    begun: Begun,
    offer: Expression,
): { readonly text: string; readonly caret: number } {
    const after = text.slice(begun.to);
    const stop = after.search(NOT_NAME);
    const name = stop === -1 ? after.length : stop;
    const rest = after[name] === "}" ? name + 1 : name;
    const before = text.slice(0, begun.from) + offer.text;
    return { text: before + after.slice(rest), caret: before.length };
}
