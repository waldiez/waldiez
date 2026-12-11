/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The view in a notebook's cell: the flow drawn, its run live, its questions
 * answered and the run stopped here, each sent to the kernel as a message.
 */
import { FlowView, parseFlow, type Stopping } from "@waldiez/react";
import { useMemo, type ReactElement } from "react";

import { useTrait, type WidgetModel } from "./model";
import { useNotebookScheme } from "./scheme";
import { questionsOf, runsOf, timesOf } from "./state";

export function WidgetApp({ model }: { readonly model: WidgetModel }): ReactElement {
    const doc = useTrait(model, "flow");
    const events = useTrait(model, "events");
    const times = useTrait(model, "times");
    const questions = useTrait(model, "questions");
    const scheme = useNotebookScheme();
    const parsed = useMemo(() => parseFlow(doc), [doc]);
    const runs = useMemo(() => runsOf(events), [events]);
    const timed = useMemo(() => timesOf(times), [times]);
    const asked = useMemo(() => questionsOf(questions), [questions]);
    // Every run here is this kernel's: each can be stopped.
    const stop = useMemo<Stopping>(
        () => ({
            can: () => true,
            onStop: run => {
                model.send({ type: "stop", run });
            },
        }),
        [model],
    );
    if (!parsed.ok) {
        return (
            <section className="wz-widget-note" aria-label="Not a flow">
                <p>This flow cannot be drawn:</p>
                <ul>
                    {parsed.problems.map(problem => (
                        <li key={`${problem.pointer}\n${problem.message}`}>
                            <code>{problem.pointer === "" ? "/" : problem.pointer}</code> {problem.message}
                        </li>
                    ))}
                </ul>
            </section>
        );
    }
    return (
        <FlowView
            flow={parsed.flow}
            runs={runs}
            colorMode={scheme}
            questions={asked}
            onAnswer={(id, answer) => {
                model.send({ type: "answer", id, answer });
            }}
            times={timed}
            stop={stop}
        />
    );
}
