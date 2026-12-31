/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The page `waldiez edit` serves: the folder's flows, one open in the editor,
 * New, and Save (or Ctrl+S) back into the folder; an empty folder offers
 * examples to start from. A file dropped on the page
 * opens too, as a copy the folder has once saved. Leaving a flow with changes
 * not saved, or a run going (it would stop), for another or a new one, asks
 * first; so does closing the page.
 * A flow runner's refusals are judged by this machine's `WALDIEZ_*` settings.
 * Run runs the flow as the editor has it, here (`waldiez/edit/runs.py`), and
 * shows the run live in the editor's place until the reader goes back to it.
 * Export downloads the folder `waldiez export` makes of it, zipped.
 */
import {
    downloadExport,
    Editor,
    fileText,
    letterOf,
    RunView,
    useFileDrop,
    useRunning,
    type EditorHost,
    type Flow,
    type JsonObject,
} from "@waldiez/react";
import { useCallback, useEffect, useRef, useState, type ReactElement } from "react";

import { ANY_VERSION, ApiError, type Api, type FolderState } from "./api";
import { Bar, Title } from "./Bar";
import { ChangedOutside, Leaving, PolicyNote, type Outside } from "./Notes";
import { freeName, openDropped, openFile, openNew, said, type Opened, type Shown } from "./opening";
import { Starting } from "./Starting";
import { useTools } from "./useTools";

/** Said when the run socket is gone. */
const LOST =
    "The connection to waldiez edit was lost. If it was started again, open the address it printed:" +
    " Download keeps your changes.";

export interface EditAppProps {
    readonly api: Api;
}

/** The flow open to edit, as opened: its file, and the version a save goes over. New at each opening and save. */
interface Open {
    readonly name: string;
    /** Null: a file not written yet. */
    readonly over: string | null;
    readonly doc: JsonObject;
    readonly openings: number;
}

