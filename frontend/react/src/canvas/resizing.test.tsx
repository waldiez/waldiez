/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen } from "@testing-library/react";
import { ReactFlowProvider, useReactFlow, useReactFlowStoreApi, type ReactFlowInstance } from "@xyflow/react";
import { useEffect, type ReactElement } from "react";

import { defined, example } from "../../../testing/flows";
import { parseFlow } from "../flow";
import { FlowCanvas } from "./FlowCanvas";

/** What the test reaches inside the canvas library: its viewport and the canvas's size. */
interface Reach {
    readonly flow: ReactFlowInstance;
    readonly resize: (width: number, height: number) => void;
}

function Reaching({ onReach }: { readonly onReach: (reach: Reach) => void }): null {
    const flow = useReactFlow();
    const { viewportStore } = useReactFlowStoreApi();
    useEffect(() => {
        onReach({
            flow,
            resize: (width, height) => {
                viewportStore.setState({ width, height });
            },
        });
    }, [flow, viewportStore, onReach]);
    return null;
}

function Canvas({ onReach }: { readonly onReach: (reach: Reach) => void }): ReactElement {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error("review.waldiez does not load");
    }
    return (
        <ReactFlowProvider>
            <FlowCanvas flow={parsed.flow} />
            <Reaching onReach={onReach} />
        </ReactFlowProvider>
    );
}

test("a view the reader moved stays, its middle in the middle, when the canvas is resized; Fit view fits again", async () => {
    let reach: Reach | undefined;
    render(
        <Canvas
            onReach={r => {
                reach = r;
            }}
        />,
    );
    const { flow, resize } = defined(reach);
    // Sized, and fitted (a fit ends a moment later).
    await act(async () => {
        resize(800, 600);
        await new Promise(resolve => setTimeout(resolve, 0));
    });
    await act(async () => {
        await flow.setViewport({ x: -100, y: 40, zoom: 0.5 });
    });
    act(() => {
        resize(900, 640);
    });
    expect(flow.getViewport()).toEqual({ x: -50, y: 60, zoom: 0.5 });
    await act(async () => {
        fireEvent.click(screen.getByRole("button", { name: /fit view/iu }));
        await Promise.resolve();
    });
    expect(flow.getViewport()).not.toEqual({ x: -50, y: 60, zoom: 0.5 });
});
