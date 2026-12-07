/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { asIs, choicesOf, wordsFor } from "./names";

test("a thing is shown as its name; with none, or one that is not text, as its id", () => {
    const words = wordsFor(
        { participants: { a: { name: "Writer" }, b: { name: " " }, c: { name: 3 }, d: 4 } },
        "participants",
    );
    expect(["a", "b", "c", "d"].map(words)).toEqual(["Writer", "b", "c", "d"]);
});

test("a name two share is told apart by the id, unless it is the id", () => {
    const words = wordsFor(
        { conversations: { x: { name: "Talk" }, y: { name: "Talk" }, talk: { name: "x" } } },
        "conversations",
    );
    expect(["x", "y", "talk"].map(id => words(id))).toEqual(["Talk (x)", "Talk (y)", "x"]);
});

test("an id the section does not have, or a section that is not an object, is shown as it is", () => {
    expect(wordsFor({ participants: { a: { name: "A" } } }, "participants")("gone")).toBe("gone");
    expect(wordsFor({ participants: [] }, "participants")("a")).toBe("a");
});

test("choices pair each id with its words", () => {
    expect(choicesOf(["m", "n"], asIs)).toEqual([
        ["m", "m"],
        ["n", "n"],
    ]);
});
