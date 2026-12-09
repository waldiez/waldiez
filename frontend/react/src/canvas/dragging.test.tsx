/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { NodeChangeset } from "@xyflow/react";
import { act, renderHook } from "@testing-library/react";

import { useDragging } from "./FlowCanvas";
import type { GraphNode } from "./graph";
import type { CanvasNode } from "./nodes";

const START: GraphNode = { type: "start", id: "start:c", frame: "frame:c" };
const byId = new Map([[START.id, START]]);

function changes(
    ...list: ConstructorParameters<typeof NodeChangeset<CanvasNode>>[0] & object
): NodeChangeset<CanvasNode> {
    return new NodeChangeset<CanvasNode>(list);
}

test("a node is drawn where the pointer has it until it is dropped, then told of, rounded", () => {
    const moves: [GraphNode, { x: number; y: number }][] = [];
    const { result } = renderHook(() =>
        useDragging(byId, (node, at) => {
            moves.push([node, at]);
        }),
    );
    act(() => {
        result.current.follow(
            changes(
                { type: "position", id: START.id, position: { x: 1.4, y: 2 }, dragging: true },
                { type: "position", id: "other", position: { x: 9, y: 9 }, dragging: false },
                { type: "position", id: "unplaced", dragging: true },
            ),
        );
    });
    expect([...result.current.moving]).toEqual([[START.id, { x: 1.4, y: 2 }]]);
    act(() => {
        result.current.follow(changes({ type: "select", id: START.id, selected: true }));
    });
    expect(result.current.moving.size).toBe(1);
    act(() => {
        result.current.drop(undefined, { id: START.id, position: { x: 10.6, y: 20.2 } } as CanvasNode);
    });
    expect(moves).toEqual([[START, { x: 11, y: 20 }]]);
    expect(result.current.moving.size).toBe(0);
});

test("without anyone to tell, a drop only ends the drag", () => {
    const { result } = renderHook(() => useDragging(byId, undefined));
    act(() => {
        result.current.drop(undefined, { id: START.id, position: { x: 1, y: 1 } } as CanvasNode);
    });
    expect(result.current.moving.size).toBe(0);
});

test("an arrow key's step is placed at once; a drag's own last step is left to its drop", () => {
    const moves: [GraphNode, { x: number; y: number }][] = [];
    const { result } = renderHook(() =>
        useDragging(byId, (node, at) => {
            moves.push([node, at]);
        }),
    );
    act(() => {
        result.current.follow(
            changes({ type: "position", id: START.id, position: { x: 5.2, y: 0 }, dragging: false }),
        );
    });
    expect(moves).toEqual([[START, { x: 5, y: 0 }]]);
    act(() => {
        result.current.follow(
            changes({ type: "position", id: START.id, position: { x: 7, y: 7 }, dragging: true }),
        );
        result.current.follow(
            changes({ type: "position", id: START.id, position: { x: 8, y: 8 }, dragging: false }),
        );
        result.current.follow(changes({ type: "position", id: START.id }));
    });
    expect(moves).toHaveLength(1);
    act(() => {
        result.current.drop(undefined, { id: START.id, position: { x: 8, y: 8 } } as CanvasNode);
    });
    expect(moves).toEqual([
        [START, { x: 5, y: 0 }],
        [START, { x: 8, y: 8 }],
    ]);
});