export function EditApp({ api }: EditAppProps): ReactElement {
    const [folder, setFolder] = useState<FolderState>();
    const [failure, setFailure] = useState<string>();
    const [shown, setShown] = useState<Shown>();
    const [dirty, setDirty] = useState(false);
    // Text typed in the editor that does not read yet, so is not in the flow, nor saved with it.
    const [unread, setUnread] = useState(false);
    const [status, setStatus] = useState("");
    // What to do once the reader agrees to leave changes not saved.
    const [leaving, setLeaving] = useState<{ readonly then: () => void }>();
    // The flow being run, as the editor had it when Run was pressed.
    const [trial, setTrial] = useState<{ readonly doc: JsonObject; readonly flow: Flow }>();
    const running = useRunning(api.runs, LOST);
    const catalog = useTools(api);
    const savedRef = useRef<JsonObject>(undefined);
    const currentRef = useRef<JsonObject>(undefined);
    const openRef = useRef<Open>(undefined);
    const openingsRef = useRef(0);
    // Whether a save is under way, and one more was asked for meanwhile.
    const savingRef = useRef(false);
    const againRef = useRef(false);
    // The open flow's file was changed or deleted outside the page since it was opened.
    const [outside, setOutside] = useState<Outside>();

    const setFiles = useCallback((change: (files: readonly string[]) => readonly string[]) => {
        setFolder(before => (before === undefined ? before : { ...before, files: change(before.files) }));
    }, []);

    const { clear } = running;
    const show = useCallback(
        (opened: Opened) => {
            clear(); // its runs are another flow's
            setTrial(undefined);
            const doc = "doc" in opened ? opened.doc : undefined;
            // What changes are measured from; a new flow untouched has none to lose (Save still writes it).
            savedRef.current = doc;
            currentRef.current = doc;
            const openings = (openingsRef.current += 1);
            openRef.current =
                doc === undefined
                    ? undefined
                    : { name: opened.name, over: "version" in opened ? opened.version : null, doc, openings };
            setDirty(false);
            setUnread(false);
            setStatus("");
            setOutside(undefined);
            setShown({ ...opened, openings });
        },
        [clear],
    );

    useEffect(() => {
        // An answer that comes after the page has let go of it (React's strict mode asks twice) is dropped.
        let wanted = true;
        api.state().then(
            async state => {
                const first = state.opened ?? state.files[0];
                const opened = first === undefined ? undefined : await openFile(api, state.files, first);
                if (!wanted) {
                    return;
                }
                setFolder(state);
                if (opened !== undefined) {
                    show(opened);
                }
            },
            (error: unknown) => {
                if (wanted) {
                    setFailure(said(error));
                }
            },
        );
        return () => {
            wanted = false;
        };
    }, [api, show]);

    const onChange = useCallback((doc: JsonObject) => {
        if (doc !== currentRef.current) {
            setStatus("");
        }
        currentRef.current = doc;
        setDirty(doc !== savedRef.current);
    }, []);

    const saveOnce = useCallback(
        async (open: Open, doc: JsonObject, over: string | undefined) => {
            const left = (): boolean => openRef.current !== open; // for another flow, while it was saved
            let written: Written;
            try {
                written = await write(api, open, fileText(doc), over);
            } catch (error: unknown) {
                const changed = error instanceof ApiError && error.why === "changed";
                const became = changed ? await whatHappened(api, open.name) : undefined;
                if (left()) {
                    setStatus(`${open.name} was not saved: ${said(error)}`);
                } else {
                    setOutside(became);
                    setStatus(
                        changed
                            ? "Not saved" // why is said below the bar
                            : `Not saved (Download keeps your changes): ${said(error)}`,
                    );
                }
                return;
            }
            setFiles(files => withFile(files, written.name));
            if (left()) {
                return;
            }
            openRef.current = { ...open, ...written };
            savedRef.current = doc;
            const newer = currentRef.current !== doc;
            setDirty(newer);
            setStatus(newer ? "" : savedAs(open.name, written.name));
            setOutside(undefined);
            setShown({
                name: written.name,
                written: true,
                version: written.over,
                doc: open.doc,
                openings: open.openings,
            });
        },
        [api, setFiles],
    );
    const save = useCallback(
        async (over?: string) => {
            if (savingRef.current) {
                againRef.current = true;
                return;
            }
            savingRef.current = true;
            let version = over;
            do {
                const [open, doc] = [openRef.current, currentRef.current];
                // Ctrl+S with nothing to save: the folder still being read, no flow, or a file that is not one.
                if (open !== undefined && doc !== undefined) {
                    await saveOnce(open, doc, version);
                }
                version = undefined;
                // Asked for again meanwhile, and there is more to save than was.
            } while (
                taken(againRef) &&
                (openRef.current?.over === null || currentRef.current !== savedRef.current)
            );
            savingRef.current = false;
        },
        [saveOnce],
    );

    useSaveKey(save);
    const { unsaved, asksFirst } = useLeaveGuard(dirty, unread, running.state.going);
    const asksRef = useRef(asksFirst);
    useEffect(() => {
        asksRef.current = asksFirst;
    }, [asksFirst]);

    // The open flow's file, read again: it may be another than was opened.
    const reread = useCallback(
        (open: Open, now: Opened) => {
            if ("version" in now && now.version === open.over) {
                setOutside(undefined);
            } else if (asksRef.current) {
                setOutside("changed");
            } else if ("version" in now) {
                // Nothing to lose: the editor takes it as a step, which can be undone.
                openRef.current = { ...open, over: now.version, doc: now.doc };
                savedRef.current = now.doc;
                currentRef.current = now.doc;
                setOutside(undefined);
                setStatus(`${now.name} was changed outside this page: this is how it is now`);
                setShown({ ...now, openings: open.openings });
            } else {
                show(now);
            }
        },
        [show],
    );
    // Back on the page, with the folder's files as they are now.
    const returned = useCallback(
        async (files: readonly string[]) => {
            setFiles(() => files);
            const open = openRef.current;
            if (open === undefined || savingRef.current) {
                return; // a save says itself what it finds
            }
            const there = files.includes(open.name);
            if (open.over !== null && there) {
                const now = await openFile(api, files, open.name);
                // Not once it was saved, or another opened, while it was read.
                if (!saving(savingRef) && openRef.current === open) {
                    reread(open, now);
                }
            } else if (open.over !== null) {
                setOutside("deleted");
            } else if (there) {
                const { doc, openings } = open;
                const name = freeName(files, open.name);
                openRef.current = { ...open, name };
                setShown({ name, written: false, doc, openings });
            }
        },
        [api, reread, setFiles],
    );
    useFilesOnReturn(api, returned);

    const guarded = (then: () => void): void => {
        if (asksFirst) {
            setLeaving({ then });
        } else {
            then();
        }
    };

    const dragging = useFileDrop(file => {
        if (folder !== undefined) {
            void openDropped(api, folder.files, file).then(opened => {
                if (typeof opened === "string") {
                    setStatus(opened); // what is open stays
                } else {
                    guarded(() => {
                        show(opened);
                    });
                }
            });
        }
    });

    if (failure !== undefined) {
        return <Page message={`The folder cannot be read: ${failure}`} />;
    }
    if (folder === undefined) {
        return <Page message="Reading the folder…" />;
    }
    const host: EditorHost = {
        ...(folder.policy === null ? {} : { policy: folder.policy }),
        ...(catalog === undefined ? {} : { catalog }),
        onRun: (doc, flow) => {
            setTrial({ doc, flow });
        },
        onExport: doc => {
            setStatus("Exporting…");
            api.exported(doc).then(
                answer => {
                    setStatus(downloadExport(answer));
                },
                (error: unknown) => {
                    setStatus(`Not exported: ${said(error)}`);
                },
            );
        },
    };
    return (
        <main className="wz-edit" data-color-mode="system" data-dragging={dragging}>
            <Bar
                folder={folder}
                shown={shown}
                canSave={savable(shown, dirty)}
                status={statusOf(status, dirty, unread)}
                onOpen={name => {
                    guarded(() => {
                        void openFile(api, folder.files, name).then(show);
                    });
                }}
                onNew={called => {
                    guarded(() => {
                        show(openNew(folder.files, called));
                    });
                }}
                onSave={() => void save()}
            />
            {outside !== undefined && shown !== undefined && (
                <ChangedOutside
                    name={shown.name}
                    outside={outside}
                    onOverwrite={() => void save(ANY_VERSION)}
                    onReopen={() => {
                        void openFile(api, folder.files, shown.name).then(show);
                    }}
                />
            )}
            {leaving !== undefined && (
                <Leaving
                    name={shown?.name}
                    unsaved={unsaved}
                    going={running.state.going}
                    onLeave={() => {
                        setLeaving(undefined);
                        leaving.then();
                    }}
                    onStay={() => {
                        setLeaving(undefined);
                    }}
                />
            )}
            <PolicyNote problems={folder.policy_problems} />
            {trial === undefined ? null : (
                <RunView
                    flow={trial.flow}
                    state={running.state}
                    onStart={(input, where, step) => {
                        running.start(trial.doc, input, where, step);
                    }}
                    stepping={running.stepping}
                    onAnswer={running.answer}
                    onStop={running.stop}
                    onBack={() => {
                        setTrial(undefined);
                    }}
                />
            )}
            <div className="wz-edit-stage" hidden={trial !== undefined}>
                <Stage shown={shown} host={host} onOpen={show} onChange={onChange} onUnread={setUnread} />
            </div>
        </main>
    );
}

