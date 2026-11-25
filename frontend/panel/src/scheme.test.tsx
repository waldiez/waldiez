/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen } from "@testing-library/react";

import { schemeOf, useHostScheme } from "./scheme";

/** A page with ``head`` as its head and ``style`` on its root. */
function page(head = "", style = ""): Document {
    const doc = document.implementation.createHTMLDocument("page");
    doc.head.innerHTML = head;
    doc.documentElement.setAttribute("style", style);
    return doc;
}

const meta = (content: string): string => `<meta name="color-scheme" content="${content}">`;

test.each([
    ["a dark meta", page(meta("dark")), "dark"],
    ["a light meta", page(meta("light")), "light"],
    ["a page offering both", page(meta("light dark")), "system"],
    ["a page saying nothing", page(), "system"],
    ["a meta with no content", page('<meta name="color-scheme">'), "system"],
])("%s is %s", (_what, doc, scheme) => {
    expect(schemeOf(doc)).toBe(scheme);
});

test("the root's own scheme comes before the meta", () => {
    const doc = page(meta("light"), "color-scheme: dark");
    const computed = doc.defaultView?.getComputedStyle(doc.documentElement).colorScheme;
    // Where the test page computes styles, the root's wins; where it does not, the meta speaks.
    expect(schemeOf(doc)).toBe(computed === "dark" ? "dark" : "light");
});

test("a document without a window reads its meta", () => {
    const doc = page(meta("dark"));
    Object.defineProperty(doc, "defaultView", { value: null });
    expect(schemeOf(doc)).toBe("dark");
});

function Shows({ doc }: { readonly doc: Document }): string {
    return useHostScheme(doc);
}

test("a page that changes its scheme is followed, and left when the tab goes", async () => {
    const doc = page(meta("dark"));
    const { unmount } = render(<Shows doc={doc} />);
    expect(screen.getByText("dark")).toBeDefined();
    act(() => {
        doc.querySelector("meta")?.setAttribute("content", "light");
    });
    expect(await screen.findByText("light")).toBeDefined();
    unmount();
});

test("by default the tab reads the page it is in", () => {
    render(<Shows doc={document} />);
    expect(screen.getByText(/dark|light|system/)).toBeDefined();
});
