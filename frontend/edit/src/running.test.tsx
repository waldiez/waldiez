/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { act, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { axeRun } from "../../testing/axe";
import { example, exampleText, put } from "../../testing/flows";
import type { RunLink, RunListener } from "@waldiez/react";

import type { Api, FileRead, FolderState } from "./api";
import { EditApp } from "./EditApp";

/** One flow file, and a run socket a test speaks for. */
class Server implements Api {
    readonly sent: Readonly<Record<string, unknown>>[] = [];
    listener: RunListener | undefined;
    sockets = 0;
    closed = 0;

    constructor(private readonly text: string) {}

    readonly state = async (): Promise<FolderState> =>
        Promise.resolve({
            folder: "flows",
            files: ["f.waldiez"],
            opened: null,
            policy: null,
            policy_problems: [],
        });

    readonly tools = async (): Promise<unknown> => Promise.reject(new Error("no catalog here"));
    readonly read = async (): Promise<FileRead> => Promise.resolve({ text: this.text, version: "v1" });
    readonly write = async (): Promise<string> => Promise.resolve("v2");
    readonly exported = async (): Promise<unknown> => Promise.reject(new Error("no export here"));

    readonly runs = (listener: RunListener): RunLink => {
        this.listener = listener;
        this.sockets += 1;
        return {
            send: message => {
                this.sent.push(message);
            },
            close: () => {
                this.closed += 1;
            },
        };
    };

    say(message: unknown): void {
        act(() => {
            this.listener?.heard(message);
        });
    }

    lose(): void {
        act(() => {
            this.listener?.lost();
        });
    }
}

const review = exampleText("review.waldiez");
const event = (fields: Record<string, unknown>, seq: number): Record<string, unknown> => ({
    type: "event",
    event: { run: "r1", seq, conversation: "review", depth: 0, ...fields },
});
const runView = (): HTMLElement => screen.getByRole("region", { name: "Running Draft review" });

async function opened(server: Server): Promise<ReturnType<typeof userEvent.setup>> {
    const user = userEvent.setup();
    render(<EditApp api={server} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await user.click(screen.getByRole("button", { name: "Run" }));
    return user;
}

test("the input starts as the example the flow gives", async () => {
    const doc = JSON.parse(review) as { agent: { input_schema: Record<string, unknown> } };
    doc.agent.input_schema["examples"] = [{ text: "A post about bees." }];
    const server = new Server(JSON.stringify(doc));
    const user = await opened(server);
    expect(screen.getByRole("textbox", { name: "Input" })).toHaveProperty("value", "A post about bees.");
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(server.sent[0]).toMatchObject({ input: "A post about bees." });
});

test("Run shows the run in the editor's place; Start sends the document and its input", async () => {
    const server = new Server(review);
    const user = await opened(server);
    expect(runView()).toBeDefined();
    expect(screen.getByRole("textbox", { name: "Input" }).getAttribute("placeholder")).toBe("takes text");
    await user.type(screen.getByRole("textbox", { name: "Input" }), "hi");
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(server.sent).toEqual([
        { type: "run", doc: JSON.parse(review) as unknown, input: "hi", where: "here", step: false },
    ]);
    expect(screen.getByText("Running · read-only")).toBeDefined();
    expect(screen.getByRole("button", { name: "Back to editing" })).toHaveProperty("disabled", true);
    server.say(event({ event: "speaking", turn: 1, speaker: "writer" }, 1));
    server.say(event({ event: "turn", turn: 1, speaker: "writer", text: "A draft.", cost_usd: 0 }, 2));
    expect(within(runView()).getAllByText("A draft.").length).toBeGreaterThan(0);
    // Where it is at: the turn of its conversation's most, its cost, and the page's own clock.
    expect(screen.getByLabelText("Run #1").textContent).toMatch(/^Turn1 \/ \d+Cost\$0\.00Elapsed0:0\d$/);
    const results = await axeRun(runView());
    expect(results.violations.map(v => v.id)).toEqual([]);
    server.say({
        type: "event",
        event: {
            event: "done",
            run: "r1",
            seq: 3,
            outcome: "success",
            conversation: "review",
            reason: "approved",
            output: null,
        },
    });
    expect(screen.getByRole("button", { name: "Run again" })).toBeDefined();
    expect(screen.getByRole("textbox", { name: "Input" })).toHaveProperty("value", "hi");
    await user.click(screen.getByRole("button", { name: "Back to editing" }));
    expect(screen.queryByRole("region", { name: "Running Draft review" })).toBeNull();
    expect(screen.getByRole("complementary", { name: "Inspector" })).toBeDefined();
});

test("a person answers by picking, or in words; Stop asks the run to stop", async () => {
    const server = new Server(review);
    const user = await opened(server);
    await user.click(screen.getByRole("button", { name: "Start" }));
    server.say({
        type: "question",
        id: "q1",
        text: "Your turn as editor.",
        options: ["APPROVED", "revise"],
        context: "A draft.",
    });
    const picking = screen.getByRole("form", { name: "Your turn as editor." });
    expect(within(picking).getByText("A draft.")).toBeDefined();
    await user.click(within(picking).getByRole("button", { name: "revise" }));
    server.say({ type: "asked", id: "q1" });
    server.say({ type: "question", id: "q2", text: "Say something.", options: [], context: "" });
    const words = screen.getByRole("form", { name: "Say something." });
    await user.type(within(words).getByLabelText("Your answer"), "looks fine");
    await user.click(within(words).getByRole("button", { name: "Answer" }));
    await user.click(screen.getByRole("button", { name: "Stop run" }));
    expect(server.sent.slice(1)).toEqual([
        { type: "answer", id: "q1", answer: "revise" },
        { type: "answer", id: "q2", answer: "looks fine" },
        { type: "stop" },
    ]);
});

test("a run refused says why; a socket lost says so, and the next run opens another", async () => {
    const server = new Server(review);
    const user = await opened(server);
    await user.click(screen.getByRole("button", { name: "Start" }));
    server.say({
        type: "refused",
        message: "this flow's models cannot be made here",
        problems: ["/models/x: no key"],
    });
    expect(screen.getByRole("alert").textContent).toBe(
        "Not run: this flow's models cannot be made here/models/x: no key",
    );
    await user.click(screen.getByRole("button", { name: "Start" }));
    server.say({ type: "refused", message: "the input does not fit the flow", problems: [] });
    expect(within(screen.getByRole("alert")).queryByRole("listitem")).toBeNull(); // no problems listed
    expect(screen.queryByText("Details")).toBeNull();
    // wactorz's log, when it did not start: folded under the first line.
    await user.click(screen.getByRole("button", { name: "Start" }));
    server.say({
        type: "refused",
        message: "cannot run on wactorz: exited (1)\nline one\nline two",
        problems: [],
    });
    expect(screen.getByRole("alert").querySelector("p")?.textContent).toBe(
        "Not run: cannot run on wactorz: exited (1)",
    );
    expect(screen.getByText("Details").closest("details")?.querySelector("pre")?.textContent).toBe(
        "line one\nline two",
    );
    server.lose();
    expect(
        screen.getByText(/^The connection to waldiez edit was lost\. .*Download keeps your changes\.$/u),
    ).toBeDefined();
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(server.sockets).toBe(2);
});

test("a flow that takes no input says what it takes; leaving the page closes the socket", async () => {
    const doc = example("review.waldiez");
    put(doc, "agent.input_schema", { type: "object" });
    const server = new Server(JSON.stringify(doc));
    const user = userEvent.setup();
    const { unmount } = render(<EditApp api={server} />);
    await screen.findByRole("heading", { name: "Draft review" });
    await user.click(screen.getByRole("button", { name: "Run" }));
    expect(screen.getByRole("textbox", { name: "Input" }).getAttribute("placeholder")).toBe(
        "text, a JSON object, or nothing",
    );
    await user.click(screen.getByRole("button", { name: "Start" }));
    unmount();
    expect(server.closed).toBe(1);
});

test("a flow that asks actors runs on wactorz, said starting until it tells something", async () => {
    const server = new Server(exampleText("support.waldiez"));
    const user = userEvent.setup();
    render(<EditApp api={server} />);
    await screen.findByRole("heading", { name: "Support desk" });
    await user.click(screen.getByRole("button", { name: "Run" }));
    const where = screen.getByRole("combobox", { name: "Run" });
    expect(where).toHaveProperty("value", "wactorz");
    expect(within(where).getByRole("option", { name: "here" })).toHaveProperty("disabled", true);
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(server.sent[0]).toMatchObject({ type: "run", input: "", where: "wactorz" });
    expect(screen.getByText("Starting wactorz…")).toBeDefined();
    server.say({
        type: "event",
        event: {
            event: "speaking",
            run: "w1",
            seq: 1,
            conversation: "triage",
            depth: 0,
            turn: 1,
            speaker: "triage",
        },
    });
    expect(screen.getByText("Running · read-only")).toBeDefined();
});

test("a flow that asks no actors can be run on wactorz all the same", async () => {
    const server = new Server(review);
    const user = await opened(server);
    await user.selectOptions(screen.getByRole("combobox", { name: "Run" }), "wactorz");
    await user.click(screen.getByRole("button", { name: "Start" }));
    expect(server.sent[0]).toMatchObject({ where: "wactorz" });
    server.say({ type: "refused", message: "no broker", problems: [] });
    expect(screen.getByRole("combobox", { name: "Run" })).toHaveProperty("value", "wactorz");
});

test("Step through starts a run held at its stops, stepped from the panel over its turns", async () => {
    const server = new Server(review);
    const user = await opened(server);
    await user.type(screen.getByRole("textbox", { name: "Input" }), "hi");
    await user.click(screen.getByRole("button", { name: "Step through" }));
    expect(server.sent[0]).toMatchObject({ type: "run", input: "hi", where: "here", step: true });
    const paused = (kind: string, seq: number): void => {
        const at = { conversation: "review", depth: 0, turn: 0, speaker: "writer" };
        const stop = { kind, ...at, why: "start", transition: null };
        server.say({
            type: "event",
            event: { event: "paused", run: "r1", seq, stop, open: [], spent_usd: 0 },
        });
    };
    const off = (name: string): string | null =>
        screen.getByRole("button", { name }).getAttribute("aria-disabled");
    paused("start", 1);
    const press = async (name: string): Promise<void> => user.click(screen.getByRole("button", { name }));
    await press("Step");
    expect(off("Step")).toBe("true");
    // The run was not told: it says so, and can be told again.
    await act(async () => {
        server.say({ type: "error", message: "the run was not told: busy" });
        await Promise.resolve(); // what Step was told is taken in
    });
    expect(screen.getByText("the run was not told: busy")).toBeDefined();
    expect(off("Step")).toBe("false");
    await press("Step");
    paused("turn", 2);
    expect(screen.queryByText("the run was not told: busy")).toBeNull();
    expect(screen.getByRole("region", { name: "Stepping" }).textContent).toContain("writer takes turn 1");
    await press("Go on");
    server.say(event({ event: "speaking", turn: 1, speaker: "writer" }, 3));
    await press("Pause");
    expect(server.sent.slice(1)).toEqual([
        { type: "step" },
        { type: "step" },
        { type: "go" },
        { type: "pause" },
    ]);
    await act(async () => {
        server.lose();
        await Promise.resolve();
    });
    expect(screen.queryByRole("region", { name: "Stepping" })).toBeNull();
});

/** Whether closing the page now would ask first. */
function asksOnClosing(): boolean {
    const closing = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(closing);
    return closing.defaultPrevented;
}

test("closing the page or opening another flow asks first while a run goes; the next flow has none of its runs", async () => {
    const server = new Server(review);
    const user = await opened(server);
    expect(asksOnClosing()).toBe(false);
    await user.click(screen.getByRole("button", { name: "Start" }));
    server.say(event({ event: "turn", turn: 1, speaker: "writer", text: "A draft.", cost_usd: 0 }, 1));
    expect(asksOnClosing()).toBe(true);
    const another = async (): Promise<void> => {
        await user.type(screen.getByRole("textbox", { name: "New flow's name" }), "Other");
        await user.click(screen.getByRole("button", { name: "New" }));
    };
    await another();
    expect(screen.getByRole("alert").textContent).toContain(
        "Its run is still going, and stops if you leave.",
    );
    await user.click(screen.getByRole("button", { name: "Stay" }));
    expect(server.closed).toBe(0);
    await another();
    await user.click(screen.getByRole("button", { name: "Stop the run" }));
    expect(server.closed).toBe(1);
    server.say(event({ event: "turn", turn: 2, speaker: "writer", text: "Late.", cost_usd: 0 }, 2));
    server.lose(); // the closed link's last words change nothing
    expect(screen.queryByText("Late.")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(asksOnClosing()).toBe(false);
});
