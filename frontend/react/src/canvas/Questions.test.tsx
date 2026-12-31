/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** Whose the keyboard is when a question is asked: an answer is never given by a key meant for something else. */
import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { ReactElement } from "react";

import { example } from "../../../testing/flows";
import { parseFlow, type Flow } from "../flow";
import { follow, NO_RUNS, type RunEvent } from "../run";
import { FlowView } from "./FlowView";
import { Questions, type Asked } from "./Questions";

function review(): Flow {
    const parsed = parseFlow(example("review.waldiez"));
    if (!parsed.ok) {
        throw new Error("the review flow does not parse");
    }
    return parsed.flow;
}

const REVIEW = review();

test("a question does not take the keyboard from what a person is typing in", async () => {
    const answers: string[] = [];
    const user = userEvent.setup();
    const page = (questions: readonly Asked[]): ReactElement => (
        <>
            <input aria-label="Note" />
            <FlowView flow={REVIEW} questions={questions} onAnswer={(_id, answer) => answers.push(answer)} />
        </>
    );
    const { rerender } = render(page([]));
    const note = screen.getByLabelText<HTMLInputElement>("Note");
    await user.type(note, "ask");
    rerender(page([{ id: "q1", text: "Pay?", options: ["approve", "reject"], context: "" }]));
    await user.keyboard(" Maria first{Enter}");
    expect(note.value).toBe("ask Maria first");
    expect(answers).toEqual([]);
    expect(screen.getByRole("alert").textContent).toBe("Pay?");
});

test("with options to pick, the question has the focus and no option does: a key picks nothing", async () => {
    const answers: string[] = [];
    const user = userEvent.setup();
    render(
        <FlowView
            flow={REVIEW}
            questions={[{ id: "q1", text: "Pay?", options: ["approve", "reject"], context: "" }]}
            onAnswer={(_id, answer) => answers.push(answer)}
        />,
    );
    expect(document.activeElement).toBe(screen.getByRole("form", { name: "Pay?" }));
    await user.keyboard(" {Enter}");
    expect(answers).toEqual([]);
    await user.keyboard("{Tab}{Enter}");
    expect(answers).toEqual(["approve"]);
});

test("a question takes the focus from a button of the view, but not from a field, or a page around it", () => {
    const questions = [{ id: "q1", text: "Say why.", options: [], context: "" }];
    const turn = (run: string): RunEvent => {
        return {
            event: "turn",
            run,
            conversation: "review",
            depth: 0,
            turn: 1,
            speaker: "writer",
            text: "a",
            cost_usd: 0,
        };
    };
    const runs = [turn("one"), turn("two")].reduce(follow, NO_RUNS);
    const stop = { can: () => true, onStop: () => undefined };
    const view = (asked: readonly Asked[]): ReactElement => (
        <FlowView flow={REVIEW} runs={runs} stop={stop} questions={asked} onAnswer={() => undefined} />
    );
    const { rerender, unmount } = render(view([]));
    screen.getByRole("combobox").focus();
    rerender(view(questions));
    expect(document.activeElement).toBe(screen.getByRole("combobox"));
    rerender(view([]));
    screen.getByRole("button", { name: "Stop run" }).focus();
    rerender(view(questions));
    expect(document.activeElement).toBe(screen.getByLabelText("Your answer"));
    unmount();

    // A page that keeps its fields in a shadow root, as the dashboard's parts may.
    const host = document.body.appendChild(document.createElement("div"));
    const field = document.createElement("input");
    host.attachShadow({ mode: "open" }).append(field);
    field.focus();
    render(view(questions));
    expect(host.shadowRoot?.activeElement).toBe(field);
    host.remove();
});

test("a question with a time limit says how long is left, counting down", () => {
    vi.useFakeTimers({ now: 1000 });
    try {
        const asked = { id: "q1", text: "Pay?", options: [], context: "", until: 91_000 };
        render(<FlowView flow={REVIEW} questions={[asked]} onAnswer={() => undefined} />);
        expect(screen.getByRole("timer").textContent).toBe("Time left to answer: 1:30");
        act(() => {
            vi.advanceTimersByTime(31_000);
        });
        expect(screen.getByRole("timer").textContent).toBe("Time left to answer: 0:59");
    } finally {
        vi.useRealTimers();
    }
});

test("a question whose answer is on its way takes no other", () => {
    const answered: string[] = [];
    const asked = { id: "q", text: "Publish?", context: "", sent: true };
    const onAnswer = (_id: string, answer: string): void => void answered.push(answer);
    const { rerender } = render(
        <Questions questions={[{ ...asked, options: ["yes"] }]} onAnswer={onAnswer} />,
    );
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "yes" }).disabled).toBe(true);
    expect(screen.getByRole("status").textContent).toBe("Sending…");
    rerender(<Questions questions={[{ ...asked, sent: false, options: [] }]} onAnswer={onAnswer} />);
    fireEvent.change(screen.getByLabelText("Your answer"), { target: { value: "no" } });
    rerender(<Questions questions={[{ ...asked, options: [] }]} onAnswer={onAnswer} />);
    fireEvent.keyDown(screen.getByLabelText("Your answer"), { key: "Enter" });
    expect(answered).toEqual([]);
});
