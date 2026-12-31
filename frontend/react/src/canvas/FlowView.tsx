/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow and its runs, ready to embed: the canvas, the run it follows, the
 * turns of that run, a picker when there are several, and over its turns the
 * questions it waits on a person for, when its host gives them (another run's
 * are one click away). A host that can stop runs gets "Stop run" beside the
 * figures of the one followed, while it goes; one that can step runs gets the
 * buttons that do over the turns, where a run that is held says what is next.
 *
 * It styles itself (its stylesheet goes in the page once, however many views
 * there are), so an embedder imports nothing but the component, and it works
 * on pages whose content policy allows no stylesheet from elsewhere.
 */
import { ReactFlowProvider } from "@xyflow/react";
import { useDeferredValue, useState, type ReactElement } from "react";

import type { Flow, Problem } from "../flow";
import { NO_RUNS, type Run, type Runs, type RunTimes } from "../run";
import { FlowChips } from "./FlowChips";
import { FlowCanvas, type ColorScheme } from "./FlowCanvas";
import { ProblemList } from "./ProblemList";
import { Questions, type Asked } from "./Questions";
import { RunFigures } from "./RunFigures";
import { RunPicker } from "./RunPicker";
import { RunTimeline } from "./RunTimeline";
import { StepPanel, type Stepping } from "./StepPanel";
import { Standing } from "./Standing";
import { Styles } from "./Styles";

/** The run's turns and what it asks a person; questions no run shown asks, on their own. */
function Side({
    flow,
    runs,
    run,
    questions = NO_QUESTIONS,
    onAnswer,
    onPick,
    stepping,
}: {
    readonly flow: Flow;
    readonly runs: Runs;
    readonly run: Run | undefined;
    readonly questions: readonly Asked[] | undefined;
    readonly onAnswer: ((id: string, answer: string) => void) | undefined;
    readonly onPick: (run: string) => void;
    readonly stepping: Stepping | undefined;
}): ReactElement | null {
    const asked = questions.filter(q => q.run === undefined || q.run === run?.id);
    // Those of runs not seen here (begun before the page was opened), said to be so.
    const unseen = questions.filter(q => q.run !== undefined && q.run !== run?.id && !runs.byId.has(q.run));
    const waiting = onAnswer === undefined ? [] : elsewhere(runs, questions, run);
    const shown = (
        <>
            <Questions questions={asked} onAnswer={onAnswer} />
            <Questions questions={unseen} onAnswer={onAnswer} from={UNSEEN} />
            {waiting.length === 0 ? null : (
                <p className="wz-waiting-elsewhere">
                    Also waiting for an answer:{" "}
                    {waiting.map(other => (
                        <button
                            key={other.id}
                            type="button"
                            onClick={() => {
                                onPick(other.id);
                            }}
                        >
                            run #{other.number}
                        </button>
                    ))}
                </p>
            )}
        </>
    );
    if (run !== undefined) {
        return (
            <RunTimeline flow={flow} run={run}>
                <StepPanel key={run.id} flow={flow} run={run} stepping={stepping} />
                {shown}
            </RunTimeline>
        );
    }
    return questions.length === 0 || onAnswer === undefined ? null : (
        <section className="wz-timeline" aria-label="Questions">
            {shown}
        </section>
    );
}

/** Where the run followed is at, and which to follow when there are several. */
function Followed({
    flow,
    runs,
    run,
    times,
    picked,
    onPick,
    stop,
}: {
    readonly flow: Flow;
    readonly runs: Runs;
    readonly run: Run | undefined;
    readonly times: ReadonlyMap<string, RunTimes> | undefined;
    readonly picked: string | undefined;
    readonly onPick: (run: string | undefined) => void;
    readonly stop: Stopping | undefined;
}): ReactElement {
    // The run followed while it goes, if its host can stop it.
    const stoppable =
        run !== undefined && run.ended === undefined && stop?.can(run.id) === true
            ? { run: run.id, onStop: stop.onStop }
            : undefined;
    return (
        <>
            {run === undefined ? null : <RunFigures flow={flow} run={run} times={times?.get(run.id)} />}
            {stoppable === undefined ? null : (
                <button
                    type="button"
                    className="wz-stop-run"
                    onClick={() => {
                        stoppable.onStop(stoppable.run);
                    }}
                >
                    Stop run
                </button>
            )}
            {runs.order.length > 1 ? <RunPicker runs={runs} selected={picked} onSelect={onPick} /> : null}
        </>
    );
}

/** Which runs a host can stop, and how. */
export interface Stopping {
    readonly can: (run: string) => boolean;
    readonly onStop: (run: string) => void;
}

