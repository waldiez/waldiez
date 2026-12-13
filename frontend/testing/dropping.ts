/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act } from "@testing-library/react";

/** A drag event of ``files`` over the page, as a browser fires one; ``types`` is what the drag says it carries. */
export function dragFiles(
    type: "dragover" | "dragleave" | "drop",
    files: readonly File[] = [],
    { types = ["Files"], to = null }: { readonly types?: readonly string[]; readonly to?: Node | null } = {},
): Event {
    const event = new Event(type, { bubbles: true, cancelable: true });
    Object.defineProperty(event, "dataTransfer", { value: { files, types } });
    Object.defineProperty(event, "relatedTarget", { value: to });
    act(() => {
        window.dispatchEvent(event);
    });
    return event;
}
