/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { axeRun } from "../../../testing/axe";
import { defined, example, put, type Json } from "../../../testing/flows";
import { parseFlow, type Flow, type JsonValue } from "../flow";
import { follow, NO_RUNS, type RunEvent, type RunOutcome, type Runs, type TurnEvent } from "../run";
import { FlowView } from "./FlowView";
import { LEGEND } from "./Legend";
import { ending, MAX_INDENT } from "./RunTimeline";

function flowOf(name: string, ...edits: [string, Json][]): Flow {
    const data = example(name);
    for (const [path, value] of edits) {
        put(data, path, value);
    }
    const parsed = parseFlow(data);
    if (!parsed.ok) {
        throw new Error(JSON.stringify(parsed.problems));
    }
    return parsed.flow;
}

const REVIEW = flowOf("review.waldiez", ["conversations.review.name", "Review"]);

function turn(run: string, n: number, speaker: string, text: string, cost = 0): RunEvent {
    return { event: "turn", run, conversation: "review", depth: 0, turn: n, speaker, text, cost_usd: cost };
}

function doneEvent(run: string, outcome: RunOutcome, reason: string): RunEvent {
    const conversation = outcome === "error" ? null : "review";
    return { event: "done", run, outcome, conversation, reason, output: null, total_cost_usd: null };
}

function runsOf(events: readonly RunEvent[]): Runs {
    return events.reduce(follow, NO_RUNS);
}

function node(name: string | RegExp): HTMLElement {
    return screen.getByRole("group", { name });
}

test("a flow is drawn with its name, its frame and its participants", () => {
    render(<FlowView flow={REVIEW} />);
    expect(screen.getByRole("heading", { name: "Draft review" })).toBeDefined();
    expect(screen.getByText(/A writer improves a draft/)).toBeDefined();
    expect(
        within(screen.getByRole("list", { name: "About this flow" }))
            .getAllByRole("listitem")
            .map(chip => chip.textContent),
    ).toEqual(["schema 1", "engine · wactorz", "agent · draft-review", "concurrency ×2"]);
    expect(node("Conversation Review")).toBeDefined();
    expect(within(node("Conversation Review")).getByText("max 6 turns")).toBeDefined();
    expect(within(node("writer, llm")).getByText("writer")).toBeDefined();
    expect(node("Start")).toBeDefined();
    expect(node("End")).toBeDefined();
    expect(screen.queryByRole("region", { name: "Turns" })).toBeNull();
    expect(screen.queryByLabelText("Run")).toBeNull();
});

test("the agent's binding is drawn: what starts a run, and where it publishes, with their fields", () => {
    const { unmount } = render(<FlowView flow={REVIEW} />);
    const trigger = node("Runs on drafts/new");
    expect(within(trigger).getByText("subscribes")).toBeDefined();
    expect(within(trigger).getByText("drafts/new")).toBeDefined();
    const published = node("Publishes to drafts/reviewed");
    expect(within(published).getByText("publishes")).toBeDefined();
    expect(within(published).getByText("{id, text}")).toBeDefined();
    unmount();
    // A schedule and no topic; no input schema, so no fields.
    render(
        <FlowView
            flow={{
                ...REVIEW,
                agent: { name: "desk", entry: "review", schedule: { type: "daily", at: "09:00" } },
            }}
        />,
    );
    const scheduled = node("Runs on daily at 09:00");
    expect(within(scheduled).getByText("scheduled")).toBeDefined();
    expect(scheduled.textContent).toBe("scheduleddaily at 09:00");
});

test("a key says what each kind of edge means", () => {
    render(<FlowView flow={REVIEW} />);
    const key = screen.getByText("Edges").closest("details");
    expect(
        within(defined(key))
            .getAllByRole("listitem")
            .map(item => item.textContent),
    ).toEqual(LEGEND.map(([, words]) => words));
});

test("the view styles itself, once", () => {
    render(
        <>
            <FlowView flow={REVIEW} />
            <FlowView flow={REVIEW} />
        </>,
    );
    expect(document.head.querySelectorAll('style[data-href="waldiez-react"]')).toHaveLength(1);
});

