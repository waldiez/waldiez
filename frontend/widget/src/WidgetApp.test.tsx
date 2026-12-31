/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example } from "../../testing/flows";
import render_, { HEIGHT } from "./index";
import { ANSWER_MS } from "./kernel";
import type { WidgetModel } from "./model";
import { WidgetApp } from "./WidgetApp";

/** A model as anywidget hands one over: traits to read and change, messages sent kept. */
class Model implements WidgetModel {
    readonly sent: Readonly<Record<string, unknown>>[] = [];
    private readonly listeners = new Map<string, Set<(...told: unknown[]) => void>>();

    constructor(private readonly traits: Record<string, unknown>) {}

    get(name: string): unknown {
        return this.traits[name];
    }
    on(event: string, callback: (...told: unknown[]) => void): void {
        const set = this.listeners.get(event) ?? new Set();
        this.listeners.set(event, set.add(callback));
    }
    off(event: string, callback: (...told: unknown[]) => void): void {
        this.listeners.get(event)?.delete(callback);
    }
    send(content: Readonly<Record<string, unknown>>): void {
        this.sent.push(content);
    }
    set(name: string, value: unknown): void {
        this.traits[name] = value;
        for (const callback of this.listeners.get(`change:${name}`) ?? []) {
            callback();
        }
    }
    /** What the view told the kernel, but for its asking for the events. */
    told(): Readonly<Record<string, unknown>>[] {
        return this.sent.filter(each => each["type"] !== "events");
    }
    /** The kernel sends the view ``content``. */
    say(content: unknown): void {
        for (const callback of this.listeners.get("msg:custom") ?? []) {
            callback(content);
        }
    }
    listening(): number {
        return [...this.listeners.values()].reduce((n, set) => n + set.size, 0);
    }
}

const SPEAKING = {
    event: "speaking",
    run: "r1",
    seq: 1,
    conversation: "review",
    depth: 0,
    turn: 1,
    speaker: "writer",
};
const ASKED = {
    id: "q1",
    run: "r1",
    text: "Approve?",
    options: ["APPROVED", "revise"],
    context: "the draft",
};

function model(): Model {
    return new Model({ flow: example("review.waldiez"), events: [], times: {}, questions: [] });
}

test("the run is drawn as the kernel tells it; an answer and Stop go back as messages", async () => {
    const user = userEvent.setup();
    const it = model();
    render(<WidgetApp model={it} />);
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
    act(() => {
        it.set("events", [SPEAKING]);
        it.set("times", { r1: { began: Date.now() - 3000 } });
        it.set("questions", [ASKED]);
    });
    expect(screen.getByText("0:03")).toBeDefined();
    const asking = screen.getByRole("form", { name: "Approve?" });
    await user.click(within(asking).getByRole("button", { name: "revise" }));
    await user.click(screen.getByRole("button", { name: "Stop run" }));
    expect(it.told()).toEqual([
        { type: "answer", id: "q1", answer: "revise" },
        { type: "stop", run: "r1" },
    ]);
});

test("a run started to be stepped is stepped from the view; another shows where it is held", async () => {
    const user = userEvent.setup();
    const it = model();
    const place = { conversation: "review", depth: 0, turn: 0, speaker: "writer" };
    const stop = { kind: "start", ...place, why: "start", transition: null };
    const paused = { event: "paused", run: "r1", seq: 1, stop, open: [], spent_usd: 0 };
    const again = { ...paused, seq: 2, stop: { ...stop, kind: "turn" } };
    it.set("events", [paused]);
    render(<WidgetApp model={it} />);
    const panel = screen.getByRole("region", { name: "Stepping" });
    expect(within(panel).queryByRole("button")).toBeNull();
    act(() => {
        it.set("stepped", true);
    });
    await user.click(within(panel).getByRole("button", { name: "Step" }));
    act(() => {
        it.set("events", [paused, again]);
    });
    await user.click(within(panel).getByRole("button", { name: "Go on" }));
    act(() => {
        it.set("events", [paused, again, { ...SPEAKING, seq: 3 }]);
    });
    await user.click(within(panel).getByRole("button", { name: "Pause" }));
    expect(it.told()).toEqual([
        { type: "step", run: "r1" },
        { type: "go", run: "r1" },
        { type: "pause", run: "r1" },
    ]);
});

