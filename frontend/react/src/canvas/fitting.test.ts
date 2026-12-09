/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { addedFrames } from "./FlowCanvas";

const shown: [string, string][] = [
    ["frame:a", "frame:a"],
    ["participant:a:x", "frame:a"],
];

test("what was added is fitted by its frames; a flow just opened, another one, or a deletion, whole", () => {
    expect(addedFrames(undefined, shown)).toEqual([]);
    expect(addedFrames(new Set(["frame:a"]), shown)).toEqual(["frame:a"]); // a card added to a
    const grown: [string, string][] = [...shown, ["frame:b", "frame:b"], ["participant:b:y", "frame:b"]];
    expect(addedFrames(new Set(shown.map(([id]) => id)), grown)).toEqual(["frame:b"]);
    expect(addedFrames(new Set(["frame:z"]), shown)).toEqual([]); // all of it new
    expect(addedFrames(new Set(grown.map(([id]) => id)), shown)).toEqual([]); // fewer
});
