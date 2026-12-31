/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The editor's document as its host has it: changes told, one made outside taken in, and undo
 * and redo, the editor's own or the host's (`EditorHost.history`).
 */
import { useCallback, useEffect, useState, type ActionDispatch, type KeyboardEvent } from "react";

import type { JsonObject } from "../flow";
import type { EditorHost } from "./host";
import { letterOf, typing } from "./keys";
import { canRedo, canUndo, type EditorAction, type EditorState } from "./store";

type Dispatch = ActionDispatch<[EditorAction]>;

/** Tells ``onChange`` each document, and takes in another ``doc`` given later (see `EditorProps`). */
export function useDocument(
    state: EditorState,
    dispatch: Dispatch,
    doc: JsonObject,
    onChange: ((doc: JsonObject, typing: boolean) => void) | undefined,
): void {
    const [given, setGiven] = useState(doc);
    if (given !== doc) {
        setGiven(doc);
        dispatch({ type: "arrive", doc });
    }
    const current = state.doc;
    const isTyping = state.typing !== undefined;
    useEffect(() => {
        onChange?.(current, isTyping);
    }, [onChange, current, isTyping]);
}

/** Undo and redo, for the editor's buttons and keys. */
export interface History {
    readonly undo: () => void;
    readonly redo: () => void;
    /** Whether there is a step to take back; a host's history does not say, so it can always be asked. */
    readonly canUndo: boolean;
    readonly canRedo: boolean;
    /** Takes a key press that is undo's or redo's; whether it did. */
    readonly onKey: (event: KeyboardEvent) => boolean;
}

export function useHistory(state: EditorState, dispatch: Dispatch, host: EditorHost | undefined): History {
    const theirs = host?.history;
    const undo = useCallback(() => {
        if (theirs === undefined) {
            dispatch({ type: "undo" });
        } else {
            theirs.undo();
        }
    }, [theirs, dispatch]);
    const redo = useCallback(() => {
        if (theirs === undefined) {
            dispatch({ type: "redo" });
        } else {
            theirs.redo();
        }
    }, [theirs, dispatch]);
    const onKey = (event: KeyboardEvent): boolean => {
        if (theirs !== undefined && pressed(event) !== undefined) {
            event.stopPropagation(); // the page's own undo would take back a second step
        }
        const step = historyKey(event);
        if (step === undefined) {
            return false;
        }
        event.preventDefault();
        (step === "undo" ? undo : redo)();
        return true;
    };
    const ours = theirs === undefined;
    return { undo, redo, canUndo: !ours || canUndo(state), canRedo: !ours || canRedo(state), onKey };
}

/** The history step a key press asks for, unless a text field has it. */
export function historyKey(event: Press & Pick<KeyboardEvent, "target">): "undo" | "redo" | undefined {
    return typing(event.target) ? undefined : pressed(event);
}

type Press = Pick<KeyboardEvent, "key" | "code" | "ctrlKey" | "metaKey" | "shiftKey">;

/** The history step a key press is for, wherever it is made. */
function pressed(event: Press): "undo" | "redo" | undefined {
    if (!(event.ctrlKey || event.metaKey)) {
        return undefined;
    }
    const key = letterOf(event);
    if (key === "y" || (key === "z" && event.shiftKey)) {
        return "redo";
    }
    return key === "z" ? "undo" : undefined;
}
