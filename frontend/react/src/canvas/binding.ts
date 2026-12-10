/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The flow agent's binding to wactorz, as the graph draws it: what starts a
 * run, and where its output goes.
 *
 * | Format | Drawn as |
 * | --- | --- |
 * | `agent.subscribes`, `agent.schedule` | a trigger node before the entry's frame: its topics, its schedule, and the fields of `input_schema` |
 * | `agent.publishes` | a publish node after the last frame of the sequence: its topic, and the fields of `agent.output` |
 *
 * A flow with neither is run only when asked (the runs route, `waldiez run`):
 * nothing is drawn for it.
 */
import type { Agent, Day, JsonObject, JsonValue, Schedule } from "../flow";
import { duration } from "./telling";

/** What starts the flow agent's runs: the topics it subscribes to, its schedule, or both. */
export interface TriggerNode {
    readonly type: "trigger";
    readonly id: typeof TRIGGER_ID;
    readonly topics: readonly string[];
    /** The schedule, in words ("every 5 min"). */
    readonly schedule?: string;
    /** The fields a run's input has, by `input_schema`. */
    readonly fields: readonly string[];
}

/** Where the flow agent publishes each run's output. */
export interface PublishNode {
    readonly type: "publish";
    readonly id: typeof PUBLISH_ID;
    readonly topic: string;
    /** The fields of the output, by `agent.output` (the format's default, `result`, without one). */
    readonly fields: readonly string[];
}

export type BindingNode = TriggerNode | PublishNode;

export const TRIGGER_ID = "agent:in";
export const PUBLISH_ID = "agent:out";

/** The binding's nodes, and its edges into the sequence's first frame and out of its last. */
export interface Binding {
    readonly nodes: readonly BindingNode[];
    readonly edges: readonly { readonly id: string; readonly source: string; readonly target: string }[];
}

/** The binding of ``agent``, joined to the first and last of ``frames``, its sequence's drawn frames (node ids). */
export function bindingOf(agent: Agent, frames: readonly string[]): Binding {
    const first = frames.at(0);
    const last = frames.at(-1);
    const nodes: BindingNode[] = [];
    const edges: Binding["edges"][number][] = [];
    const topics = agent.subscribes === undefined ? [] : [agent.subscribes].flat();
    if (topics.length > 0 || agent.schedule !== undefined) {
        nodes.push({
            type: "trigger",
            id: TRIGGER_ID,
            topics,
            ...(agent.schedule === undefined ? {} : { schedule: scheduleWords(agent.schedule) }),
            fields: propertiesOf(agent.input_schema),
        });
        if (first !== undefined) {
            edges.push({ id: TRIGGER_ID, source: TRIGGER_ID, target: first });
        }
    }
    if (agent.publishes !== undefined) {
        nodes.push({
            type: "publish",
            id: PUBLISH_ID,
            topic: agent.publishes,
            fields: Object.keys(agent.output ?? DEFAULT_OUTPUT),
        });
        if (last !== undefined) {
            edges.push({ id: PUBLISH_ID, source: last, target: PUBLISH_ID });
        }
    }
    return { nodes, edges };
}

/** What a run publishes without an `agent.output` of its own (the format's default). */
const DEFAULT_OUTPUT = { result: "{result}" };

/** The property names of an object schema; none for anything else. */
function propertiesOf(schema: JsonObject | undefined): string[] {
    const properties = schema?.["properties"];
    return isRecord(properties) ? Object.keys(properties) : [];
}

function isRecord(value: JsonValue | undefined): value is JsonObject {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}

const DAYS: Readonly<Record<Day, string>> = {
    mon: "Mon",
    tue: "Tue",
    wed: "Wed",
    thu: "Thu",
    fri: "Fri",
    sat: "Sat",
    sun: "Sun",
};

/** A schedule in words: "every 5 min", "daily at 09:00 (Europe/Athens)", "Mon, Fri at 09:00"… */
export function scheduleWords(schedule: Schedule): string {
    const zone = "tz" in schedule ? ` (${schedule.tz})` : "";
    switch (schedule.type) {
        case "interval":
            return `every ${duration(schedule.seconds)}`;
        case "daily":
            return `daily at ${schedule.at}${zone}`;
        case "weekly":
            return `${schedule.days.map(day => DAYS[day]).join(", ")} at ${schedule.at}${zone}`;
        case "once":
            return `once, ${schedule.at}${zone}`;
        case "cron":
            return `cron ${schedule.expr}${zone}`;
    }
}

/** What a trigger says: its topics, and its schedule ("also every 5 min" after topics). */
export function triggerLines(node: TriggerNode): string[] {
    const { topics, schedule } = node;
    if (schedule === undefined) {
        return [...topics];
    }
    return [...topics, topics.length === 0 ? schedule : `also ${schedule}`];
}
