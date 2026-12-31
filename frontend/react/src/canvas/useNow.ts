/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { useEffect, useState } from "react";

/** How often what is timed is renewed, in milliseconds. */
export const TICK_MS = 1000;

/** The time now, renewed every `TICK_MS` while ``ticking``. */
export function useNow(ticking: boolean): number {
    const [now, setNow] = useState(() => Date.now());
    useEffect(() => {
        if (!ticking) {
            return undefined;
        }
        const timer = setInterval(() => {
            setNow(Date.now());
        }, TICK_MS);
        return () => {
            clearInterval(timer);
        };
    }, [ticking]);
    return now;
}
