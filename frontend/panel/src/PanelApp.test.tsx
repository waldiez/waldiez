/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { axeRun } from "../../testing/axe";
import { example, put, type Json } from "../../testing/flows";
import type { Answer, PanelHost } from "./host";
import { MEMORY, newMemory, STARTED_KEY } from "./memory";
import { PanelApp, RELIST_EVERY_MS } from "./PanelApp";
import { RELIST_GAP_MS } from "./relist";

beforeEach(() => {
    sessionStorage.clear(); // the tab keeps its flow there, and which runs it started
    MEMORY.keep(new Map());
    MEMORY.inputs.clear();
});

/** A dashboard as the panel sees it, which a test drives. */
class FakeHost implements PanelHost {
    readonly apiVersion = 1;
    path: string[] = [];
    requests: string[] = [];
    answers: Answer<unknown>[] = [];
    /** What is answered at each of these paths, whenever it is asked. */
    readonly known = new Map<string, Answer<unknown>>();
    private readonly routeHandlers = new Set<(path: string[]) => void>();
    private readonly subscribers = new Map<string, (topic: string, payload: unknown) => void>();

    constructor(...answers: Answer<unknown>[]) {
        this.answers = answers;
    }

    route(): string[] {
        return this.path;
    }

    onRoute(handler: (path: string[]) => void): () => void {
        this.routeHandlers.add(handler);
        return () => this.routeHandlers.delete(handler);
    }

    navigate(path: string[]): void {
        this.path = path;
        for (const handler of this.routeHandlers) {
            handler(path);
        }
    }

    /** The listings of the flows read, in order. */
    listings(): string[] {
        return this.requests.filter(path => path !== "/api/questions");
    }

    async request(path: string): Promise<Answer<unknown>> {
        this.requests.push(path);
        if (path === "/api/questions") {
            return Promise.resolve({ ok: true, value: { open: [] } }); // none waits on a person
        }
        const known = this.known.get(path);
        if (known !== undefined) {
            return Promise.resolve(known);
        }
        const answer = this.answers.length > 1 ? this.answers.shift() : this.answers[0];
        return Promise.resolve(answer ?? { ok: false, error: "no answer" });
    }

    subscribe(filter: string, handler: (topic: string, payload: unknown) => void): () => void {
        this.subscribers.set(filter, handler);
        return () => this.subscribers.delete(filter);
    }

    /** Delivers an event, and lets what it starts (a read of the questions) settle. */
    async send(topic: string, payload: unknown): Promise<void> {
        await act(async () => {
            for (const handler of this.subscribers.values()) {
                handler(topic, payload);
            }
            await Promise.resolve();
        });
    }

    get subscribed(): string[] {
        return [...this.subscribers.keys()];
    }
}

function listing(...agents: [string, Json][]): Answer<unknown> {
    return { ok: true, value: { flows: agents.map(([agent, flow]) => ({ agent, flow })) } };
}

const REVIEW = example("review.waldiez");
const SUPPORT = example("support.waldiez");

test("the flows running here are listed, and the first is shown", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW], ["desk", SUPPORT]));
    render(<PanelApp host={host} />);
    expect(screen.getByText(/Reading the flows/)).toBeDefined();
    const tabs = await screen.findByRole("navigation", { name: "Flow agents" });
    expect(
        within(tabs)
            .getAllByRole("button")
            .map(b => b.textContent),
    ).toEqual(["draft-review", "desk", "Editor"]);
    expect(within(tabs).getByRole("button", { name: "draft-review" }).getAttribute("aria-current")).toBe(
        "page",
    );
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(host.listings()).toEqual(["/api/waldiez/flows"]);
    expect(host.subscribed).toEqual(["extensions/waldiez/+/turns"]);
});

test("the address picks the flow shown, and a tab moves the address", async () => {
    const user = userEvent.setup();
    const host = new FakeHost(listing(["draft-review", REVIEW], ["desk", SUPPORT]));
    host.path = ["desk"];
    render(<PanelApp host={host} />);
    expect(await screen.findByRole("heading", { name: "Support desk" })).toBeDefined();
    await user.click(screen.getByRole("button", { name: "draft-review" }));
    expect(host.path).toEqual(["draft-review"]);
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
});

