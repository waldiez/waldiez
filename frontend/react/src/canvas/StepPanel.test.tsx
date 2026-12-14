/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { axeRun } from "../../../testing/axe";
import { defined, example, put } from "../../../testing/flows";
import { parseFlow, type Flow, type JsonObject } from "../flow";
import { follow, NO_RUNS, type RunEvent, type Runs, type RunStop } from "../run";
import { canvasEdges } from "./FlowCanvas";
import { FlowView } from "./FlowView";
import { flowGraph } from "./graph";
import { RunFigures } from "./RunFigures";
import type { Stepping } from "./StepPanel";

function review(): Flow {
    const data = example("review.waldiez");
    put(data, "conversations.review.name", "Review");
    put(data, "participants.writer.name", "Ada");
    const parsed = parseFlow(data);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

const REVIEW = review();
const PLACE = { conversation: "review", depth: 0, turn: 0, speaker: "writer" } as const;
const START: RunStop = { kind: "start", ...PLACE, why: "start", transition: null };
const FIRST: RunStop = { ...START, kind: "turn" };

function paused(stop: RunStop, context: JsonObject = {}): RunEvent {
    const { conversation, depth, turn, speaker } = stop;
    const open = [{ conversation, depth, turn, speaker, context }];
    return { event: "paused", run: "r1", stop, open, spent_usd: 0 };
}

const SPEAKING: RunEvent = { event: "speaking", run: "r1", ...PLACE, turn: 1, cost_usd: 0 };
const SAID: RunEvent = { event: "turn", run: "r1", ...PLACE, turn: 1, text: "v1", cost_usd: 0 };
const DONE: RunEvent = {
    event: "done",
    run: "r1",
    outcome: "stopped",
    conversation: null,
    reason: "stopped",
    output: null,
    total_cost_usd: null,
};

function runsOf(...events: readonly RunEvent[]): Runs {
    return events.reduce(follow, NO_RUNS);
}

/** A host that steps run r1, and what it was told; each telling reaches it unless ``reached`` says not. */
function hosted(reached: () => Promise<boolean> = () => Promise.resolve(true)): {
    readonly stepping: Stepping;
    readonly told: string[];
} {
    const told: string[] = [];
    const tell = (what: string) => (run: string) => {
        told.push(`${what} ${run}`);
        return reached();
    };
    return {
        told,
        stepping: {
            can: run => run === "r1",
            onStep: tell("step"),
            onGo: tell("go"),
            onPause: tell("pause"),
        },
    };
}

const panel = (): HTMLElement => screen.getByRole("region", { name: "Stepping" });
const status = (): string | null => within(panel()).getByRole("status").textContent;
const button = (name: string): HTMLElement => within(panel()).getByRole("button", { name });
/** The buttons that can be pressed now. */
const offered = (): (string | null)[] =>
    within(panel())
        .getAllByRole("button")
        .filter(each => each.getAttribute("aria-disabled") === "false")
        .map(each => each.textContent);

test("a held run says what comes next, at each kind of stop", () => {
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(START))} />);
    expect(status()).toBe("Paused. Next: Review starts");
    const after = { ...PLACE, turn: 2, speaker: "critic" };
    const stops: readonly (readonly [RunStop, string])[] = [
        [FIRST, "Ada takes turn 1 of Review"],
        [
            { kind: "transition", ...after, why: "transition approved", transition: "approved" },
            "transition approved is taken, after critic spoke",
        ],
        [{ kind: "end", ...after, why: "approved", transition: null }, "Review ends (approved)"],
        // What the flow does not have is said by its id.
        [{ ...FIRST, conversation: "gone", speaker: "nobody" }, "nobody takes turn 1 of gone"],
    ];
    for (const [stop, words] of stops) {
        rerender(<FlowView flow={REVIEW} runs={runsOf(paused(stop))} />);
        expect(status()).toBe(`Paused. Next: ${words}`);
    }
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("paused")).toBeDefined();
});

test("a held turn says what chose its speaker", () => {
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(FIRST))} />);
    expect(within(panel()).getByText("Why: the conversation starts with them")).toBeDefined();
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused({ ...FIRST, why: "critic handed off" }))} />);
    expect(within(panel()).getByText("Why: critic handed off")).toBeDefined();
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(START))} />);
    expect(within(panel()).queryByText(/^Why/)).toBeNull();
});

test("the context of the conversation it is held in is there to open, when it has any", () => {
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(FIRST, { tone: "dry" }))} />);
    const context = defined(within(panel()).getByText("Context of Review").closest("details"));
    expect(context.querySelector("pre")?.textContent).toBe('{\n  "tone": "dry"\n}');
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(FIRST))} />);
    expect(within(panel()).queryByText("Context of Review")).toBeNull();
    rerender(<FlowView flow={REVIEW} runs={runsOf({ ...paused(FIRST), open: [] } as RunEvent)} />);
    expect(within(panel()).queryByText("Context of Review")).toBeNull();
});

test("a run its host steps is answered once at each pause, and keeps the keyboard's place", async () => {
    const user = userEvent.setup();
    const { stepping, told } = hosted();
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(START))} stepping={stepping} />);
    expect(offered()).toEqual(["Step", "Go on"]);
    await user.click(button("Step"));
    await user.click(button("Step"));
    await user.click(button("Go on"));
    expect(told).toEqual(["step r1"]);
    expect(offered()).toEqual([]);
    expect(document.activeElement).toBe(button("Go on"));
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(START), paused(FIRST))} stepping={stepping} />);
    expect(offered()).toEqual(["Step", "Go on"]);
    await user.keyboard("{Enter}");
    expect(told).toEqual(["step r1", "go r1"]);
});

