/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * Whether a model or tool keeps the flow off the flow runner (its data path):
 * read from the refusals of a flow that loads (`refusals`), as the Library
 * marks each one.
 */
import type { Id, Problem } from "../flow";
import { pointerOf } from "./doc";

/** What a model or tool is marked with, and why. */
export interface RunMark {
    /** Whether the flow runner takes it. */
    readonly runs: boolean;
    readonly words: string;
    readonly why: string;
}

/**
 * The mark of ``id`` in ``section``, by ``refused`` (judged by ``judgedBy``);
 * none while the flow does not load (``refused`` unset).
 */
export function runMark(
    section: "models" | "tools",
    id: Id,
    refused: readonly Problem[] | undefined,
    judgedBy: string,
): RunMark | undefined {
    if (refused === undefined) {
        return undefined;
    }
    const at = pointerOf([section, id]);
    const found = refused.find(p => p.pointer === at || p.pointer.startsWith(`${at}/`));
    return found === undefined
        ? { runs: true, words: "flow runner ✓", why: `The flow runner takes it, by ${judgedBy}.` }
        : {
              runs: false,
              words: "export only",
              why: `${found.message.charAt(0).toUpperCase()}${found.message.slice(1)}.`,
          };
}
