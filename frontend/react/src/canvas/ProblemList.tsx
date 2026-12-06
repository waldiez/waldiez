/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What is wrong with a flow, or worth saying about it: errors first, then
 * warnings, each with the JSON pointer of where it is, as the Python loader
 * reports them. Given `onPick`, each place is a button: an editor shows what
 * is there.
 */
import type { ReactElement } from "react";

import type { Problem } from "../flow";

export interface ProblemListProps {
    readonly problems: readonly Problem[];
    /** Makes each problem's place a button, told of the problem picked. */
    readonly onPick?: (problem: Problem) => void;
}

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

export function ProblemList({ problems, onPick }: ProblemListProps): ReactElement | null {
    if (problems.length === 0) {
        return null;
    }
    const ordered = [
        ...problems.filter(p => p.severity === "error"),
        ...problems.filter(p => p.severity === "warning"),
    ];
    return (
        <section className="wz-problems" aria-label="Problems">
            <h3 className="wz-problems-head">{problemCount(problems)}</h3>
            <ul>
                {ordered.map((problem, i) => (
                    // A flow can say the same thing twice at one place, so the place in the list keys it too.
                    <li
                        key={`${String(i)}\n${problem.pointer}`}
                        className={`wz-problem wz-problem-${problem.severity}`}
                    >
                        <span className="wz-problem-severity">{problem.severity}</span>
                        <Place problem={problem} onPick={onPick} />
                        <span className="wz-problem-message">{problem.message}</span>
                    </li>
                ))}
            </ul>
        </section>
    );
}

function Place({
    problem,
    onPick,
}: {
    readonly problem: Problem;
    readonly onPick: ((problem: Problem) => void) | undefined;
}): ReactElement {
    const at = <code className="wz-problem-at">{problem.pointer === "" ? "/" : problem.pointer}</code>;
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