/** What the bar says: what last happened, until the next change; else whether there are changes to save. */
function statusOf(status: string, dirty: boolean, unread: boolean): string {
    const now = status !== "" ? status : dirty ? "Changes not saved" : "";
    return unread ? [now, "JSON typed that does not read is not saved"].filter(Boolean).join(" · ") : now;
}

/** Whether there is something to save: changes, or a flow not written yet. */
function savable(shown: Shown | undefined, dirty: boolean): boolean {
    return shown !== undefined && "doc" in shown && (dirty || !shown.written);
}

/** The page with nothing to edit yet: only what is happening, or what went wrong. */
function Page({ message }: { readonly message: string }): ReactElement {
    return (
        <main className="wz-edit" data-color-mode="system">
            <header className="wz-edit-bar">
                <Title />
            </header>
            <p className="wz-edit-empty">{message}</p>
        </main>
    );
}

function Stage({
    shown,
    host,
    onOpen,
    onChange,
    onUnread,
}: {
    readonly shown: Shown | undefined;
    readonly host: EditorHost;
    readonly onOpen: (opened: Opened) => void;
    readonly onChange: (doc: JsonObject) => void;
    readonly onUnread: (unread: boolean) => void;
}): ReactElement {
    if (shown === undefined) {
        return (
            <Starting
                onExample={({ file, doc }) => {
                    onOpen({ name: file, written: false, doc });
                }}
            />
        );
    }
    if (!("doc" in shown)) {
        return <p className="wz-edit-empty">{shown.problem}</p>;
    }
    return (
        <Editor key={shown.openings} doc={shown.doc} host={host} onChange={onChange} onUnread={onUnread} />
    );
}