test("an address naming no agent here says so", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    host.path = ["gone"];
    render(<PanelApp host={host} />);
    expect(await screen.findByText("No flow agent called gone runs here.")).toBeDefined();
});

test("a run's events are followed live", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    render(<PanelApp host={host} />);
    await screen.findByRole("heading", { name: "Draft review" });
    const turn = {
        run: "r1",
        event: "turn",
        conversation: "review",
        depth: 0,
        turn: 1,
        speaker: "writer",
        text: "v1",
        cost_usd: 0,
    };
    await host.send("extensions/waldiez/draft-review/turns", turn);
    await host.send("extensions/waldiez/draft-review/turns", {
        ...turn,
        turn: 2,
        speaker: "critic",
        text: "APPROVED",
    });
    await host.send("extensions/waldiez/draft-review/turns", {
        run: "r1",
        event: "end",
        conversation: "review",
        depth: 0,
        reason: "approved",
        outcome: "success",
        result: "v1",
        context: {},
    });
    const turns = screen.getByRole("region", { name: "Turns" });
    expect(within(turns).getByText("running")).toBeDefined(); // until the run says it is done
    await host.send("extensions/waldiez/draft-review/turns", {
        run: "r1",
        event: "done",
        outcome: "success",
        conversation: "review",
        reason: "approved",
        output: { text: "v1" },
    });
    expect(within(turns).getByText("2 turns")).toBeDefined();
    expect(within(turns).getByText("done: approved")).toBeDefined();
});

test("what is not an event, or not a flow agent's, is left alone", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    render(<PanelApp host={host} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await host.send("extensions/waldiez/draft-review/turns", { hello: "there" });
    await host.send("agents/main/heartbeat", {});
    expect(screen.queryByRole("region", { name: "Turns" })).toBeNull();
    expect(host.listings()).toHaveLength(1);
});

test("an event from an agent started since the list was read reads the list again", async () => {
    const host = new FakeHost(
        listing(["draft-review", REVIEW]),
        listing(["draft-review", REVIEW], ["desk", SUPPORT]),
    );
    render(<PanelApp host={host} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await host.send("extensions/waldiez/desk/turns", {
        run: "r",
        event: "turn",
        conversation: "desk",
        depth: 0,
        turn: 1,
        speaker: "triage",
        text: "billing",
        cost_usd: 0,
    });
    expect(await screen.findByRole("button", { name: "desk" })).toBeDefined();
    expect(host.listings()).toHaveLength(2);
    await userEvent.setup().click(screen.getByRole("button", { name: "desk" }));
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("1 turn")).toBeDefined();
});

test("an agent that publishes without running reads the list once a gap, not once an event", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    const { unmount } = render(<PanelApp host={host} />);
    await screen.findByRole("heading", { name: "Draft review" });
    const turn = {
        event: "turn",
        conversation: "x",
        depth: 0,
        turn: 1,
        speaker: "x",
        text: "x",
        cost_usd: 0,
    };
    // However long the events take to send, they come within one gap.
    vi.useFakeTimers({ toFake: ["Date", "setTimeout", "clearTimeout"] });
    try {
        for (let i = 0; i < 50; i += 1) {
            await host.send("extensions/waldiez/ghost/turns", { ...turn, run: `r${String(i)}` });
        }
        await act(async () => {
            await Promise.resolve();
        });
        expect(host.listings()).toHaveLength(2); // the first, and one for the ghost
        expect(screen.queryByRole("button", { name: "ghost" })).toBeNull();
        unmount(); // the reading waiting out the gap is cancelled
        vi.advanceTimersByTime(2 * RELIST_GAP_MS);
        expect(host.listings()).toHaveLength(2);
    } finally {
        vi.useRealTimers();
    }
});

test("the list is read again now and then, and when the tab is come back to, while it is looked at", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const host = new FakeHost(
        listing(["draft-review", REVIEW]),
        listing(["draft-review", REVIEW], ["support", SUPPORT]),
    );
    const { unmount } = render(<PanelApp host={host} />);
    await screen.findByRole("button", { name: "draft-review" });
    const looked = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    await act(async () => vi.advanceTimersByTimeAsync(RELIST_EVERY_MS));
    expect(host.listings()).toHaveLength(1);
    looked.mockReturnValue("visible");
    await act(async () => vi.advanceTimersByTimeAsync(RELIST_EVERY_MS));
    expect(screen.getByRole("button", { name: "support" })).toBeDefined();
    fireEvent.focus(window);
    await act(async () => vi.advanceTimersByTimeAsync(0));
    expect(host.listings()).toHaveLength(3);
    unmount();
    fireEvent.focus(window);
    expect(host.listings()).toHaveLength(3);
    looked.mockRestore();
    vi.useRealTimers();
});

