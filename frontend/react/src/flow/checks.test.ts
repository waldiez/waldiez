/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { checkCases } from "../../../testing/flows";
import { checkFlow } from "./checks";
import { parseFlow } from "./parse";
import { problemText } from "./problems";

// The Python loader runs the same cases (`tests/test_check_cases.py`).
test.each(checkCases().map(([each, doc]) => [each.name, each, doc] as const))("%s", (_name, each, doc) => {
    const parsed = parseFlow(doc);
    if (!parsed.ok) {
        throw new Error(`the case's flow does not parse: ${JSON.stringify(parsed.problems)}`);
    }
    const found = checkFlow(parsed.flow).map(p => `${p.severity} ${problemText(p)}`);
    expect(found).toHaveLength(each.problems.length);
    found.forEach((line, i) => {
        const want = each.problems[i] ?? "";
        if (want.endsWith("…")) {
            expect(line.startsWith(want.slice(0, -1)), line).toBe(true);
        } else {
            expect(line).toBe(want);
        }
    });
});