test("a run shows who speaks, what was said, and how far it got", () => {
    const runs = runsOf([turn("r1", 1, "writer", "v1", 0.25), turn("r1", 2, "critic", "too long", 0.005)]);
    render(<FlowView flow={REVIEW} runs={runs} />);
    const critic = node("critic, llm, speaking");
    expect(within(critic).getByText("too long")).toBeDefined();
    expect(node("writer, llm")).toBeDefined();
    expect(within(node(/^Conversation Review/)).getByText("turn 2 of 6")).toBeDefined();
    const turns = screen.getByRole("region", { name: "Turns" });
    expect(within(turns).getByText("2 turns")).toBeDefined();
    expect(within(turns).getByText("$0.26")).toBeDefined();
    expect(within(turns).getByText("$0.0050")).toBeDefined();
    expect(within(turns).getByText("running")).toBeDefined();
    expect(
        within(turns)
            .getAllByRole("listitem")
            .map(li => within(li).getByText(/v1|too long/).textContent),
    ).toEqual(["v1", "too long"]);
    expect(screen.getByText("critic spoke, turn 2")).toBeDefined();
});

test("a run that ended says how, and a failed one marks everyone", () => {
    const done = runsOf([
        turn("r1", 1, "writer", "v1"),
        {
            event: "end",
            run: "r1",
            conversation: "review",
            depth: 0,
            reason: "approved",
            outcome: "success",
            result: "v1",
            context: {},
            cost_usd: 0,
        },
        doneEvent("r1", "success", "approved"),
    ]);
    const { unmount } = render(<FlowView flow={REVIEW} runs={done} />);
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("done: approved")).toBeDefined();
    expect(within(node(/^Conversation Review/)).getByText("done: approved")).toBeDefined();
    expect(node("writer, llm")).toBeDefined(); // over: nobody waits
    unmount();
    const failed = runsOf([
        turn("r1", 1, "writer", "v1"),
        {
            event: "end",
            run: "r1",
            conversation: "review",
            depth: 0,
            reason: "no route",
            outcome: "failure",
            result: null,
            context: {},
            cost_usd: 0,
        },
        doneEvent("r1", "failure", "no route"),
    ]);
    render(<FlowView flow={REVIEW} runs={failed} />);
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("failed: no route")).toBeDefined();
    expect(within(node(/^Conversation Review/)).getByText("failed: no route")).toBeDefined();
    expect(node("critic, llm, failed")).toBeDefined();
});

test("a stopped run marks nobody failed: nobody failed", () => {
    render(
        <FlowView
            flow={REVIEW}
            runs={runsOf([turn("r1", 1, "writer", "v1"), doneEvent("r1", "stopped", "stopped")])}
        />,
    );
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("stopped")).toBeDefined();
    expect(node("writer, llm")).toBeDefined();
    expect(node("critic, llm")).toBeDefined();
});

test("Stop run is offered for the run followed while it goes, when its host can stop it", async () => {
    const user = userEvent.setup();
    const stopped: string[] = [];
    const stop = {
        can: (run: string) => run !== "theirs",
        onStop: (run: string) => {
            stopped.push(run);
        },
    };
    const going = runsOf([turn("r1", 1, "writer", "v1")]);
    const { rerender } = render(<FlowView flow={REVIEW} runs={going} stop={stop} />);
    await user.click(screen.getByRole("button", { name: "Stop run" }));
    expect(stopped).toEqual(["r1"]);
    rerender(<FlowView flow={REVIEW} runs={going} />);
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull(); // a host that cannot stop
    rerender(<FlowView flow={REVIEW} runs={runsOf([turn("theirs", 1, "writer", "v1")])} stop={stop} />);
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull(); // not one it can stop
    rerender(
        <FlowView
            flow={REVIEW}
            runs={runsOf([turn("r1", 1, "writer", "v1"), doneEvent("r1", "success", "approved")])}
            stop={stop}
        />,
    );
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull(); // ended
    rerender(<FlowView flow={REVIEW} stop={stop} />);
    expect(screen.queryByRole("button", { name: "Stop run" })).toBeNull(); // no run
});

