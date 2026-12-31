/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * JSON read without changing it. JavaScript has one kind of number: a whole
 * number past 2^53 is read as another one near it, and one too large (`1e999`)
 * as infinity, which is written back as `null`. A document read so and saved is
 * not the one there was, so such a number is an error here, not a value.
 */

/** JSON with a number in it that would not be written back as it is. */
export class NumberError extends SyntaxError {
    constructor(written: string) {
        super(`${written} is a number too large to be kept as it is here`);
        this.name = "NumberError";
    }
}

/** What a browser of 2025 or later says of the value it hands over: its text, for one that has no parts. */
interface Context {
    readonly source?: string;
}

/** ``text`` read as JSON; a ``SyntaxError`` says why it is not (`NumberError`: a number it cannot keep). */
export function readJson(text: string): unknown {
    // The third argument is not in TypeScript's own types yet.
    return JSON.parse(text, (_key: string, value: unknown, context?: Context): unknown => {
        if (typeof value === "number" && !isKept(value, context?.source)) {
            throw new NumberError(context?.source ?? String(value));
        }
        return value;
    });
}

/** Whether ``value`` is the number that ``source`` says; a browser that gives no source is asked of the value alone. */
function isKept(value: number, source = String(value)): boolean {
    return Number.isFinite(value) && (Number.isSafeInteger(value) || !/^-?\d+$/u.test(source));
}

/** Why ``error``, thrown by `readJson`, says that a text is not read. */
export function whyNotRead(error: SyntaxError): string {
    return error instanceof NumberError ? error.message : `not JSON: ${error.message}`;
}
