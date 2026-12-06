/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The editor keeps where a node is dropped. The canvas here is a stand-in that
 * drops one: dragging itself is the canvas library's, which a test page
 * without layout cannot drive (`useDragging` is tested on its own).
 */
import { fireEvent, render, screen } from "@testing-library/react";
import type { ReactElement } from "react";

import { example } from "../../../testing/flows";
import type { FlowCanvasProps } from "../canvas";
import type { JsonObject } from "../flow";
import { Editor } from "./Editor";

vi.mock(import("../canvas"), async original => {
    const canvas = await original();
    function Dropping({ flow, onMove, onPickEdge, isEdgePicked }: FlowCanvasProps): ReactElement {
        const graph = canvas.flowGraph(flow);
        const triage = graph.nodes.find(n => n.id === "participant:desk:triage");
        const placed = flow.ui?.conversations?.["desk"]?.nodes?.["triage"];
        const outage = graph.edges.find(e => e.transition === "outage-check");
        return (
            <>
                <button
                    type="button"
                    onClick={() => {
                        if (outage !== undefined) {
                            onPickEdge?.(outage);
                        }
                    }}
                >
                    {outage !== undefined && isEdgePicked?.(outage) === true ? "edge picked" : "edge"}
                </button>
                <button
                    type="button"
                    onClick={() => {
                        if (triage !== undefined) {
                            onMove?.(triage, { x: 300, y: 90 });
                        }
                    }}
                >
                    {placed === undefined ? "laid out" : `at ${String(placed.x)},${String(placed.y)}`}
                </button>
            </>
        );
    }
    return { ...canvas, FlowCanvas: Dropping };
});

const button = (name: string | RegExp): HTMLButtonElement => screen.getByRole("button", { name });

test("a dropped node is kept in the flow; undo and reset forget it", () => {
    render(<Editor doc={example("support.waldiez") as JsonObject} />);
    expect(button("Reset layout").disabled).toBe(true);
    fireEvent.click(button("laid out"));
    expect(button("at 300,90")).toBeDefined();
    expect(button("Reset layout").disabled).toBe(false);
    fireEvent.click(button("Undo"));
    expect(button("laid out")).toBeDefined();
    fireEvent.click(button("Redo"));
    fireEvent.click(button("Reset layout"));
    expect(button("laid out")).toBeDefined();
    expect(button("Reset layout").disabled).toBe(true);
});

test("an edge picked on the canvas opens its transition, and is drawn as picked", () => {
    render(<Editor doc={example("support.waldiez") as JsonObject} />);
    fireEvent.click(button("edge"));
    expect(screen.getByRole("heading", { name: "Transition outage-check" })).toBeDefined();
    expect(button("edge picked")).toBeDefined();
});