test("with several runs, the newest is followed until another is picked", async () => {
    const user = userEvent.setup();
    const runs = runsOf([
        turn("first-run", 1, "writer", "old draft"),
        turn("second-run", 1, "writer", "new draft"),
    ]);
    const { rerender } = render(<FlowView flow={REVIEW} runs={runs} />);
    const picker = screen.getByLabelText<HTMLSelectElement>("Run");
    expect([...picker.options].map(o => o.textContent)).toEqual([
        "the newest",
        "#2 (second), running",
        "#1 (first-), running",
    ]);
    expect(screen.getByText("new draft", { selector: ".wz-turn-text" })).toBeDefined();
    await user.selectOptions(picker, "first-run");
    expect(screen.getByText("old draft", { selector: ".wz-turn-text" })).toBeDefined();
    await user.selectOptions(picker, "");
    expect(screen.getByText("new draft", { selector: ".wz-turn-text" })).toBeDefined();
    await user.selectOptions(picker, "first-run");
    // A picked run that is no longer kept: the view goes back to the newest.
    const later = runsOf([
        turn("second-run", 1, "writer", "new draft"),
        turn("third-run", 1, "writer", "newer"),
    ]);
    rerender(<FlowView flow={REVIEW} runs={later} />);
    expect(screen.getByText("newer", { selector: ".wz-turn-text" })).toBeDefined();
});

test("the picker says how each run ended", () => {
    const runs = runsOf([
        turn("a", 1, "writer", "x"),
        {
            event: "end",
            run: "a",
            conversation: "review",
            depth: 0,
            reason: "r",
            outcome: "failure",
            result: null,
            context: {},
            cost_usd: 0,
        },
        doneEvent("a", "failure", "r"),
        turn("b", 1, "writer", "y"),
        {
            event: "end",
            run: "b",
            conversation: "review",
            depth: 0,
            reason: "r",
            outcome: "success",
            result: null,
            context: {},
            cost_usd: 0,
        },
        doneEvent("b", "success", "r"),
        turn("c", 1, "writer", "z"),
        doneEvent("c", "error", "RuntimeError: provider down"),
    ]);
    render(<FlowView flow={REVIEW} runs={runs} />);
    const options = [...screen.getByLabelText<HTMLSelectElement>("Run").options].map(o => o.textContent);
    expect(options).toEqual(["the newest", "#3 (c), broke", "#2 (b), done", "#1 (a), failed"]);
    expect(screen.getByText("broke: RuntimeError: provider down")).toBeDefined();
    expect(node("writer, llm, failed")).toBeDefined();
});

test("whoever is making a turn is thinking, and the rest of the conversation idle", () => {
    const speaking: RunEvent = {
        event: "speaking",
        run: "r1",
        conversation: "review",
        depth: 0,
        turn: 2,
        speaker: "critic",
        cost_usd: 0,
    };
    const { unmount } = render(
        <FlowView flow={REVIEW} runs={runsOf([turn("r1", 1, "writer", "v1"), speaking])} />,
    );
    expect(node("critic, llm, thinking")).toBeDefined();
    expect(node("writer, llm")).toBeDefined(); // idle says nothing more
    unmount();
    render(<FlowView flow={REVIEW} runs={runsOf([{ ...speaking, turn: 1, speaker: "writer" }])} />);
    expect(node("writer, llm, thinking")).toBeDefined();
    expect(within(node(/^Conversation Review/)).getByText("turn 1 of 6")).toBeDefined();
});

test("a person whose turn it is has been asked, not left thinking", () => {
    const flow = flowOf("review.waldiez", ["participants.critic", { kind: "human", name: "critic" }]);
    const asked: RunEvent = {
        event: "speaking",
        run: "r1",
        conversation: "review",
        depth: 0,
        turn: 2,
        speaker: "critic",
        cost_usd: 0,
    };
    render(<FlowView flow={flow} runs={runsOf([turn("r1", 1, "writer", "v1"), asked])} />);
    expect(node("critic, human, asked")).toBeDefined();
});