test("a run that goes can be paused, once until it is held", async () => {
    const user = userEvent.setup();
    const { stepping, told } = hosted();
    const going = [paused(START), SPEAKING];
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(...going)} stepping={stepping} />);
    expect(status()).toBe("Going on");
    expect(offered()).toEqual(["Pause"]);
    await user.click(button("Pause"));
    expect(told).toEqual(["pause r1"]);
    expect(status()).toBe("Pausing at the next stop");
    expect(offered()).toEqual([]);
    rerender(<FlowView flow={REVIEW} runs={runsOf(...going, SAID)} stepping={stepping} />);
    expect(status()).toBe("Pausing at the next stop");
    // Held, then let go by someone else: this pause was had, and another can be asked for.
    const held = [...going, SAID, paused({ ...FIRST, turn: 1, speaker: "critic" })];
    rerender(<FlowView flow={REVIEW} runs={runsOf(...held)} stepping={stepping} />);
    expect(offered()).toEqual(["Step", "Go on"]);
    const gone: RunEvent = { ...SPEAKING, turn: 2, speaker: "critic" };
    rerender(<FlowView flow={REVIEW} runs={runsOf(...held, gone)} stepping={stepping} />);
    expect(status()).toBe("Going on");
    expect(offered()).toEqual(["Pause"]);
});

test("what did not reach the run can be asked again", async () => {
    const user = userEvent.setup();
    const { stepping, told } = hosted(() => Promise.resolve(false));
    render(<FlowView flow={REVIEW} runs={runsOf(paused(START))} stepping={stepping} />);
    await user.click(button("Step"));
    expect(offered()).toEqual(["Step", "Go on"]);
    await user.click(button("Step"));
    expect(told).toEqual(["step r1", "step r1"]);
});

test("a telling that fails late leaves what was asked since alone", async () => {
    const user = userEvent.setup();
    let failed: (reached: boolean) => void = () => undefined;
    const first = new Promise<boolean>(resolve => {
        failed = resolve;
    });
    const answers = [first, Promise.resolve(true)];
    const { stepping } = hosted(() => defined(answers.shift()));
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(START))} stepping={stepping} />);
    await user.click(button("Step"));
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(START), paused(FIRST))} stepping={stepping} />);
    await user.click(button("Step"));
    await act(async () => {
        failed(false);
        await first;
    });
    expect(offered()).toEqual([]);
});

test("a run this host does not step has no buttons, nor one that is over", () => {
    const { stepping } = hosted();
    const others: Stepping = { ...stepping, can: () => false };
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(START))} stepping={others} />);
    expect(status()).toBe("Paused. Next: Review starts");
    expect(within(panel()).queryAllByRole("button")).toEqual([]);
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(START), SPEAKING)} stepping={others} />);
    expect(screen.queryByRole("region", { name: "Stepping" })).toBeNull();
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(START), DONE)} stepping={stepping} />);
    expect(screen.queryByRole("region", { name: "Stepping" })).toBeNull();
});

test("the canvas marks where a run is held: the frame, then the card", () => {
    const held = (name: string): string | null =>
        screen.getByRole("group", { name }).querySelector("[data-held]")?.getAttribute("data-held") ?? null;
    const { rerender } = render(<FlowView flow={REVIEW} runs={runsOf(paused(START))} />);
    expect(held("Conversation Review, turn 0 of 6, starts next")).toBe("true");
    expect(held("Ada, llm")).toBe("false");
    rerender(<FlowView flow={REVIEW} runs={runsOf(paused(FIRST))} />);
    expect(held("Conversation Review, turn 0 of 6")).toBe("false");
    expect(held("Ada, llm, speaks next")).toBe("true");
    const last: RunStop = { ...FIRST, kind: "end", turn: 1, why: "approved" };
    rerender(<FlowView flow={REVIEW} runs={runsOf(SAID, paused(last))} />);
    expect(held("Conversation Review, turn 1 of 6, ends next")).toBe("true");
    expect(held("Ada, llm, speaking")).toBe("false");
});

test("who spoke last elsewhere is not speaking in the conversation a run is held in", () => {
    const elsewhere: RunEvent = { ...SAID, conversation: "inner", depth: 1 };
    const stop: RunStop = { ...FIRST, turn: 1, speaker: "critic" };
    render(<FlowView flow={REVIEW} runs={runsOf(elsewhere, paused(stop))} />);
    expect(screen.getByRole("group", { name: "Ada, llm" })).toBeDefined();
});

test("the edge of the transition a run is held at is marked, and no other", () => {
    const graph = flowGraph(REVIEW);
    const held = (stop: RunStop): (string | undefined)[] =>
        canvasEdges(graph, undefined, stop)
            .filter(edge => edge.className?.includes("wz-edge-held") === true)
            .map(edge => edge.ariaLabel);
    const stop: RunStop = {
        kind: "transition",
        ...PLACE,
        why: "transition approved",
        transition: "approved",
    };
    expect(held(stop)).toEqual([expect.stringMatching(/^Transition from critic to the end.*, taken next$/)]);
    expect(held({ ...stop, transition: "other" })).toEqual([]);
    expect(held({ ...stop, conversation: "other" })).toEqual([]);
    expect(held(FIRST)).toEqual([]);
});

test("a held run's figures are those of the conversation it is held in", () => {
    const run = defined(runsOf(paused(START)).byId.get("r1"));
    render(<RunFigures flow={REVIEW} run={run} />);
    expect(screen.getByLabelText("Run #1").textContent).toBe("Turn0 / 6Cost$0.00");
});

test("the panel has no accessibility problems", async () => {
    const { stepping } = hosted();
    render(<FlowView flow={REVIEW} runs={runsOf(paused(FIRST, { tone: "dry" }))} stepping={stepping} />);
    expect((await axeRun(panel())).violations).toEqual([]);
});
