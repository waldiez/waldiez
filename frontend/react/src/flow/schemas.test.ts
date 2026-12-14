/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { refProblems } from "./schemas";

// The rest is in the cases both languages run (`tests/checks`).
test("a reference that is not even escaped right names nothing", () => {
    expect(refProblems({ $ref: "#/$defs/%zz", $defs: { zz: {} } })).toEqual([
        ["/$ref", "a $ref names a place in its own schema, as #/$defs/name does"],
    ]);
});
