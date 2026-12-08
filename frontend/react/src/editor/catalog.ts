/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * A runner's tool catalog, as its host gives it (`waldiez/tools/catalog.py`):
 * the tools registered there and the MCP servers it names, each with what it
 * needs set, or why it cannot be used. The tool inspector offers its names and
 * says what it knows of the one named; without a catalog, it says nothing.
 */
import { createContext, use } from "react";

/** One setting an entry needs: any one of ``variables``, and whether one is set there. */
export interface CatalogNeed {
    readonly variables: readonly string[];
    readonly set: boolean;
}

/** A registered tool or a named server. */
export interface CatalogEntry {
    readonly name: string;
    readonly description?: string;
    /** The names of the tools a model is offered from it. */
    readonly tools: readonly string[];
    readonly needs: readonly CatalogNeed[];
    /** Why it cannot be used there, if it cannot. */
    readonly problem?: string;
}

export interface ToolCatalog {
    readonly tools: readonly CatalogEntry[];
    readonly servers: readonly CatalogEntry[];
    /** Why the runner's server file could not be read, if it could not. */
    readonly problem?: string;
}

/** The catalog in ``json`` (its `to_json`); undefined when it is not one. */
export function readCatalog(json: unknown): ToolCatalog | undefined {
    if (!isRecord(json) || !Array.isArray(json["tools"]) || !Array.isArray(json["servers"])) {
        return undefined;
    }
    return {
        tools: entries(json["tools"]),
        servers: entries(json["servers"]),
        ...words("problem", json["problem"]),
    };
}

const CatalogContext = createContext<ToolCatalog | undefined>(undefined);

/** Gives the fields inside it the host's catalog. */
export const CatalogAtFields = CatalogContext.Provider;

/** The host's catalog, if it gave one. */
export function useCatalog(): ToolCatalog | undefined {
    return use(CatalogContext);
}

function entries(list: readonly unknown[]): CatalogEntry[] {
    return list.flatMap(item => {
        if (!isRecord(item) || typeof item["name"] !== "string") {
            return [];
        }
        const tools = Array.isArray(item["tools"]) ? item["tools"].flatMap(nameOf) : [];
        const needs = Array.isArray(item["needs"]) ? item["needs"].flatMap(needOf) : [];
        return [
            {
                name: item["name"],
                tools,
                needs,
                ...words("description", item["description"]),
                ...words("problem", item["problem"]),
            },
        ];
    });
}

function nameOf(spec: unknown): string[] {
    return isRecord(spec) && typeof spec["name"] === "string" ? [spec["name"]] : [];
}

function needOf(need: unknown): CatalogNeed[] {
    if (!isRecord(need) || !Array.isArray(need["variables"])) {
        return [];
    }
    const variables = need["variables"].filter((v): v is string => typeof v === "string");
    return [{ variables, set: need["set"] === true }];
}

/** ``{ key: value }`` for text, else nothing (the catalog's null is "none"). */
function words<K extends string>(key: K, value: unknown): Partial<Record<K, string>> {
    return typeof value === "string" ? ({ [key]: value } as Partial<Record<K, string>>) : {};
}

function isRecord(value: unknown): value is Readonly<Record<string, unknown>> {
    return typeof value === "object" && value !== null && !Array.isArray(value);
}
