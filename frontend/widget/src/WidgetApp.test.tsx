/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { example } from "../../testing/flows";
import render_, { HEIGHT } from "./index";
import type { WidgetModel } from "./model";
import { WidgetApp } from "./WidgetApp";

/** A model as anywidget hands one over: traits to read and change, messages sent kept. */
class Model implements WidgetModel {
    readonly sent: Readonly<Record<string, unknown>>[] = [];
    private readonly listeners = new Map<string, Set<() => void>>();

    constructor(private readonly traits: Record<string, unknown>) {}

    get(name: string): unknown {
        return this.traits[name];
    }
    on(event: string, callback: () => void): void {
        const set = this.listeners.get(event) ?? new Set();
        this.listeners.set(event, set.add(callback));
    }
    off(event: string, callback: () => void): void {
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
    expect(it.sent).toEqual([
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
    it.set("events", [paused]);
    render(<WidgetApp model={it} />);
    const panel = screen.getByRole("region", { name: "Stepping" });
    expect(within(panel).queryByRole("button")).toBeNull();
    act(() => {
        it.set("stepped", true);
    });
    await user.click(within(panel).getByRole("button", { name: "Step" }));
    act(() => {
        it.set("events", [paused, { ...paused, seq: 2, stop: { ...stop, kind: "turn" } }]);
    });
    await user.click(within(panel).getByRole("button", { name: "Go on" }));
    act(() => {
        it.set("events", [paused, { ...SPEAKING, seq: 3 }]);
    });
    await user.click(within(panel).getByRole("button", { name: "Pause" }));
    expect(it.sent).toEqual([
        { type: "step", run: "r1" },
        { type: "go", run: "r1" },
        { type: "pause", run: "r1" },
    ]);
});

test("changes told before the view first listens are not lost", () => {
    const it = model();
    const told = it.get.bind(it);
    let quiet = true;
    // The view reads its traits; the run then tells more before anything listens.
    it.get = (name: string): unknown => {
        const value = told(name);
        if (name === "questions" && quiet) {
            quiet = false;
            it.set("events", [SPEAKING]);
            it.set("questions", [ASKED]);
        }
        return value;
    };
    render(<WidgetApp model={it} />);
    expect(screen.getByRole("form", { name: "Approve?" })).toBeDefined();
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
