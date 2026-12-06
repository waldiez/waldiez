/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** What the editor says about a flow: each problem, and where it is. */

/** An error keeps a flow from loading; a warning is worth saying, and loads. */
export type Severity = "error" | "warning";

/** One thing wrong with (or worth saying about) a flow: a JSON pointer into it ("" is the whole file). */
export interface Problem {
    readonly pointer: string;
    readonly message: string;
    readonly severity: Severity;
}

/** A problem as the Python loader prints one: ``<pointer>: <message>``. */
export function problemText(problem: Problem): string {
    return `${problem.pointer === "" ? "/" : problem.pointer}: ${problem.message}`;
}

/**
 * ``text`` quoted as Python's `repr` quotes a string, so a message reads the
 * same whichever side wrote it: single quotes, unless the text holds one and
 * no double quote.
 */
export function quoted(text: string): string {
    const quote = text.includes("'") && !text.includes('"') ? '"' : "'";
    let body = "";
    for (const char of text) {
        body += escaped(char, quote);
    }
    return `${quote}${body}${quote}`;
}

const NAMED: Readonly<Record<string, string>> = { "\\": "\\\\", "\n": "\\n", "\r": "\\r", "\t": "\\t" };

function escaped(char: string, quote: string): string {
    const named = NAMED[char];
    if (named !== undefined) {
        return named;
    }
    if (char === quote) {
        return `\\${char}`;
    }
    const code = char.charCodeAt(0);
    return code < 0x20 || (code >= 0x7f && code < 0xa0) ? `\\x${code.toString(16).padStart(2, "0")}` : char;
}
