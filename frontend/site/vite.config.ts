/**
 * SPDX-License-Identifier: Apache-2.0
 */
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

import { onLog } from "../scripts/build.ts";

// The library from its source, as the tests read it: one compile, and the page
// always draws what the library is now.
const library = fileURLToPath(new URL("../react/src/index.ts", import.meta.url));

export default defineConfig({
    plugins: [react()],
    resolve: { alias: { "@waldiez/react": library } },
    // The example flows and the flow schema are read from the repository, and nothing else outside it.
    server: {
        fs: { allow: [".", "../react", "../node_modules", "../../tests/flows", "../../waldiez/flow/schema"] },
    },
    // Relative addresses, so the page works wherever it is served from (docs.waldiez.io/canvas/).
    base: "./",
    build: {
        outDir: "dist",
        emptyOutDir: true,
        sourcemap: true,
        // What it holds of others' code, whose licences ask for their notices beside it.
        license: { fileName: "licenses.txt" },
        rolldownOptions: {
            onLog,
            // The libraries in chunks of their own, apart from the page's code: each within
            // the size Vite warns past, and the same file from one deploy to the next while
            // they do not change, so a browser keeps them.
            output: {
                codeSplitting: {
                    groups: [
                        { name: "react", test: /[\\/]node_modules[\\/](react|react-dom|scheduler)[\\/]/ },
                        {
                            name: "canvas",
                            test: /[\\/]node_modules[\\/](@xyflow|d3-[^\\/]+|classcat|zustand)[\\/]/,
                        },
                    ],
                },
            },
        },
    },
});
