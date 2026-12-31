/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { keepStarted, startedBefore, STARTED_KEY } from "./memory";

/** Storage the browser refuses. */
const REFUSING = {
    getItem: () => {
        throw new Error("blocked");
    },
    setItem: () => {
        throw new Error("full");
    },
} as unknown as Storage;

beforeEach(() => {
    sessionStorage.clear();
});

test("the runs started are kept, the latest fifty", () => {
    const run = (n: number) => [`r${String(n)}`, { agent: "desk", stepped: n % 2 === 0 }] as const;
    keepStarted(new Map(Array.from({ length: 60 }, (_, n) => run(n))));
    const kept = startedBefore();
    expect(kept.size).toBe(50);
    expect(kept.get("r9")).toBeUndefined();
    expect(kept.get("r10")).toEqual({ agent: "desk", stepped: true });
    expect(kept.get("r59")).toEqual({ agent: "desk", stepped: false });
});

test("storage that refuses, is not there or holds something else keeps none", () => {
    keepStarted(new Map([["r1", { agent: "desk", stepped: true }]]), REFUSING);
    keepStarted(new Map(), null);
    expect(startedBefore(REFUSING).size).toBe(0);
    expect(startedBefore(null).size).toBe(0);
    sessionStorage.setItem(STARTED_KEY, "{}");
    expect(startedBefore().size).toBe(0);
});
