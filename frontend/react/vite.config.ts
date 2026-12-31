/**
 * SPDX-License-Identifier: Apache-2.0
 */
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

import pkg from "./package.json" with { type: "json" };

/** What an embedder brings: the library's dependencies are theirs to resolve, not bundled. */
const external = [...Object.keys(pkg.peerDependencies), ...Object.keys(pkg.dependencies)];

export default defineConfig({
    plugins: [react()],
    build: {
        lib: {
            entry: fileURLToPath(new URL("./src/index.ts", import.meta.url)),
            formats: ["es"],
            fileName: () => "waldiez.js",
        },
        rolldownOptions: {
            // A stylesheet read as text is the library's own, bundled in, so embedders need no loader for it.
            external: (id: string) =>
                !id.endsWith("?inline") && external.some(name => id === name || id.startsWith(`${name}/`)),
        },
        sourcemap: true,
        // What it holds of others' code, whose licences ask for their notices beside it.
        license: { fileName: "licenses.txt" },
        emptyOutDir: true,
    },
});
