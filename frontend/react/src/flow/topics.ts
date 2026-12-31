/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow agent's topics: whether it would hear itself, or one message twice, as
 * the loader checks it (`waldiez.flow.topics`). A run's output published where the
 * flow listens starts another run, whose output starts the next, without end.
 */
import { quoted, type Problem } from "./problems";
import type { Agent } from "./types";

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

/** An error at each of ``agent``'s subscriptions that would start runs it should not. */
export function topicProblems(agent: Agent): Problem[] {
    const { subscribes, publishes } = agent;
    if (subscribes === undefined) {
        return [];
    }
    if (typeof subscribes === "string") {
        return hearsItself("/agent/subscribes", subscribes, publishes);
    }
    return subscribes.flatMap((topic, i) => {
        const at = `/agent/subscribes/${String(i)}`;
        const also = subscribes.slice(0, i).find(before => overlap(before, topic));
        const twice =
            also === undefined
                ? []
                : [
                      error(
                          at,
                          `${quoted(topic)} takes in messages ${quoted(also)} does: each would start a run twice`,
                      ),
                  ];
        return [...hearsItself(at, topic, publishes), ...twice];
    });
}

function hearsItself(at: string, topic: string, publishes: string | undefined): Problem[] {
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