test("a flow the server lists that is not a flow says what is wrong", async () => {
    const broken = example("review.waldiez");
    put(broken, "conversations.review.max_turns", 0);
    const host = new FakeHost(listing(["odd", broken]));
    render(<PanelApp host={host} />);
    expect(await screen.findByRole("button", { name: "odd (not a flow)" })).toBeDefined();
    const why = screen.getByRole("region", { name: "odd: not a flow" });
    expect(within(why).getByText("/conversations/review/max_turns")).toBeDefined();
});

test("a whole flow that is not one is said at its root", async () => {
    const host = new FakeHost(listing(["odd", []]));
    render(<PanelApp host={host} />);
    const why = await screen.findByRole("region", { name: "odd: not a flow" });
    expect(within(why).getByText("/")).toBeDefined();
});

test("no flow running here says how one comes to run", async () => {
    render(<PanelApp host={new FakeHost(listing())} />);
    expect(await screen.findByText(/No flow runs on this wactorz yet/)).toBeDefined();
});

test("a list that cannot be read says why, and can be read again", async () => {
    const user = userEvent.setup();
    const host = new FakeHost(
        { ok: false, error: "the server is restarting" },
        listing(["draft-review", REVIEW]),
    );
    render(<PanelApp host={host} />);
    expect((await screen.findByRole("alert")).textContent).toContain("the server is restarting");
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
});

test("a list read again that cannot be read keeps the one shown, said to be as last read", async () => {
    const user = userEvent.setup();
    const host = new FakeHost(
        listing(["draft-review", REVIEW]),
        { ok: false, error: "the server is restarting" },
        listing(["draft-review", REVIEW], ["desk", SUPPORT]),
    );
    render(<PanelApp host={host} />);
    expect(await screen.findByRole("heading", { name: "Draft review" })).toBeDefined();
    await host.send("extensions/waldiez/desk/turns", {}); // an agent not listed: read again, and refused
    expect((await screen.findByRole("alert")).textContent).toBe(
        "The flows could not be read again (the server is restarting): these are as last read. Try again",
    );
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("button", { name: "desk" })).toBeDefined();
    expect(screen.queryByRole("alert")).toBeNull();
});

test("leaving the tab stops listening", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    const { unmount } = render(<PanelApp host={host} />);
    await screen.findByRole("heading", { name: "Draft review" });
    unmount();
    expect(host.subscribed).toEqual([]);
    host.navigate(["x"]);
});

test("nothing an accessibility check finds", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW], ["desk", SUPPORT]));
    const { container } = render(<PanelApp host={host} />);
    await screen.findByRole("heading", { name: "Draft review" });
    const results = await axeRun(container);
    expect(results.violations.map(v => v.id)).toEqual([]);
});

test("a run held while the reader is in the editor is still theirs to let go on", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]), { ok: true, value: { run: "r1" } });
    const user = userEvent.setup();
    render(<PanelApp host={host} />);
    await user.click(await screen.findByRole("button", { name: "Step through" }));
    const place = { conversation: "review", depth: 0, turn: 0, speaker: "writer" };
    await host.send("extensions/waldiez/draft-review/turns", {
        event: "paused",
        run: "r1",
        seq: 1,
        stop: { kind: "start", ...place, why: "start", transition: null },
        open: [],
        spent_usd: 0,
    });
    expect(await screen.findByRole("button", { name: "Step" })).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Editor" }));
    expect(screen.queryByRole("button", { name: "Step" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "draft-review" }));
    expect(screen.getByRole("button", { name: "Step" }).getAttribute("aria-disabled")).toBe("false");
    expect(screen.getByRole("button", { name: "Stop run" })).toBeDefined();
});

