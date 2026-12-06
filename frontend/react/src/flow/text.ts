/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What a turn's text matches (the engine's `waldiez/flow/texts.py`): for
 * ``text_equals`` the whitespace and punctuation around a text are left out.
 */

const EDGE = /^[\s\p{P}]+|[\s\p{P}]+$/gu;

/** ``text`` without the whitespace and punctuation (Unicode ``P*``) around it. */
export function bare(text: string): string {
    return text.replace(EDGE, "");
}
