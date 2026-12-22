/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Files dropped on the page, for a host that opens them. Only a drag of files
 * is taken: what the Library drags onto the canvas is the canvas's
 * (`canvas/dropping.ts`), and dragged text is the field's it falls on.
 */
import { useLayoutEffect, useState } from "react";

/** Whether the drag is of files from outside the page. */
function ofFiles(event: DragEvent): boolean {
    return event.dataTransfer?.types.includes("Files") === true;
}

/**
 * Tells ``onFile`` the file dropped anywhere on the page, the first of several;
 * without it, the browser would leave the page for the file. Whether files are
 * being dragged over the page, to show it takes them.
 */
export function useFileDrop(onFile: (file: File) => void): boolean {
    const [dragging, setDragging] = useState(false);
    // With the page, not after it: a drag is taken from the moment the page shows.
    useLayoutEffect(() => {
        const over = (event: DragEvent): void => {
            if (ofFiles(event)) {
                event.preventDefault();
                setDragging(true);
            }
        };
        const left = (event: DragEvent): void => {
            // From one element to the next is still over the page.
            if (!(event.relatedTarget instanceof Node)) {
                setDragging(false);
            }
        };
        const dropped = (event: DragEvent): void => {
            if (!ofFiles(event)) {
                return;
            }
            event.preventDefault();
            setDragging(false);
            const file = event.dataTransfer?.files[0];
            if (file !== undefined) {
                onFile(file);
            }
        };
        window.addEventListener("dragover", over);
        window.addEventListener("dragleave", left);
        window.addEventListener("drop", dropped);
        return () => {
            window.removeEventListener("dragover", over);
            window.removeEventListener("dragleave", left);
            window.removeEventListener("drop", dropped);
        };
    }, [onFile]);
    return dragging;
}