test("a colour scheme can be forced", () => {
    render(<FlowView flow={REVIEW} colorMode="dark" />);
    expect(document.querySelector(".waldiez")?.getAttribute("data-color-mode")).toBe("dark");
    expect(document.querySelector(".react-flow")?.classList.contains("dark")).toBe(true);
});

test("every kind of node draws", () => {
    const support = flowOf("support.waldiez");
    render(<FlowView flow={support} />);
    const billing = node("billing, llm");
    expect(within(billing).getByText("can finish")).toBeDefined();
    expect(within(node("triage, llm")).getByText("fast")).toBeDefined();
    expect(within(node("supervisor, human")).getByText("human")).toBeDefined();
    expect(within(node("service status, agent")).getByText("agent")).toBeDefined();
    expect(within(node("Choose the next speaker, by model fast")).getByText("by model fast")).toBeDefined();
    expect(within(node("Conversation Status check")).queryByText(/^\d$/)).toBeNull();
    // Only Desk has a router (its default chooses); neither conversation has an end stop.
    expect(screen.getAllByRole("group", { name: "Router" })).toHaveLength(1);
    expect(screen.queryByRole("group", { name: "End" })).toBeNull();
});

test("a run in a sub-conversation is indented, and an unknown speaker still drawn", () => {
    const support = flowOf("support.waldiez");
    const runs = runsOf([
        {
            event: "turn",
            run: "r",
            conversation: "desk",
            depth: 0,
            turn: 1,
            speaker: "tech",
            text: "outage?",
            cost_usd: 0,
        },
        {
            event: "turn",
            run: "r",
            conversation: "status-check",
            depth: 1,
            turn: 1,
            speaker: "ghost",
            text: "boo",
            cost_usd: 0,
        },
        {
            event: "turn",
            run: "r",
            conversation: "nowhere",
            depth: 1,
            turn: 1,
            speaker: "checker",
            text: "hm",
            cost_usd: 0,
        },
    ]);
    render(<FlowView flow={support} runs={runs} />);
    const [first, ghost, lost] = within(screen.getByRole("region", { name: "Turns" })).getAllByRole(
        "listitem",
    );
    expect([first, ghost, lost].map(li => li?.style.marginInlineStart)).toEqual(["0px", "16px", "16px"]);
    expect(within(defined(ghost)).getByText("ghost")).toBeDefined();
    expect(within(defined(lost)).getByText("nowhere · turn 1")).toBeDefined();
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("3 turns")).toBeDefined();
});

test("a flow without a description draws no line for one", () => {
    const { description: _description, ...flow } = REVIEW;
    render(<FlowView flow={flow} />);
    expect(document.querySelector(".wz-description")).toBeNull();
});

test("a run that has taken no turn has nobody speaking", () => {
    const runs = runsOf([
        {
            event: "end",
            run: "r",
            conversation: "review",
            depth: 0,
            reason: "stopped",
            outcome: "success",
            result: null,
            context: {},
            cost_usd: 0,
        },
    ]);
    render(<FlowView flow={REVIEW} runs={runs} />);
    expect(screen.getByText("0 turns")).toBeDefined();
    expect(screen.queryByText(/spoke, turn/)).toBeNull();
    expect(node("writer, llm")).toBeDefined(); // its conversation is over
});

test("a conversation the run has not reached shows no turns, and an avatar of a flow's own is drawn", () => {
    const support = flowOf("support.waldiez", [
        "ui.participants",
        { tech: { avatar: { prop: "gear", top: "hardhat" } } },
    ]);
    const runs = runsOf([
        {
            event: "turn",
            run: "r",
            conversation: "desk",
            depth: 0,
            turn: 1,
            speaker: "tech",
            text: "hm",
            cost_usd: 0,
        },
    ]);
    render(<FlowView flow={support} runs={runs} />);
    expect(within(node(/^Conversation Desk/)).getByText("turn 1 of 20")).toBeDefined();
    expect(within(node("Conversation Status check")).getByText("max 2 turns")).toBeDefined();
    const tech = node("tech, llm, speaking");
    const avatar = tech.querySelector<HTMLImageElement>("img.wz-avatar")?.src ?? "";
    expect(decodeURIComponent(avatar)).toContain("<svg");
    const timeline = screen.getByRole("region", { name: "Turns" });
    expect(timeline.querySelector<HTMLImageElement>("img.wz-turn-avatar")?.src).toBeTruthy();
});

