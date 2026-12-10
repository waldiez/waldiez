/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { render } from "@testing-library/react";

import type { Flow } from "../flow";
import { FlowChips, flowChips } from "./FlowChips";

const flow = {
    schema: 1,
    id: "f",
    name: "F",
    engine: "ag2",
    participants: {},
    conversations: {},
    agent: { name: "desk", entry: "c", concurrency: 4 },
} as unknown as Flow;

test("a flow's chips say what it asks for, and the defaults when it says nothing", () => {
    expect(flowChips(flow)).toEqual(["schema 1", "engine · ag2", "agent · desk", "concurrency ×4"]);
    const plain = { ...flow, engine: undefined, agent: { name: "desk", entry: "c" } } as unknown as Flow;
    expect(flowChips(plain)).toEqual(["schema 1", "engine · wactorz", "agent · desk", "concurrency ×1"]);
});

test("a document that is not a flow has none", () => {
    expect(render(<FlowChips flow={undefined} />).container.innerHTML).toBe("");
});
