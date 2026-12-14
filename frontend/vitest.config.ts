/**
 * SPDX-License-Identifier: Apache-2.0
 */
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vitest/config";

const library = fileURLToPath(new URL("./react/src/index.ts", import.meta.url));
/** The repository's root: tests read the Python side's example flows and fixtures from it. */
const repo = fileURLToPath(new URL("..", import.meta.url));

// One suite for the library and its hosts, held to the Python side's bar:
// every line and branch covered. A test may opt a line out only with a reason.
export default defineConfig({
    plugins: [react()],
    resolve: { alias: { "@waldiez/react": library } },
    // The Python side's example flows and schema are read, and nothing else outside this folder.
    server: {
        fs: {
            allow: [".", "../examples", "../tests/flows", "../tests/conformance", "../waldiez/flow/schema"],
        },
    },
    test: {
        environment: "happy-dom",
        // Each file in a context of its own, in a thread kept from file to file: half the time of new threads.
        pool: "vmThreads",
        globals: true,
        include: ["{react,site,panel,edit,widget}/src/**/*.test.{ts,tsx}"],
        setupFiles: ["./scripts/test-setup.ts"],
        restoreMocks: true,
        // Far above the slowest test: for one that never ends, not for a busy machine.
        testTimeout: 60_000,
        hookTimeout: 60_000,
        env: { WALDIEZ_REPO: repo },
        coverage: {
            provider: "v8",
            reporter: ["text", "lcov"],
            include: ["{react,site,panel,edit,widget}/src/**/*.{ts,tsx}"],
            exclude: ["**/*.test.{ts,tsx}", "**/*.gen.ts"],
            thresholds: { lines: 100, statements: 100, functions: 100, branches: 100 },
        },
    },
});