test("one turn is said as one", () => {
    render(<FlowView flow={REVIEW} runs={runsOf([turn("r", 1, "writer", "v1")])} />);
    expect(screen.getByText("1 turn")).toBeDefined();
    expect(within(screen.getByRole("region", { name: "Turns" })).getByText("$0.00")).toBeDefined();
});

test("nothing an accessibility check finds", async () => {
    const runs = runsOf([turn("a", 1, "writer", "v1"), turn("b", 1, "writer", "v2")]);
    const { container } = render(<FlowView flow={REVIEW} runs={runs} />);
    // Contrast needs a layout, which the test page does not do; the colours are checked by eye and in the page.
    const results = await axeRun(container);
    expect(results.violations.map(v => `${v.id}: ${v.nodes.map(n => n.html).join(" | ")}`)).toEqual([]);
});

test("a deep sub-conversation's turn is indented no further than the cap", () => {
    const deep: TurnEvent = {
        event: "turn",
        run: "r1",
        conversation: "review",
        depth: MAX_INDENT + 4,
        turn: 1,
        speaker: "writer",
        text: "deep",
        cost_usd: 0,
    };
    render(<FlowView flow={REVIEW} runs={runsOf([deep])} />);
    const item = within(screen.getByRole("region", { name: "Turns" }))
        .getByText("deep")
        .closest("li");
    expect(item?.style.marginInlineStart).toBe(`${String(MAX_INDENT * 16)}px`);
});

test("what is wrong with a flow is listed under it", () => {
    const problems = [{ pointer: "/agent", message: "something", severity: "error" } as const];
    render(<FlowView flow={REVIEW} problems={problems} />);
    const list = screen.getByRole("region", { name: "Problems" });
    expect(within(list).getByText("something")).toBeDefined();
});

test("what a run waits on a person for is shown by it, and answered by pick or in words", async () => {
    const answers: [string, string][] = [];
    const questions = [
        { id: "q1", text: "Approve?", options: ["yes", "no"], context: "writer: A draft." },
        { id: "q2", text: "Say why.", options: [], context: "" },
    ];
    const user = userEvent.setup();
    render(
        <FlowView
            flow={REVIEW}
            questions={questions}
            onAnswer={(id, answer) => answers.push([id, answer])}
        />,
    );
    const picking = screen.getByRole("form", { name: "Approve?" });
    expect(within(picking).getByText("writer: A draft.")).toBeDefined();
    await user.click(within(picking).getByRole("button", { name: "no" }));
    const words = screen.getByRole("form", { name: "Say why." });
    await user.type(within(words).getByLabelText("Your answer"), "too long");
    await user.click(within(words).getByRole("button", { name: "Answer" }));
    expect(answers).toEqual([
        ["q1", "no"],
        ["q2", "too long"],
    ]);
    const results = await axeRun(picking.parentElement ?? picking);
    expect(results.violations.map(v => v.id)).toEqual([]);
});

test("questions with nothing to answer them, or none, show nothing", () => {
    const asked = [{ id: "q1", text: "Approve?", options: ["yes"], context: "" }];
    const { unmount } = render(<FlowView flow={REVIEW} questions={asked} />);
    expect(screen.queryByRole("form")).toBeNull();
    unmount();
    render(<FlowView flow={REVIEW} questions={[]} onAnswer={() => undefined} />);
    expect(screen.queryByRole("form")).toBeNull();
});