test("changes told before the view first listens are not lost", () => {
    const it = model();
    const listen = it.on.bind(it);
    // The view has read its traits; the run tells more just before anything listens.
    it.on = (event, callback): void => {
        if (it.listening() === 0) {
            it.set("events", [SPEAKING]);
            it.set("questions", [ASKED]);
        }
        listen(event, callback);
    };
    render(<WidgetApp model={it} />);
    expect(screen.getByRole("form", { name: "Approve?" })).toBeDefined();
});

test("events sent one by one are followed, and those missed asked for", () => {
    const it = model();
    render(<WidgetApp model={it} />);
    const asked = it.sent.length;
    const turn = (seq: number, text: string): Record<string, unknown> => ({
        ...SPEAKING,
        event: "turn",
        seq,
        text,
        cost_usd: 0,
    });
    act(() => {
        it.say({ type: "event", event: turn(1, "the first") });
        it.say({ type: "event", event: turn(1, "the first") }); // told twice
        it.say({ type: "event", event: { event: "turn" } }); // of no place
        it.say({ type: "event" });
        it.say("?");
    });
    expect(screen.getAllByText("the first").length).toBeGreaterThan(0);
    expect(it.sent).toHaveLength(asked);
    act(() => {
        it.say({ type: "event", event: turn(3, "the third") });
    });
    expect(it.sent.slice(asked)).toEqual([{ type: "events" }]);
    expect(screen.queryByText("the third")).toBeNull();
    act(() => {
        it.set("events", [turn(1, "the first"), turn(2, "the second"), turn(3, "the third")]);
        it.set("events", []); // told late: nothing is forgotten
    });
    expect(screen.getAllByText("the third").length).toBeGreaterThan(0);
});

test("a run over asks the kernel for nothing", () => {
    const over = { event: "done", run: "r1", seq: 1, outcome: "success", reason: "", output: null };
    const it = new Model({ flow: example("review.waldiez"), events: [over], times: {}, questions: [] });
    render(<WidgetApp model={it} />);
    expect(it.sent).toEqual([]);
});

test("a kernel that does not answer is said not to, until it does", () => {
    vi.useFakeTimers();
    const it = model();
    it.set("events", [SPEAKING]);
    const { unmount } = render(<WidgetApp model={it} />);
    const stop = screen.getByRole("button", { name: "Stop run" });
    const wait = (): void => {
        act(() => {
            vi.advanceTimersByTime(ANSWER_MS);
        });
    };
    fireEvent.click(stop);
    act(() => {
        it.say({ type: "heard" });
    });
    wait();
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(stop);
    fireEvent.click(stop); // one wait for both
    wait();
    expect(screen.getByRole("alert").textContent).toContain("kernel has not answered");
    act(() => {
        it.say({ type: "heard" });
    });
    expect(screen.queryByRole("alert")).toBeNull();
    fireEvent.click(stop);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
    vi.useRealTimers();
});

test("a flow that cannot be drawn says why, and where", () => {
    render(<WidgetApp model={new Model({ flow: { schema: 1, name: 5 } })} />);
    const said = screen.getByRole("region", { name: "Not a flow" });
    const places = within(said)
        .getAllByRole("code")
        .map(code => code.textContent);
    expect(places).toContain("/"); // what the whole document lacks
    expect(places).toContain("/name");
});

test("rendered into a cell's element at its height, and taken out again", () => {
    const it = model();
    const el = document.createElement("div");
    document.body.append(el);
    let remove = (): void => undefined;
    act(() => {
        remove = render_.render({ model: it, el });
    });
    const view = el.querySelector<HTMLElement>(".wz-widget");
    expect(view?.style.height).toBe(HEIGHT);
    expect(within(el).getByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(it.listening()).toBeGreaterThan(0);
    act(() => {
        remove();
    });
    expect(el.childElementCount).toBe(0);
    expect(it.listening()).toBe(0);
    el.remove();
});
