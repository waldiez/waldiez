/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { addedFrames, asFitted, keptCentred } from "./FlowCanvas";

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

test("a view still as a fit left it counts as fitted; one moved or zoomed since, or with no fit, does not", () => {
    const fitted = { x: 40, y: 250, zoom: 0.22 };
    expect(asFitted({ x: 40.2, y: 249.8, zoom: 0.2201 }, fitted)).toBe(true);
    expect(asFitted({ x: 60, y: 250, zoom: 0.22 }, fitted)).toBe(false);
    expect(asFitted({ x: 40, y: 250, zoom: 0.5 }, fitted)).toBe(false);
    expect(asFitted(fitted, undefined)).toBe(false);
});

test("a resized canvas keeps the view's zoom, and what was in its middle", () => {
    const view = { x: -500, y: 130, zoom: 0.5 };
    const kept = keptCentred(view, { width: 802, height: 668 }, { width: 787, height: 700 });
    expect(kept).toEqual({ x: -507.5, y: 146, zoom: 0.5 });
    // The flow's point at the middle before is at the middle after.
    const middle = (v: typeof view, w: number, h: number) => [(w / 2 - v.x) / v.zoom, (h / 2 - v.y) / v.zoom];
    expect(middle(kept, 787, 700)).toEqual(middle(view, 802, 668));
});
