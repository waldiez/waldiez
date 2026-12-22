/**
 * SPDX-License-Identifier: Apache-2.0
 */
import js from "@eslint/js";
import eslintReact from "@eslint-react/eslint-plugin";
import headers from "eslint-plugin-headers";
import importPlugin from "eslint-plugin-import";
import jsxA11y from "eslint-plugin-jsx-a11y";
import eslintPluginPrettierRecommended from "eslint-plugin-prettier/recommended";
import reactHooks from "eslint-plugin-react-hooks";
import { defineConfig, globalIgnores } from "eslint/config";
import tseslint from "typescript-eslint";

// The license line alone, as in wactorz: the copyright is stated once, in NOTICE.md.
const spdxIdentifier = "Apache-2.0";

/**
 * The library's layers, lowest first. A layer imports only from the layers
 * before it, as the Python side does (format, then engine, then the agent):
 * `flow` is the format, `run` what a run says, `avatars` the drawing,
 * `canvas` the React components over all three, `running` a run from a host's page over
 * the canvas, and `editor` the editing over it.
 */
const layers = ["flow", "run", "avatars", "canvas", "running", "editor"];
const layerZones = layers.flatMap((layer, i) =>
    layers.slice(i + 1).map(above => ({
        target: `./react/src/${layer}`,
        from: `./react/src/${above}`,
        message: `${layer} is below ${above}: it may not import from it.`,
    })),
);

export default defineConfig(
    globalIgnores(["**/dist", "coverage", "**/docs", "node_modules"]),
    {
        files: ["**/*.{ts,tsx,mjs}"],
        extends: [
            js.configs.recommended,
            ...tseslint.configs.strictTypeChecked,
            ...tseslint.configs.stylisticTypeChecked,
            importPlugin.flatConfigs.typescript,
            eslintPluginPrettierRecommended,
        ],
        languageOptions: {
            parserOptions: {
                projectService: { allowDefaultProject: ["eslint.config.mjs"] },
                tsconfigRootDir: import.meta.dirname,
            },
        },
        settings: {
            "import/resolver": { typescript: { alwaysTryTypes: true, project: "./tsconfig.json" } },
        },
        plugins: { headers },
        rules: {
            "prettier/prettier": "error",
            "headers/header-format": [
                "error",
                { source: "string", content: `SPDX-License-Identifier: ${spdxIdentifier}` },
            ],
            "import/no-cycle": "error",
            "import/no-self-import": "error",
            "import/no-duplicates": "error",
            "import/first": "error",
            "import/no-restricted-paths": ["error", { zones: layerZones }],
            "@typescript-eslint/no-unused-vars": [
                "error",
                { args: "all", argsIgnorePattern: "^_", varsIgnorePattern: "^_", caughtErrors: "all" },
            ],
            "@typescript-eslint/consistent-type-imports": "error",
            "@typescript-eslint/consistent-type-exports": "error",
            "@typescript-eslint/explicit-module-boundary-types": "error",
            "@typescript-eslint/switch-exhaustiveness-check": "error",
            "@typescript-eslint/strict-boolean-expressions": [
                "error",
                { allowString: false, allowNumber: false, allowNullableObject: false },
            ],
            // Numbers are what an SVG path is made of; anything else in a template still needs a String().
            "@typescript-eslint/restrict-template-expressions": ["error", { allowNumber: true }],
            "@typescript-eslint/prefer-readonly": "error",
            "@typescript-eslint/no-shadow": "error",
            eqeqeq: ["error", "always"],
            "no-console": "error",
            "no-param-reassign": "error",
            curly: ["error", "all"],
            // A module past this is doing more than one job; split it. The Python side's
            // limit is the same (`make py-lines`).
            "max-lines": ["error", { max: 600 }],
            // A function's size, held to ruff's limits (C901, PLR0913, PLR0915), so both
            // sides of the repository mean the same by "too big".
            complexity: ["error", 10],
            "max-params": ["error", 5],
            "max-statements": ["error", 50],
            "max-depth": ["error", 4],
            "max-nested-callbacks": ["error", 4],
        },
    },
    {
        // The config files: the plugins they import ship no types.
        files: ["**/*.mjs"],
        extends: [tseslint.configs.disableTypeChecked],
    },
    {
        files: ["**/*.tsx"],
        extends: [
            eslintReact.configs["strict-type-checked"],
            reactHooks.configs.flat["recommended-latest"],
            jsxA11y.flatConfigs.strict,
        ],
    },
    {
        // The hosts reach the library through its public entry only, as an
        // embedder outside this repository would.
        files: ["site/**", "panel/**", "edit/**", "widget/**"],
        rules: {
            "no-restricted-imports": [
                "error",
                {
                    patterns: [
                        { group: ["@waldiez/react/*"], message: "Import from @waldiez/react itself." },
                        { group: ["**/react/src/**"], message: "Import from @waldiez/react." },
                    ],
                },
            ],
        },
    },
    {
        files: ["**/*.test.{ts,tsx}"],
        rules: {
            // A test's assertion helpers are often unbound methods.
            "@typescript-eslint/unbound-method": "off",
        },
    },
);
