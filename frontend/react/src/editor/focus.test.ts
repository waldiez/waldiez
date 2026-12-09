/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { focusField } from "./focus";

function fields(html: string): HTMLElement {
    const root = document.createElement("div");
    root.innerHTML = html;
    document.body.append(root);
    return root;
}

test("the field at the pointer is focused, or the nearest one above it", () => {
    const root = fields(`
        <div data-at="/participants/w/prompt"><textarea id="prompt"></textarea></div>
        <div data-at="/participants/w/prompt"><input id="again"></div>
        <div data-at="/participants/w"><button id="whole">x</button></div>
        <div data-at="/participants/w/empty"></div>`);
    expect(focusField(root, "/participants/w/prompt/2")).toBe(true);
    expect(document.activeElement?.id).toBe("prompt");
    expect(focusField(root, "/participants/w/empty")).toBe(true); // no box there: the one above
    expect(document.activeElement?.id).toBe("whole");
    expect(focusField(root, "/models/m")).toBe(false);
    expect(focusField(null, "/x")).toBe(false);
    root.remove();
});
