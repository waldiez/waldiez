/**
 * SPDX-License-Identifier: Apache-2.0
 */
import type { JsonObject } from "../flow";
import { getIn, isObject, pathOf, setIn } from "./doc";

const doc: JsonObject = { a: { b: [1, { c: "x" }] }, n: null };

test.each([
    [[], doc],
    [["a", "b", 1, "c"], "x"],
    [["a", "b", 5], undefined],
    [["a", "missing"], undefined],
    [["a", "b", "c"], undefined],
    [["n", "x"], undefined],
    [["toString"], undefined],
] as const)("the value at %j", (path, value) => {
    expect(getIn(doc, path)).toEqual(value);
});

test("a value is put without changing the document it came from", () => {
    const changed = setIn(doc, ["a", "b", 1, "c"], "y");
    expect(getIn(changed, ["a", "b", 1, "c"])).toBe("y");
    expect(getIn(doc, ["a", "b", 1, "c"])).toBe("x");
    expect(changed["n"]).toBeNull();
});

test("the objects on the way are made", () => {
    expect(setIn({}, ["x", "y"], 1)).toEqual({ x: { y: 1 } });
    expect(setIn({ x: 3 }, ["x", "y"], 1)).toEqual({ x: { y: 1 } });
});

test("undefined removes a key, or a list item", () => {
    expect(setIn(doc, ["a", "b", 0], undefined)).toEqual({ a: { b: [{ c: "x" }] }, n: null });
    expect(setIn(doc, ["n"], undefined)).toEqual({ a: doc["a"] });
    expect(setIn(doc, ["a", "b", 1], 2)).toEqual({ a: { b: [1, 2] }, n: null });
});

test.each([
    ["", []],
    ["/participants/writer/model", ["participants", "writer", "model"]],
    ["/conversations/c/participants/0", ["conversations", "c", "participants", 0]],
    ["/a~1b/c~0d/01", ["a/b", "c~d", "01"]],
] as const)("the pointer %j as a path", (pointer, path) => {
    expect(pathOf(pointer)).toEqual(path);
});

test("only an object is one", () => {
    expect([{}, [], null, "x", undefined].map(isObject)).toEqual([true, false, false, false, false]);
});
