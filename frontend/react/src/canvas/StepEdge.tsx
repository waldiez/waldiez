/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * An edge in level and upright runs, its label on a level one. The canvas
 * library puts a label halfway along, which for an edge between different
 * heights is across its upright run, hiding it.
 */
import { BaseEdge, getSmoothStepPath, type SmoothStepEdgeProps } from "@xyflow/react";
import type { ReactElement } from "react";

import { labelWidth } from "./rows";

/** A point on the canvas. */
interface Point {
    readonly x: number;
    readonly y: number;
}

/** A level run of an edge, from its left to its right. */
interface Level {
    readonly left: number;
    readonly right: number;
    readonly y: number;
}

/** How far apart two heights may be and still be one: a path's numbers are not exact. */
const SAME = 0.5;

export function StepEdge({ label, pathOptions, markerEnd = "", ...edge }: SmoothStepEdgeProps): ReactElement {
    const [path, x, y] = getSmoothStepPath({ ...edge, ...pathOptions });
    const at = typeof label === "string" ? labelPoint(path, { x, y }, labelWidth(label)) : { x, y };
    return (
        <BaseEdge id={edge.id} path={path} label={label} labelX={at.x} labelY={at.y} markerEnd={markerEnd} />
    );
}

/**
 * Where a label ``width`` wide goes on ``path``: ``halfway`` when that is on a
 * level run, else on the longest level run, as near to it as the label fits;
 * ``halfway`` still when it fits on none.
 */
export function labelPoint(path: string, halfway: Point, width: number): Point {
    const levels = levelsOf(path);
    const on = levels.some(
        ({ left, right, y }) => Math.abs(y - halfway.y) < SAME && left <= halfway.x && halfway.x <= right,
    );
    const longest = levels.toSorted((a, b) => b.right - b.left - (a.right - a.left))[0];
    if (on || longest === undefined || longest.right - longest.left < width) {
        return halfway;
    }
    const x = Math.min(Math.max(halfway.x, longest.left + width / 2), longest.right - width / 2);
    return { x, y: longest.y };
}

/** The level runs of ``path``: its lines (``L``), each from where the command before it ended. */
function levelsOf(path: string): Level[] {
    const ends = path.split(/(?=[A-Z])/u).map(command => {
        // Every command the library draws with (M, L, Q) ends in the point it goes to.
        const [x, y] = command
            .slice(1)
            .trim()
            .split(/[\s,]+/u)
            .slice(-2)
            .map(Number) as [number, number];
        return { line: command.startsWith("L"), x, y };
    });
    return ends.flatMap((to, index) => {
        const from = ends[index - 1];
        return to.line && from !== undefined && Math.abs(from.y - to.y) < SAME
            ? [{ left: Math.min(from.x, to.x), right: Math.max(from.x, to.x), y: to.y }]
            : [];
    });
}