const TURNS = "extensions/waldiez/draft-review/turns";
const DEBUG = "/api/waldiez/flows/draft-review/debug";
const RECORDED = "/api/waldiez/flows/draft-review/recorded";
const HELD = {
    stop: {
        kind: "start",
        conversation: "review",
        depth: 0,
        turn: 0,
        speaker: "writer",
        why: "start",
        transition: null,
    },
    open: [],
    spent_usd: 0,
};
const said = (run: string, seq: number, text: string): Record<string, unknown> => ({
    event: "turn",
    run,
    seq,
    conversation: "review",
    depth: 0,
    turn: seq,
    speaker: "writer",
    text,
    cost_usd: 0,
});

test("the tab left and come back to has its runs, what was typed, and what ended meanwhile", async () => {
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    host.known.set("/api/waldiez/flows/draft-review/runs", { ok: true, value: { run: "r1" } });
    const user = userEvent.setup();
    const { unmount } = render(<PanelApp host={host} />);
    await user.type(await screen.findByRole("textbox", { name: "Input" }), "bees");
    await user.click(screen.getByRole("button", { name: "Run" }));
    await host.send(TURNS, said("r1", 1, "A draft."));
    expect(await screen.findByRole("button", { name: "Stop run" })).toBeDefined();
    unmount();
    host.known.set(RECORDED, {
        ok: true,
        value: { runs: [{ run: "r1", outcome: "success" }, { run: "r0", outcome: "odd" }, null] },
    });
    render(<PanelApp host={host} />);
    expect(await screen.findByRole("textbox", { name: "Input" })).toHaveProperty("value", "bees");
    expect((await screen.findAllByText("A draft.")).length).toBeGreaterThan(0);
    expect(await screen.findByText(/it ended while this tab was not shown/)).toBeDefined();
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull();
});

test("a page loaded again shows a run it left held, to let go on, and no run it knows nothing of", async () => {
    sessionStorage.setItem(
        STARTED_KEY,
        JSON.stringify([
            ["r1", "draft-review", true],
            ["r2", "draft-review", false],
            ["r3"],
            "odd",
            ["r4", "draft-review", true],
        ]),
    );
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    host.known.set(`${DEBUG}/r1`, { ok: true, value: { run: "r1", paused: HELD } });
    host.known.set(`${DEBUG}/r4`, { ok: false, error: "no debug run 'r4' is going" });
    render(<PanelApp host={host} memory={newMemory()} />);
    expect((await screen.findByRole("button", { name: "Step" })).getAttribute("aria-disabled")).toBe("false");
    expect(host.requests).not.toContain(RECORDED);
    expect(screen.queryByText("run #2")).toBeNull();
});

test("a run heard to end while it is looked up ends as it said, and one not known to have ended goes on", async () => {
    const memory = newMemory();
    const host = new FakeHost(listing(["draft-review", REVIEW]));
    host.known.set("/api/waldiez/flows/draft-review/runs", { ok: true, value: { run: "r1" } });
    const user = userEvent.setup();
    const first = render(<PanelApp host={host} memory={memory} />);
    await user.click(await screen.findByRole("button", { name: "Run" }));
    await host.send(TURNS, said("r1", 1, "A draft."));
    first.unmount();
    host.known.set(RECORDED, { ok: false, error: "busy" });
    const second = render(<PanelApp host={host} memory={memory} />);
    expect(await screen.findByRole("button", { name: "Stop run" })).toBeDefined();
    second.unmount();
    let answer: (given: Answer<unknown>) => void = () => undefined;
    const request = host.request.bind(host);
    vi.spyOn(host, "request").mockImplementation(async path =>
        path === RECORDED
            ? new Promise(resolve => {
                  answer = resolve;
              })
            : request(path),
    );
    render(<PanelApp host={host} memory={memory} />);
    await screen.findByRole("button", { name: "Stop run" });
    await host.send(TURNS, {
        event: "done",
        run: "r1",
        seq: 2,
        outcome: "success",
        conversation: "review",
        reason: "approved",
        output: null,
        total_cost_usd: 0,
    });
    await act(async () => {
        answer({ ok: true, value: { runs: [{ run: "r1", outcome: "success" }] } });
        await Promise.resolve();
    });
    expect(screen.queryByText(/not shown/)).toBeNull();
    expect(screen.getAllByText(/approved/).length).toBeGreaterThan(0);
});
