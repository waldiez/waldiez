/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { renderHook } from "@testing-library/react";

import { dragFiles } from "../../../testing/dropping";
import { DROP_TYPE } from "../canvas";
import { useFileDrop } from "./fileDrop";

const FILE = new File(["{}"], "a.waldiez");

test("a file over the page is said, until it leaves the page or is dropped", () => {
    const heard: File[] = [];
    const onFile = (file: File): void => void heard.push(file);
    const { result } = renderHook(() => useFileDrop(onFile));
    expect(result.current).toBe(false);
    expect(dragFiles("dragover").defaultPrevented).toBe(true);
    expect(result.current).toBe(true);
    dragFiles("dragleave", [], { to: document.body }); // onto another of the page's elements
    expect(result.current).toBe(true);
    dragFiles("dragleave");
    expect(result.current).toBe(false);
    dragFiles("dragover");
    expect(dragFiles("drop", [FILE, new File([], "b.waldiez")]).defaultPrevented).toBe(true);
    expect(result.current).toBe(false);
    expect(heard).toEqual([FILE]);
    dragFiles("drop"); // a drop of no file
    expect(heard).toEqual([FILE]);
});

test("the Library's drags and dragged text are left to others, and nothing is heard once gone", () => {
    const onFile = vi.fn();
    const { result, unmount } = renderHook(() => useFileDrop(onFile));
    for (const type of [DROP_TYPE, "text/plain"]) {
        expect(dragFiles("dragover", [], { types: [type] }).defaultPrevented).toBe(false);
        expect(dragFiles("drop", [], { types: [type] }).defaultPrevented).toBe(false);
    }
    window.dispatchEvent(new Event("drop")); // a drop that says nothing of what it carries
    expect(result.current).toBe(false);
    unmount();
    dragFiles("drop", [FILE]);
    expect(onFile).not.toHaveBeenCalled();
});
