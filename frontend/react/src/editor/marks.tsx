/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The problems at a field, said at the field: the editor hands the inspector
 * the document's problems, and a field shows those at its path or inside it
 * (a prompt's line, a schema's property), its box marked. What is said of a
 * thing as a whole (a participant in no conversation) is said under its
 * heading. With no problems given (a field shown on its own), none are said.
 */
import { createContext, use, type ReactElement } from "react";

import type { Problem } from "../flow";
import { pointerOf, type Path } from "./doc";

const ProblemsContext = createContext<readonly Problem[]>([]);

/** Gives the fields inside it ``problems`` to say. */
export const ProblemsAtFields = ProblemsContext.Provider;

/** The problems at ``path``, or inside it unless ``exact``. */
export function useProblemsAt(path: Path | undefined, exact = false): readonly Problem[] {
    const problems = use(ProblemsContext);
    if (path === undefined) {
        return [];
    }
    const at = pointerOf(path);
    return problems.filter(p => p.pointer === at || (!exact && p.pointer.startsWith(`${at}/`)));
}

/** A field's class: marked when it has an error, or else a warning. */
export function fieldClass(problems: readonly Problem[]): string {
    if (problems.some(p => p.severity === "error")) {
        return "wz-field wz-field-bad";
    }
    return problems.length > 0 ? "wz-field wz-field-warned" : "wz-field";
}

/** A field's class, and the pointer it is at (`data-at`), for a picked problem to focus it (`focus.ts`). */
export function fieldMarks(
    problems: readonly Problem[],
    path: Path | undefined,
): { readonly className: string; readonly "data-at"?: string } {
    const className = fieldClass(problems);
    return path === undefined ? { className } : { className, "data-at": pointerOf(path) };
}

/** The ids of what is said under the box ``id``: its problems, and its hint. */
export function saidIds(id: string): { readonly problems: string; readonly hint: string } {
    return { problems: `${id}-problems`, hint: `${id}-hint` };
}

/** Whether the box ``id`` is wrong, and where what is said of it is, for assistive technology. */
export function invalid(
    id: string,
    problems: readonly Problem[],
    hint: string | undefined,
): { "aria-invalid"?: true; "aria-describedby"?: string } {
    const said = saidIds(id);
    const by = [...(problems.length > 0 ? [said.problems] : []), ...(hint === undefined ? [] : [said.hint])];
    return {
        ...(problems.some(p => p.severity === "error") ? { "aria-invalid": true } : {}),
        ...(by.length === 0 ? {} : { "aria-describedby": by.join(" ") }),
    };
}

/** A field's hint, under its box ``id``. */
export function Hint({
    id,
    hint,
}: {
    readonly id: string;
    readonly hint: string | undefined;
}): ReactElement | null {
    return hint === undefined ? null : (
        <p id={saidIds(id).hint} className="wz-field-hint">
            {hint}
        </p>
    );
}

/** What is said at a field (its box ``of``, where it has one): each problem's message. */
export function Said({
    problems,
    of,
}: {
    readonly problems: readonly Problem[];
    readonly of?: string;
}): ReactElement | null {
    if (problems.length === 0) {
        return null;
    }
    return (
        <ul className="wz-field-problems" {...(of === undefined ? {} : { id: saidIds(of).problems })}>
            {problems.map((problem, i) => (
                // A place can be told the same thing twice, so its place in the list keys it too.
                <li key={`${String(i)}\n${problem.message}`} className={`wz-field-${problem.severity}`}>
                    {problem.message}
                </li>
            ))}
        </ul>
    );
}

/** What is said of the thing at ``path`` as a whole: under its heading. */
export function SaidOf({ path }: { readonly path: Path }): ReactElement | null {
    return <Said problems={useProblemsAt(path, true)} />;
}
