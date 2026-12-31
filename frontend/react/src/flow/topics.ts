/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow agent's topics: whether it would hear what it publishes, as the
 * loader checks it (`waldiez.flow.topics`). A run's output published where the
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

/** An error at each of ``agent``'s subscriptions that takes in what it publishes. */
export function topicProblems(agent: Agent): Problem[] {
    const { subscribes, publishes } = agent;
    if (subscribes === undefined || publishes === undefined) {
        return [];
    }
    const one = typeof subscribes === "string";
    return (one ? [subscribes] : subscribes).flatMap((topic, i) =>
        takesIn(topic, publishes)
            ? [
                  {
                      pointer: one ? "/agent/subscribes" : `/agent/subscribes/${String(i)}`,
                      message:
                          `${quoted(topic)} takes in what this flow publishes (${quoted(publishes)}):` +
                          " each run would start another, without end",
                      severity: "error" as const,
                  },
              ]
            : [],
    );
}
