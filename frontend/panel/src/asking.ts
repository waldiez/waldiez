/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A flow agent's runs, started and answered from the tab: a run started on
 * the agent's runs route (`waldiez/ext/agents.py`), or its debug route to step it
 * (`waldiez/ext/debug.py`), and the questions its runs
 * put to a person read from wactorz's questions (`GET /api/questions`) and
 * answered there, as the dashboard's Inbox answers them.
 */
import type { Asked } from "@waldiez/react";

/** Where wactorz lists the questions agents asked. */
export const QUESTIONS_ROUTE = "/api/questions";
/** How a run's question ids begin (`waldiez/agent/runs.py`). */
const QUESTION_PREFIX = "waldiez-";

/** Where a run of ``agent`` is started. */
export function runsRoute(agent: string): string {
    return `/api/waldiez/flows/${encodeURIComponent(agent)}/runs`;
}

/** Where a run of ``agent`` to be stepped is started: it is held at its first stop. */
export function debugRoute(agent: string): string {
    return `/api/waldiez/flows/${encodeURIComponent(agent)}/debug`;
}

/** Where the run ``run`` of ``agent`` is told ``action``: each kind of run has its own route. */
export function actionRoute(agent: string, run: string, stepped: boolean, action: string): string {
    return `${(stepped ? debugRoute : runsRoute)(agent)}/${encodeURIComponent(run)}/${action}`;
}

/** Where the debug run ``run`` of ``agent`` says where it is. */
export function runRoute(agent: string, run: string): string {
    return `${debugRoute(agent)}/${encodeURIComponent(run)}`;
}

/** Where ``agent`` lists the runs it recorded, once each has ended. */
export function recordedRoute(agent: string): string {
    return `/api/waldiez/flows/${encodeURIComponent(agent)}/recorded`;
}

/** The run id in either route's answer to a start, if it is one. */
export function startedRun(value: unknown): string | undefined {
    const run = isObject(value) ? value["run"] : undefined;
    return typeof run === "string" ? run : undefined;
}

/** A question one of the agent's runs asks, with the agent's id it is answered through. */
export interface Open extends Asked {
    readonly agentId: string;
}

/** The open questions in wactorz's answer that runs of flow agent ``agent`` ask, oldest first. */
export function readOpen(value: unknown, agent: string): Open[] {
    const open = isObject(value) ? value["open"] : undefined;
    if (!Array.isArray(open)) {
        return [];
    }
    return open.flatMap((item: unknown): Open[] => {
        if (!isObject(item) || item["agent"] !== agent) {
            return [];
        }
        const { id, agent_id: agentId, text, options, context } = item;
        if (typeof id !== "string" || !id.startsWith(QUESTION_PREFIX) || typeof agentId !== "string") {
            return [];
        }
        const picks = Array.isArray(options) ? options.filter((o): o is string => typeof o === "string") : [];
        const asked = { id, agentId, text: words(text), options: picks, context: words(context) };
        const run = runOf(id);
        return [run === undefined ? asked : { ...asked, run }];
    });
}

/** The run that asks the question ``id`` (`run_of` in `waldiez/agent/runs.py`). */
export function runOf(id: string): string | undefined {
    const rest = id.slice(QUESTION_PREFIX.length);
    const cut = rest.lastIndexOf("-");
    return cut > 0 && /^\d+$/.test(rest.slice(cut + 1)) ? rest.slice(0, cut) : undefined;
}

/** How ``question`` is answered: the route, and a pick of an option or, with none, the words. */
export function answerOf(question: Open, answer: string): { readonly path: string; readonly body: string } {
    const path = `${QUESTIONS_ROUTE}/${encodeURIComponent(question.agentId)}/${encodeURIComponent(question.id)}/answer`;
    const body = question.options.length > 0 ? { option: answer } : { text: answer };
    return { path, body: JSON.stringify(body) };
}

/** A POST of JSON, as the host's `request` takes it. */
export function posted(body: string): RequestInit {
    return { method: "POST", headers: { "Content-Type": "application/json" }, body };
}

function words(value: unknown): string {
    return typeof value === "string" ? value : "";
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
