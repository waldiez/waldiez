/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render, screen } from "@testing-library/react";
import type { ReactElement } from "react";

import { example } from "../../../testing/flows";
import { parseFlow } from "../flow";
import { FlowView } from "./FlowView";
import { Standing } from "./Standing";

function Drawn({ broken }: { readonly broken: unknown }): ReactElement {
    if (broken !== undefined) {
        // eslint-disable-next-line @typescript-eslint/only-throw-error -- what a library throws need not be one
        throw broken;
    }
    return <p>drawn</p>;
}

const show = (broken: unknown, given: string): ReactElement => (
    <>
        <h1>The page</h1>
        <Standing given={given} what="This flow" left={<button type="button">Download</button>}>
            <Drawn broken={broken} />
        </Standing>
    </>
);

test("what cannot be drawn says why in its place, the page stays, and something else is tried", () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    const { rerender } = render(show(new Error("no such node"), "a"));
    expect(screen.getByRole("heading", { name: "The page" })).toBeDefined();
    expect(screen.getByRole("alert").textContent).toContain("This flow could not be drawn: no such node");
    expect(screen.getByRole("button", { name: "Download" })).toBeDefined();
    rerender(show(undefined, "a"));
    expect(screen.getByRole("alert")).toBeDefined();
    rerender(show(undefined, "b"));
    expect(screen.getByText("drawn")).toBeDefined();
    rerender(show("just text", "c"));
    expect(screen.getByRole("alert").textContent).toContain("just text");
});

test("the canvas library's rules hold inside a view only, but for its animations", () => {
    render(show(undefined, "a"));
    const styles = document.querySelector("style")?.textContent ?? "";
    const scoped = styles.indexOf(":where(.waldiez) {");
    expect(scoped).toBeGreaterThan(-1);
    expect(styles.indexOf("@keyframes dashdraw")).toBeLessThan(scoped);
    expect(styles.slice(0, scoped)).not.toContain(".react-flow");
    expect(styles.slice(scoped)).not.toContain("@keyframes dashdraw");
});

test("two views on a page name their arrowheads apart, by names a url() can hold", () => {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error("the example is a flow");
    }
    render(
        <>
            <FlowView flow={parsed.flow} />
            <FlowView flow={parsed.flow} />
        </>,
    );
    const ids = [...document.querySelectorAll("marker")].map(marker => marker.id);
    expect(ids.length).toBeGreaterThan(1);
    expect(new Set(ids).size).toBe(ids.length);
    const canvases = [...document.querySelectorAll(".react-flow")].map(canvas => canvas.id);
    expect(new Set(canvases).size).toBe(2);
    expect(canvases.join("")).toMatch(/^[\w-]+$/);
});