test("words are sent with Enter, never empty, a new line with Shift+Enter; the first asked has the focus", async () => {
    const answers: [string, string][] = [];
    const user = userEvent.setup();
    render(
        <FlowView
            flow={REVIEW}
            questions={[{ id: "q1", text: "Say why.", options: [], context: "" }]}
            onAnswer={(id, answer) => answers.push([id, answer])}
        />,
    );
    const box = screen.getByLabelText<HTMLTextAreaElement>("Your answer");
    expect(document.activeElement).toBe(box);
    await user.keyboard("  {Enter}");
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Answer" }).disabled).toBe(true);
    await user.type(box, "too{Shift>}{Enter}{/Shift}long");
    fireEvent.keyDown(box, { key: "Enter", isComposing: true }); // choosing a character, not sending
    expect(answers).toEqual([]);
    await user.keyboard("{Enter}");
    expect(answers).toEqual([["q1", "  too\nlong"]]);
});

test("the run shown has its questions by its turns; another run that asks is a click away", async () => {
    const user = userEvent.setup();
    const runs = runsOf([turn("first-run", 1, "writer", "old"), turn("second-run", 1, "writer", "new")]);
    const asked = (id: string, run: string, text: string) => ({
        id,
        run,
        text,
        options: ["yes"],
        context: "",
    });
    const questions = [
        asked("q1", "first-run", "Old?"),
        asked("q2", "second-run", "New?"),
        asked("q3", "gone-run", "Gone?"), // a run not kept: said to be another's
    ];
    render(<FlowView flow={REVIEW} runs={runs} questions={questions} onAnswer={() => undefined} />);
    const turns = (): HTMLElement => screen.getByRole("region", { name: "Turns" });
    expect(within(turns()).getByRole("form", { name: "New?" })).toBeDefined();
    expect(within(turns()).getByRole("form", { name: "Gone?" })).toBeDefined();
    expect(within(turns()).getByText("From a run begun before this page was opened:")).toBeDefined();
    expect(screen.queryByRole("form", { name: "Old?" })).toBeNull();
    await user.click(within(turns()).getByRole("button", { name: "run #1" }));
    expect(within(turns()).getByRole("form", { name: "Old?" })).toBeDefined();
    expect(within(turns()).getByRole("button", { name: "run #2" })).toBeDefined();
});

test.each([
    ["success", "no_route", "ended: nobody was chosen to speak next", "unchosen"],
    ["success", "max_turns", "ended: it reached its most turns", "unchosen"],
    ["success", "approved", "done: approved", "success"],
    ["failure", "no_route", "failed: no_route", "failure"],
    ["stopped", "stopped", "stopped", "stopped"],
    [
        "stopped",
        "held at one pause for longer than 1800 s",
        "stopped: held at one pause for longer than 1800 s",
        "stopped",
    ],
] as const)("a run ended in %s (%s) is said as %j", (outcome, reason, words, tone) => {
    expect(ending(outcome, reason)).toEqual({ words, tone });
});

test("an end nobody chose is said as a warning", () => {
    render(
        <FlowView
            flow={REVIEW}
            runs={runsOf([turn("r1", 1, "writer", "x"), doneEvent("r1", "success", "no_route")])}
        />,
    );
    const said = screen.getByText("ended: nobody was chosen to speak next");
    expect(said.className).toBe("wz-ended wz-ended-unchosen");
});

test("a run's output is shown under its turns once it is done: text as it is, the rest as JSON", () => {
    const ended = (output: JsonValue): Runs =>
        runsOf([
            turn("r1", 1, "writer", "v1"),
            { ...doneEvent("r1", "success", "approved"), output } as RunEvent,
        ]);
    const { rerender } = render(<FlowView flow={REVIEW} runs={ended("the final draft")} />);
    expect(screen.getByRole("region", { name: "Output" }).querySelector("pre")?.textContent).toBe(
        "the final draft",
    );
    rerender(<FlowView flow={REVIEW} runs={ended({ score: 3 })} />);
    expect(screen.getByRole("region", { name: "Output" }).querySelector("pre")?.textContent).toBe(
        '{\n  "score": 3\n}',
    );
    rerender(<FlowView flow={REVIEW} runs={ended(null)} />);
    expect(screen.queryByRole("region", { name: "Output" })).toBeNull();
});
