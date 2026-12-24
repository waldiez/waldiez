/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What is wrong with a flow, or worth saying about it: errors first, then
 * warnings, each with the JSON pointer of where it is, as the Python loader
 * reports them. Given the flow runner's refusals, it says too what keeps the
 * flow to an export, or that it runs either way. Given `onPick`, each place is
 * a button: an editor shows what is there. Given `place`, a place is said in
 * words, its pointer in the tooltip.
 *
 * It takes one line under the canvas when nothing is wrong: the list folds
 * under its count, opened while there are errors, closed while there are only
 * warnings (a click opens it).
 */
import type { ReactElement } from "react";

import type { Problem } from "../flow";

export interface ProblemListProps {
    readonly problems: readonly Problem[];
    /**
     * What the flow runner refuses that an export runs, when it was judged:
     * listed as "export only", and with none, said to run either way.
     */
    readonly refusals?: readonly Problem[];
    /** Who judged the refusals, in a few words ("a flow runner's default settings"). */
    readonly judgedBy?: string;
    /** Makes each problem's place a button, told of the problem picked. */
    readonly onPick?: (problem: Problem) => void;
    /** The words for a place (its pointer); the pointer itself when not given. */
    readonly place?: (pointer: string) => string;
    /** The templates the input schema gives (`inputTemplates`), said beside the count. */
    readonly templates?: readonly string[];
}

/** The templates a run's input gives, beside the count; none said when there are none. */
function Templates({ templates }: { readonly templates: readonly string[] }): ReactElement | null {
    return templates.length === 0 ? null : (
        <p className="wz-problems-templates">
            Templates: {templates.join(", ")} from <code>input_schema</code>
        </p>
    );
}

const NO_TEMPLATES: readonly string[] = [];

/** "2 errors, 1 warning": what a list holds, in words. */
export function problemCount(problems: readonly Problem[]): string {
    const errors = problems.filter(p => p.severity === "error").length;
    const warnings = problems.length - errors;
    const said = [counted(errors, "error"), counted(warnings, "warning")].filter(s => s !== "");
    return said.length === 0 ? "no problems" : said.join(", ");
}

function counted(n: number, what: string): string {
    if (n === 0) {
        return "";
    }
    return n === 1 ? `1 ${what}` : `${String(n)} ${what}s`;
}

export function ProblemList({
    problems,
    refusals,
    judgedBy,
    onPick,
    place,
    templates = NO_TEMPLATES,
}: ProblemListProps): ReactElement | null {
    if (problems.length === 0 && refusals === undefined && templates.length === 0) {
        return null;
    }
    const ordered = [
        ...problems.filter(p => p.severity === "error"),
        ...problems.filter(p => p.severity === "warning"),
    ];
    const head = (
        <h3 className="wz-problems-head">
            {problemCount(problems)}
            <Runs refusals={refusals} />
        </h3>
    );
    if (problems.length === 0 && (refusals ?? []).length === 0) {
        return (
            <section className="wz-problems" aria-label="Problems">
                <Templates templates={templates} />
                {head}
            </section>
        );
    }
    const hasErrors = ordered[0]?.severity === "error";
    return (
        <section className="wz-problems" aria-label="Problems">
            <Templates templates={templates} />
            <details className="wz-problems-fold" open={hasErrors}>
                <summary>{head}</summary>
                <Listed
                    ordered={ordered}
                    refusals={refusals}
                    judgedBy={judgedBy}
                    onPick={onPick}
                    place={place}
                />
            </details>
        </section>
    );
}

function Listed({
    ordered,
    refusals,
    judgedBy,
    onPick,
    place,
}: {
    readonly ordered: readonly Problem[];
    readonly refusals: readonly Problem[] | undefined;
    readonly judgedBy: string | undefined;
    readonly onPick: ((problem: Problem) => void) | undefined;
    readonly place: ((pointer: string) => string) | undefined;
}): ReactElement {
    return (
        <>
            <ul>
                {ordered.map((problem, i) => (
                    // A flow can say the same thing twice at one place, so the place in the list keys it too.
                    <li
                        key={`${String(i)}\n${problem.pointer}`}
                        className={`wz-problem wz-problem-${problem.severity}`}
                    >
                        <span className="wz-problem-severity">{problem.severity}</span>
                        <Place problem={problem} onPick={onPick} place={place} />
                        <span className="wz-problem-message">{problem.message}</span>
                    </li>
                ))}
            </ul>
            {refusals === undefined || refusals.length === 0 ? null : (
                <>
                    <p className="wz-problems-note">
                        wactorz&apos;s flow runner refuses these
                        {judgedBy === undefined ? "" : ` (judged by ${judgedBy})`}; exported, the flow runs
                        them.
                    </p>
                    <ul aria-label="Export only">
                        {refusals.map((refusal, i) => (
                            <li
                                key={`${String(i)}\n${refusal.pointer}`}
                                className="wz-problem wz-problem-refusal"
                            >
                                <span className="wz-problem-severity">export only</span>
                                <Place problem={refusal} onPick={onPick} place={place} />
                                <span className="wz-problem-message">{refusal.message}</span>
                            </li>
                        ))}
                    </ul>
                </>
            )}
        </>
    );
}

/** The two ways a flow runs, for who wonders. */
const TWO_WAYS =
    "Two ways to run a flow. Sent as data to a running wactorz, its flow runner runs it within that " +
    "wactorz's settings (no code, only the models and tools allowed). Exported, the flow becomes an agent " +
    "of its own, which runs all of it.";

/** Where the flow runs, after the count: either way, or as an export only. */
function Runs({ refusals }: { readonly refusals: readonly Problem[] | undefined }): ReactElement | null {
    if (refusals === undefined) {
        return null;
    }
    return (
        <span
            className={refusals.length === 0 ? "wz-runs wz-runs-both" : "wz-runs wz-runs-export"}
            title={TWO_WAYS}
        >
            {refusals.length === 0
                ? " · runs on wactorz's flow runner, and exported"
                : ` · runs only exported: the flow runner refuses ${String(refusals.length)} ${refusals.length === 1 ? "thing" : "things"}`}
        </span>
    );
}

function Place({
    problem,
    onPick,
    place,
}: {
    readonly problem: Problem;
    readonly onPick: ((problem: Problem) => void) | undefined;
    readonly place: ((pointer: string) => string) | undefined;
}): ReactElement {
    const pointer = problem.pointer === "" ? "/" : problem.pointer;
    const at =
        place === undefined ? (
            <code className="wz-problem-at">{pointer}</code>
        ) : (
            <span className="wz-problem-at wz-problem-words" title={pointer}>
                {place(problem.pointer)}
            </span>
        );
    if (onPick === undefined) {
        return at;
    }
    return (
        <button
            type="button"
            className="wz-problem-pick"
            onClick={() => {
                onPick(problem);
            }}
        >
            {at}
        </button>
    );
}
