/**
 * SPDX-License-Identifier: Apache-2.0
 */
import { cleanup, configure } from "@testing-library/react";
import { format } from "node:util";
import { afterEach, beforeEach, expect, vi } from "vitest";

// How long a `findBy` or `waitFor` looks for what is never drawn: a busy machine draws late.
configure({ asyncUtilTimeout: 20_000 });

// What React and the libraries warn of fails the test it came from, as a warning does the Python tests.
const warned: string[] = [];
beforeEach(() => {
    for (const level of ["error", "warn"] as const) {
        vi.spyOn(console, level).mockImplementation((...said: unknown[]) => {
            warned.push(format(...said));
        });
    }
});

afterEach(() => {
    cleanup();
    expect(warned.splice(0)).toEqual([]);
});
