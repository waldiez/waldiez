/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The kernel, as a view hears it and tells it things. It sends a run's events one
 * by one, as messages, and all of them now and then, as the trait `events`
 * (`LiveView.tell` in `waldiez/widget.py`): what was sent before a view listened is
 * asked for. It answers every message, so one it does not answer in `ANSWER_MS` was
 * told to nobody: the kernel was restarted, or is busy with a cell.
 */
import { useEffect, useMemo, useSyncExternalStore } from "react";

import type { WidgetModel } from "./model";

/** How long the kernel has to answer a message. */
export const ANSWER_MS = 5000;

const EVENTS = "change:events";
const MESSAGE = "msg:custom";

/** What was heard of the kernel. */
export interface Heard {
    /** The run's events, in their order, none missing between two. */
    readonly events: readonly unknown[];
    /** Whether it did not answer what it was last told. */
    readonly silent: boolean;
}

export class Kernel {
    private heard: Heard;
    private readonly changed = new Set<() => void>();
    private waiting: ReturnType<typeof setTimeout> | undefined;

    constructor(private readonly model: WidgetModel) {
        this.heard = { events: listOf(model.get("events")), silent: false };
    }

    /** What was heard so far: the same object until there is more. */
    readonly now = (): Heard => this.heard;

    readonly subscribe = (changed: () => void): (() => void) => {
        this.changed.add(changed);
        return () => {
            this.changed.delete(changed);
        };
    };

    /** Listen, from now on; the function returned stops it. */
    listen(): () => void {
        this.model.on(EVENTS, this.whole);
        this.model.on(MESSAGE, this.message);
        this.whole();
        if (!isOver(this.heard.events)) {
            this.model.send({ type: "events" });
        }
        return () => {
            this.model.off(EVENTS, this.whole);
            this.model.off(MESSAGE, this.message);
            clearTimeout(this.waiting);
            this.waiting = undefined;
        };
    }

    /** Tell it what a person did, which it answers. */
    tell(content: Readonly<Record<string, unknown>>): void {
        this.model.send(content);
        this.waiting ??= setTimeout(() => {
            this.waiting = undefined;
            this.set({ silent: true });
        }, ANSWER_MS);
    }

    private readonly whole = (): void => {
        const events = listOf(this.model.get("events"));
        if (events.length > this.heard.events.length) {
            this.set({ events });
        }
    };

    private readonly message = (content: unknown): void => {
        clearTimeout(this.waiting);
        this.waiting = undefined;
        this.set({ silent: false });
        const event = isObject(content) && content["type"] === "event" ? content["event"] : undefined;
        if (!isObject(event)) {
            return;
        }
        const { events } = this.heard;
        if (event["seq"] === events.length + 1) {
            this.set({ events: [...events, event] });
        } else if (typeof event["seq"] === "number" && event["seq"] > events.length) {
            this.model.send({ type: "events" }); // some were sent before this view listened
        }
    };

    private set(more: Partial<Heard>): void {
        if (more.silent === this.heard.silent) {
            return;
        }
        this.heard = { ...this.heard, ...more };
        for (const changed of this.changed) {
            changed();
        }
    }
}

/** The kernel behind ``model``, listened to while the view is shown. */
export function useKernel(model: WidgetModel): Heard & { readonly tell: Kernel["tell"] } {
    const kernel = useMemo(() => new Kernel(model), [model]);
    useEffect(() => kernel.listen(), [kernel]);
    const heard = useSyncExternalStore(kernel.subscribe, kernel.now);
    return useMemo(
        () => ({
            ...heard,
            tell: content => {
                kernel.tell(content);
            },
        }),
        [heard, kernel],
    );
}

/** Whether the last event is the run's end: there is no more to hear. */
function isOver(events: readonly unknown[]): boolean {
    const last = events.at(-1);
    return isObject(last) && last["event"] === "done";
}

function listOf(value: unknown): readonly unknown[] {
    return Array.isArray(value) ? value : [];
}

function isObject(value: unknown): value is Readonly<Record<string, unknown>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
