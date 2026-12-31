/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What is typed in a JSON box and does not read as an object yet, so is not in
 * the document. It is kept by the place it is for: picking something else and
 * coming back finds it there, and a host can say that it is not saved.
 */
import { createContext, use, useCallback, useEffect, useMemo, useState } from "react";

import type { JsonObject, JsonValue } from "../flow";
import { getIn, type Path } from "./doc";

export interface Draft {
    readonly path: Path;
    readonly text: string;
    /** What the document held there, as the box shows it: another value there, and the draft is over. */
    readonly over: string;
    /** Whether the text says what the document holds, only written another way. */
    readonly read: boolean;
}

export type Drafts = Readonly<Record<string, Draft>>;

type Keep = (path: Path, draft: Omit<Draft, "path"> | undefined) => void;

/** The drafts of the editor a box is in; a box on its own keeps its own. */
export const DraftsAtFields = createContext<readonly [Drafts, Keep] | undefined>(undefined);

/** ``value`` as a JSON box shows it: indented, or nothing. */
export function shown(value: JsonValue | undefined): string {
    return value === undefined ? "" : JSON.stringify(value, null, 2);
}

function useKeeping(): readonly [Drafts, Keep] {
    const [drafts, setDrafts] = useState<Drafts>({});
    const keep = useCallback<Keep>((path, draft) => {
        setDrafts(before => {
            const { [JSON.stringify(path)]: _, ...others } = before;
            return draft === undefined ? others : { ...others, [JSON.stringify(path)]: { ...draft, path } };
        });
    }, []);
    return useMemo(() => [drafts, keep] as const, [drafts, keep]);
}

/** The draft at ``path``, and what keeps another one there. */
export function useDraft(path: Path): readonly [Draft | undefined, Keep] {
    const own = useKeeping();
    const [drafts, keep] = use(DraftsAtFields) ?? own;
    return [drafts[JSON.stringify(path)], keep];
}

/** An editor's drafts, for `DraftsAtFields`; ``onUnread`` is told whether any is of ``doc`` as it is and does not read. */
export function useDrafts(
    doc: JsonObject,
    onUnread: ((unread: boolean) => void) | undefined,
): readonly [Drafts, Keep] {
    const keeping = useKeeping();
    const unread = Object.values(keeping[0]).some(
        ({ path, over, read }) =>
            !read && getIn(doc, path.slice(0, -1)) !== undefined && shown(getIn(doc, path)) === over,
    );
    useEffect(() => {
        onUnread?.(unread);
    }, [unread, onUnread]);
    return keeping;
}
