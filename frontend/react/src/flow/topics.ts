/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow agent's topics: whether each can be one, and whether it would hear itself,
 * or one message twice, as the loader checks it (`waldiez.flow.topics`). A run's output published where the
 * flow listens starts another run, whose output starts the next, without end.
 */
import { quoted, type Problem } from "./problems";
import type { Agent } from "./types";

/** The most bytes a topic takes: MQTT sends its length in two. */
const MOST_BYTES = 65535;

/** Why ``topic`` is none (or no filter, for ``listening``), or undefined when it is one. */
function spelling(topic: string, listening: boolean): string | undefined {
    if (/[\p{Cc}\p{Cs}]/u.test(topic)) {
        return `${quoted(topic)} holds a control character, which no topic can`;
    }
    if (new TextEncoder().encode(topic).length > MOST_BYTES) {
        return `a topic takes at most ${String(MOST_BYTES)} bytes`;
    }
    if (!listening) {
        return /[+#]/u.test(topic)
            ? `${quoted(topic)} is not one topic: + and # are for listening only`
            : undefined;
    }
    return /^(?:(?:[^+#/]*|\+)\/)*(?:[^+#/]*|\+|#)$/u.test(topic)
        ? undefined
        : `${quoted(topic)} cannot be listened on: + stands for one whole level,` +
              " and # for all that is left, at the end";
}

/** Whether the MQTT filter ``subscribed`` takes in ``topic``: ``+`` a level, ``#`` the rest. */
function takesIn(subscribed: string, topic: string): boolean {
    const levels = topic.split("/");
    const filter = subscribed.split("/");
    const rest = filter.indexOf("#");
    const fixed = rest === -1 ? filter : filter.slice(0, rest);
    if (rest === -1 ? fixed.length !== levels.length : fixed.length > levels.length) {
        return false;
    }
    return fixed.every((level, at) => level === "+" || level === levels[at]);
}

/** Whether some topic is taken in by both of the filters. */
function overlap(one: string, other: string): boolean {
    const left = one.split("/");
    const right = other.split("/");
    for (const [at, a] of left.entries()) {
        const b = right[at];
        if (a === "#" || b === "#") {
            return true;
        }
        if (b === undefined || (a !== b && a !== "+" && b !== "+")) {
            return false;
        }
    }
    const longer = right.slice(left.length);
    return longer.length === 0 || longer[0] === "#"; // "a/#" takes in "a" too
}

/** An error at each of ``agent``'s topics that is none, or would start runs it should not. */
export function topicProblems(agent: Agent): Problem[] {
    const { subscribes = [], publishes } = agent;
    const unsent = publishes === undefined ? undefined : spelling(publishes, false);
    const sent = unsent === undefined ? publishes : undefined;
    const problems = unsent === undefined ? [] : [error("/agent/publishes", unsent)];
    if (typeof subscribes === "string") {
        return [...problems, ...listens("/agent/subscribes", subscribes, sent)];
    }
    const read = new Set(subscribes.filter(topic => spelling(topic, true) === undefined));
    const listening = subscribes.flatMap((topic, i) => {
        const at = `/agent/subscribes/${String(i)}`;
        const also = subscribes
            .slice(0, i)
            .find(before => read.has(topic) && read.has(before) && overlap(before, topic));
        const twice =
            also === undefined
                ? []
                : [
                      error(
                          at,
                          `${quoted(topic)} takes in messages ${quoted(also)} does: each would start a run twice`,
                      ),
                  ];
        return [...listens(at, topic, sent), ...twice];
    });
    return [...problems, ...listening];
}

function listens(at: string, topic: string, publishes: string | undefined): Problem[] {
    const unread = spelling(topic, true);
    if (unread !== undefined) {
        return [error(at, unread)];
    }
    if (publishes === undefined || !takesIn(topic, publishes)) {
        return [];
    }
    return [
        error(
            at,
            `${quoted(topic)} takes in what this flow publishes (${quoted(publishes)}):` +
                " each run would start another, without end",
        ),
    ];
}

function error(pointer: string, message: string): Problem {
    return { pointer, message, severity: "error" };
}
