/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * This machine's tool catalog, asked for once the page is up: the editor
 * offers its names and says what each needs. Listing it can take a while (it
 * connects to every named server), so the page does not wait on it, and one
 * that cannot be had leaves the editor as it is without one.
 */
import { readCatalog, type ToolCatalog } from "@waldiez/react";
import { useEffect, useState } from "react";

import type { Api } from "./api";

export function useTools(api: Api): ToolCatalog | undefined {
    const [catalog, setCatalog] = useState<ToolCatalog>();
    useEffect(() => {
        let wanted = true;
        api.tools().then(
            json => {
                if (wanted) {
                    setCatalog(readCatalog(json));
                }
            },
            () => undefined, // no catalog: names are typed, as without a host's
        );
        return () => {
            wanted = false;
        };
    }, [api]);
    return catalog;
}
