/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What the view uses of an anywidget model (anywidget's "AFM"): the synced
 * traits `waldiez/widget.py` sets, their changes, and messages back to the
 * kernel. Read as unknown: what comes is checked, not trusted.
 */
import { useCallback, useSyncExternalStore } from "react";

export interface WidgetModel {
    get(name: string): unknown;
    on(event: string, callback: (...told: unknown[]) => void): void;
    off(event: string, callback: (...told: unknown[]) => void): void;
    send(content: Readonly<Record<string, unknown>>): void;
}

/**
 * A synced trait's value, kept current as the kernel changes it. Read through
 * React's external store, so a change that lands between the first render and
 * the subscription is not lost: a run can tell several at once and then wait.
 */
export function useTrait(model: WidgetModel, name: string): unknown {
    const subscribe = useCallback(
        (changed: () => void) => {
            model.on(`change:${name}`, changed);
            return () => {
                model.off(`change:${name}`, changed);
            };
        },
        [model, name],
    );
    return useSyncExternalStore(subscribe, () => model.get(name));
}
