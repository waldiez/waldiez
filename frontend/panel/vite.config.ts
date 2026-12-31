/**
 * SPDX-License-Identifier: Apache-2.0
 */
import react from "@vitejs/plugin-react";
import { fileURLToPath } from "node:url";
import { defineConfig } from "vite";

import { onLog } from "../scripts/build.ts";

const library = fileURLToPath(new URL("../react/src/index.ts", import.meta.url));
/** The tab's script goes into the Python package, which ships it (`waldiez/ext`). */
const out = fileURLToPath(new URL("../../waldiez/ext", import.meta.url));

export default defineConfig({
    plugins: [react()],
    resolve: { alias: { "@waldiez/react": library } },
    // A library build bundles the environment check out only when told which environment it is.
    define: { "process.env.NODE_ENV": JSON.stringify("production") },
    build: {
        lib: {
            entry: fileURLToPath(new URL("./src/index.tsx", import.meta.url)),
            formats: ["es"],
            fileName: () => "panel.js",
        },
        outDir: out,
        // The folder is the Python package's: only the script is replaced.
        emptyOutDir: false,
        sourcemap: false,
        // What the script holds of others' code, whose licences ask for their notices beside it.
        license: { fileName: "panel.licenses.txt" },
        // A library build is left readable unless told; this one is a page's script, so all of it is minified.
        minify: true,
        rolldownOptions: { output: { minify: true }, onLog },
    },
});