/** ``files`` with ``name`` among them, sorted, once. */
function withFile(files: readonly string[], name: string): readonly string[] {
    return files.includes(name) ? files : [...files, name].sort();
}

/** A save made: the file, which may be another than was asked for, and its version. */
interface Written {
    readonly name: string;
    readonly over: string;
}

/** Whether a save is under way now: it may have begun since this was last asked. */
function saving(flag: { readonly current: boolean }): boolean {
    return flag.current;
}

/** Writes ``text`` as the flow ``open``; a new one whose name another file took since, under the next free one. */
async function write(api: Api, open: Open, text: string, over: string | undefined): Promise<Written> {
    try {
        return { name: open.name, over: await api.write(open.name, text, over ?? open.over) };
    } catch (error: unknown) {
        if (!(error instanceof ApiError) || error.why !== "taken") {
            throw error;
        }
    }
    const { files } = await api.state();
    const name = freeName([...files, open.name], open.name);
    return { name, over: await api.write(name, text, null) };
}

function savedAs(asked: string, name: string): string {
    return name === asked
        ? `Saved ${name}`
        : `Saved ${name}: another ${asked} was made in the folder meanwhile`;
}

/** What became of the file ``name``, which a save found to be another than was opened. */
async function whatHappened(api: Api, name: string): Promise<Outside> {
    try {
        return (await api.state()).files.includes(name) ? "changed" : "deleted";
    } catch {
        return "changed";
    }
}

/** Whether ``flag`` was up; it is down after. */
function taken(flag: { current: boolean }): boolean {
    const was = flag.current;
    flag.current = false;
    return was;
}

/** Has the field being typed in take what leaving it does (an id follows its name), and goes back to it. */
function leaveField(): void {
    const held = document.activeElement;
    if (held instanceof HTMLElement && held !== document.body) {
        held.blur();
        held.focus();
    }
}

/** Ctrl+S (Cmd+S) saves, wherever the focus is. */
function useSaveKey(save: () => Promise<void>): void {
    useEffect(() => {
        const pressed = (event: KeyboardEvent): void => {
            if ((event.ctrlKey || event.metaKey) && letterOf(event) === "s") {
                event.preventDefault();
                leaveField();
                // Once the page has drawn what leaving the field changed, and told of it.
                void Promise.resolve().then(() => save());
            }
        };
        window.addEventListener("keydown", pressed);
        return () => {
            window.removeEventListener("keydown", pressed);
        };
    }, [save]);
}

/** Coming back to the page reads the folder's files again, for ``returned``. */
function useFilesOnReturn(api: Api, returned: (files: readonly string[]) => Promise<void>): void {
    useEffect(() => {
        const onFocus = (): void => {
            api.state().then(
                state => returned(state.files),
                () => undefined, // the next return asks again; a save says what is wrong
            );
        };
        window.addEventListener("focus", onFocus);
        return () => {
            window.removeEventListener("focus", onFocus);
        };
    }, [api, returned]);
}

/** While there are changes not saved, or a run is going (it would stop), closing or reloading asks first. */
function useLeaveGuard(
    dirty: boolean,
    unread: boolean,
    going: boolean,
): { readonly unsaved: boolean; readonly asksFirst: boolean } {
    const unsaved = dirty || unread;
    const asksFirst = unsaved || going;
    useEffect(() => {
        if (!asksFirst) {
            return undefined;
        }
        const leaving = (event: BeforeUnloadEvent): void => {
            event.preventDefault();
        };
        window.addEventListener("beforeunload", leaving);
        return () => {
            window.removeEventListener("beforeunload", leaving);
        };
    }, [asksFirst]);
    return { unsaved, asksFirst };
}
