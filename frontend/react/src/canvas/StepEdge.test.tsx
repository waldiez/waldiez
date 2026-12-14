/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render } from "@testing-library/react";
import { getSmoothStepPath, Position } from "@xyflow/react";

import { labelPoint, StepEdge } from "./StepEdge";

/** An edge from the left to the right, down by ``down``, turning ``turn`` of the way along. */
function edge(down: number, turn = 0.5): { readonly path: string; readonly x: number; readonly y: number } {
    const [path, x, y] = getSmoothStepPath({
        sourceX: 0,
        sourceY: 100,
        sourcePosition: Position.Right,
        targetX: 400,
        targetY: 100 + down,
        targetPosition: Position.Left,
        stepPosition: turn,
    });
    return { path, x, y };
}

test("a label halfway along a level edge stays there", () => {
    const { path, x, y } = edge(0);
    expect(labelPoint(path, { x, y }, 60)).toEqual({ x: 200, y: 100 });
});

test("a label across an upright run goes to the level one beside it, clear of the corner", () => {
    const { path, x, y } = edge(80);
    expect([x, y]).toEqual([200, 140]);
    const at = labelPoint(path, { x, y }, 60);
    expect(at.y).toBe(100);
    expect(at.x).toBeGreaterThan(150);
    expect(at.x + 30).toBeLessThan(200);
});

test("it takes the longest level run, before the turn or after it", () => {
    const late = edge(80, 0.9);
    expect(labelPoint(late.path, late, 60).y).toBe(100);
    const early = edge(80, 0.1);
    const at = labelPoint(early.path, early, 60);
    expect(at.y).toBe(180);
    expect(at.x - 30).toBeGreaterThan(early.x);
});

test("a label no level run has room for stays halfway", () => {
    const { path, x, y } = edge(80);
    expect(labelPoint(path, { x, y }, 300)).toEqual({ x, y });
    expect(labelPoint("M0 0L 0,90", { x: 0, y: 45 }, 20)).toEqual({ x: 0, y: 45 });
});

test("an edge is drawn with its label, or with none", () => {
    const ends = {
        id: "e",
        source: "a",
        target: "b",
        sourceX: 0,
        sourceY: 100,
        sourcePosition: Position.Right,
        targetX: 400,
        targetY: 180,
        targetPosition: Position.Left,
    } as const;
    const { container, rerender } = render(
        <svg>
            <StepEdge {...ends} label="start" markerEnd="url(#arrow)" />
        </svg>,
    );
    expect(container.querySelector("text")?.textContent).toBe("start");
    expect(container.querySelector(".react-flow__edge-path")?.getAttribute("marker-end")).toBe("url(#arrow)");
    rerender(
        <svg>
            <StepEdge {...ends} />
        </svg>,
    );
    expect(container.querySelector("text")).toBeNull();
    expect(container.querySelector(".react-flow__edge-path")).not.toBeNull();
});
