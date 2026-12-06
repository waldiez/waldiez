/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { known, lastOf } from "./rules";

test("a run ends with the last of then, else the entry", () => {
    expect(lastOf({ name: "a", entry: "one" })).toBe("one");
    expect(lastOf({ name: "a", entry: "one", then: ["two", "three"] })).toBe("three");
});

test("a key a map was built to hold is there, or the build is wrong", () => {
    const map = new Map([["a", 1]]);
    expect(known(map, "a")).toBe(1);
    expect(() => known(map, "b")).toThrow("b is not among a");
});