/** The runs other than the one shown that ask a question, as they started. */
function elsewhere(runs: Runs, questions: readonly Asked[], shown: Run | undefined): Run[] {
    const asking = new Set(
        questions.flatMap(q => (q.run === undefined || q.run === shown?.id ? [] : [q.run])),
    );
    return runs.order.flatMap(id => {
        const other = runs.byId.get(id);
        return other !== undefined && asking.has(id) ? [other] : [];
    });
}

/** Said over the questions of runs whose turns the page has not. */
const UNSEEN = "From a run begun before this page was opened:";

/** The run to follow when none is picked: the newest whose start was seen, if one was. */
function newest(runs: Runs): string | undefined {
    return runs.order.findLast(id => runs.byId.get(id)?.joined !== true) ?? runs.order.at(-1);
}

/** No run asks anything. */
const NO_QUESTIONS: readonly Asked[] = [];

/** A flow with nothing said about it. */
const NO_PROBLEMS: readonly Problem[] = [];

export interface FlowViewProps {
    readonly flow: Flow;
    /** Its runs, as `follow` builds them from the flow agent's events. */
    readonly runs?: Runs;
    /** Light, dark, or the reader's system setting (the default). */
    readonly colorMode?: ColorScheme;
    /** What is wrong with the flow, or worth saying (`checkFlow`), listed under the canvas. */
    readonly problems?: readonly Problem[];
    /** What its runs wait on a person for, answered through ``onAnswer``. */
    readonly questions?: readonly Asked[];
    readonly onAnswer?: (id: string, answer: string) => void;
    /** When its runs were heard of first and last, by run id: the run followed's "Elapsed". */
    readonly times?: ReadonlyMap<string, RunTimes>;
    /** Stops a run: "Stop run" is offered for the run followed while it goes, if `can` says so. */
    readonly stop?: Stopping;
    /**
     * Steps runs: "Step", "Go on" and "Pause" are offered over the turns of the run followed
     * while it goes, if `can` says so. Where a held run is shows either way.
     */
    readonly stepping?: Stepping;
    /** A run to show, as if the reader had picked it, each time it is another: the one just started. */
    readonly show?: string | undefined;
}

/** A flow drawn, with its runs followed live. */
export function FlowView(props: FlowViewProps): ReactElement {
    return (
        <Standing given={props.flow} what="This flow">
            <View {...props} />
        </Standing>
    );
}

function View({
    flow,
    runs: latestRuns = NO_RUNS,
    colorMode = "system",
    problems = NO_PROBLEMS,
    questions: latestQuestions,
    onAnswer,
    times,
    stop: latestStop,
    stepping: latestStepping,
    show,
}: FlowViewProps): ReactElement {
    // What a run tells can resize the canvas (its turns beside it, the bar above it). The
    // canvas hears of a new size while the browser lays the page out, and React then draws
    // whatever waits, except what is deferred: a size changed there is an error on the page
    // ("ResizeObserver loop completed with undelivered notifications").
    const runs = useDeferredValue(latestRuns);
    const questions = useDeferredValue(latestQuestions);
    const stop = useDeferredValue(latestStop);
    const stepping = useDeferredValue(latestStepping);
    // The run the reader picked; while none is, the view follows the newest.
    const [picked, setPicked] = useState<string | undefined>(show);
    const [asked, setAsked] = useState(show);
    if (show !== asked) {
        setAsked(show);
        setPicked(show);
    }
    const followed = picked !== undefined && runs.byId.has(picked) ? picked : newest(runs);
    const run = followed === undefined ? undefined : runs.byId.get(followed);
    return (
        <div className="waldiez" data-color-mode={colorMode}>
            <Styles />
            <header className="wz-bar">
                <h2 className="wz-title">{flow.name}</h2>
                <FlowChips flow={flow} />
                {flow.description === undefined ? null : <p className="wz-description">{flow.description}</p>}
                <Followed
                    flow={flow}
                    runs={runs}
                    run={run}
                    times={times}
                    picked={picked}
                    onPick={setPicked}
                    stop={stop}
                />
            </header>
            <div className="wz-body">
                <div className="wz-stage">
                    <ReactFlowProvider>
                        <FlowCanvas flow={flow} run={run} colorMode={colorMode} />
                    </ReactFlowProvider>
                </div>
                <Side
                    flow={flow}
                    runs={runs}
                    run={run}
                    questions={questions}
                    onAnswer={onAnswer}
                    onPick={setPicked}
                    stepping={stepping}
                />
            </div>
            <ProblemList problems={problems} />
        </div>
    );
}
