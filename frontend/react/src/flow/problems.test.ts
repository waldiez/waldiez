/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { problemText, quoted } from "./problems";

test("a problem about the whole file is at /", () => {
    expect(problemText({ pointer: "", message: "not JSON", severity: "error" })).toBe("/: not JSON");
    expect(problemText({ pointer: "/id", message: "bad", severity: "warning" })).toBe("/id: bad");
});

test.each([
    ["plain", "'plain'"],
    ["it's", `"it's"`],
    [`it's "so"`, `'it\\'s "so"'`],
    ["a\\b", "'a\\\\b'"],
    ["tab\there\nline\r", "'tab\\there\\nline\\r'"],
    ["\x01\x7f\x9f", "'\\x01\\x7f\\x9f'"],
    ["é ✓", "'é ✓'"],
])("%j is quoted as Python's repr quotes it", (text, expected) => {
    expect(quoted(text)).toBe(expected);
});
