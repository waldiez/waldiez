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
    RunView,
    useFileDrop,
    useRunning,
    type EditorHost,
    type Flow,
    type JsonObject,
} from "@waldiez/react";
import { useCallback, useEffect, useId, useRef, useState, type ReactElement } from "react";

import logo from "../../assets/logo.svg";
import { ANY_VERSION, ApiError, type Api, type FolderState } from "./api";
import { openDropped, openFile, openNew, said, type Opened } from "./opening";
import { Starting } from "./Starting";
import { useTools } from "./useTools";

/** Said when the run socket is gone. */
const LOST = "The connection to waldiez edit was lost: is it still running?";

export interface EditAppProps {
    readonly api: Api;
}

/** The flow on show, and how many openings there have been: each starts the editor afresh. */
type Shown = Opened & { readonly openings: number };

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
    // The version of the file a save goes over (null: a file not written yet), and whether one is under way.
    const overRef = useRef<string | null>(null);
    const savingRef = useRef(false);
    // A save refused: the file was changed outside the page since it was opened.
    const [changedOutside, setChangedOutside] = useState(false);

    const { clear } = running;
    const show = useCallback(
        (opened: Opened) => {
            clear(); // its runs are another flow's
            setTrial(undefined);
            const doc = "doc" in opened ? opened.doc : undefined;
            // What changes are measured from; a new flow untouched has none to lose (Save still writes it).
            savedRef.current = doc;
            currentRef.current = doc;
            overRef.current = "version" in opened ? opened.version : null;
            setDirty(false);
            setUnread(false);
            setStatus("");
            setChangedOutside(false);
            setShown(before => ({ ...opened, openings: (before?.openings ?? 0) + 1 }));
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

    const save = useCallback(
        async (over?: string) => {
            const doc = currentRef.current;
            // Ctrl+S with nothing to save (the folder still being read, no flow, a file that is not one), or again while saving.
            if (
                folder === undefined ||
                shown === undefined ||
                !("doc" in shown) ||
                doc === undefined ||
                savingRef.current
            ) {
                return;
            }
            savingRef.current = true;
            let version: string;
            try {
                version = await api.write(shown.name, fileText(doc), over ?? overRef.current);
            } catch (error: unknown) {
                const changed = error instanceof ApiError && error.changed;
                setStatus(changed ? "Not saved" : `Not saved: ${said(error)}`); // a change elsewhere: said below the bar
                setChangedOutside(changed);
                return;
            } finally {
                savingRef.current = false;
            }
            overRef.current = version;
            savedRef.current = doc;
            setDirty(currentRef.current !== doc);
            setStatus(`Saved ${shown.name}`);
            setChangedOutside(false);
            setShown({ ...shown, written: true, version });
            setFolder(withFile(folder, shown.name));
        },
        [api, folder, shown],
    );

    useSaveKey(save);
    const { unsaved, asksFirst } = useLeaveGuard(dirty, unread, running.state.going);
    useFilesOnReturn(api, setFolder);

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
            {changedOutside && shown !== undefined && (
                <ChangedOutside
                    name={shown.name}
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

function Title(): ReactElement {
    return (
        <h1>
            <img src={logo} alt="" />
            Waldiez canvas
        </h1>
    );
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

function ChangedOutside({
    name,
    onOverwrite,
    onReopen,
}: {
    readonly name: string;
    readonly onOverwrite: () => void;
    readonly onReopen: () => void;
}): ReactElement {
    return (
        <div className="wz-edit-leaving" role="alert">
            <span>{name} was changed outside this page since it was opened.</span>
            <button type="button" onClick={onOverwrite}>
                Save over it
            </button>
            <button type="button" onClick={onReopen}>
                Open it as it is now
            </button>
        </div>
    );
}

function Leaving({
    name,
    unsaved,
    going,
    onLeave,
    onStay,
}: {
    readonly name: string | undefined;
    readonly unsaved: boolean;
    /** Whether a run of it is going, which stops when it is left. */
    readonly going: boolean;
    readonly onLeave: () => void;
    readonly onStay: () => void;
}): ReactElement {
    return (
        <div className="wz-edit-leaving" role="alert">
            <span>
                {unsaved ? <>{name} has changes not saved.</> : null}
                {going ? " Its run is still going, and stops if you leave." : null}
            </span>
            <button type="button" onClick={onLeave}>
                {unsaved ? "Discard them" : "Stop the run"}
            </button>
            <button type="button" onClick={onStay}>
                {unsaved ? "Keep editing" : "Stay"}
            </button>
        </div>
    );
}

/** Why this machine's settings were not read, when they were not: the defaults judge instead. */
function PolicyNote({ problems }: { readonly problems: readonly string[] }): ReactElement | null {
    if (problems.length === 0) {
        return null;
    }
    const why = problems.join("; ");
    return (
        <p className="wz-edit-note">
            {`This machine's WALDIEZ_* settings cannot be read (${why}), so a flow runner's defaults judge the flow.`}
        </p>
    );
}

interface BarProps {
    readonly folder: FolderState;
    readonly shown: Shown | undefined;
    readonly canSave: boolean;
    readonly status: string;
    readonly onOpen: (name: string) => void;
    readonly onNew: (called: string) => void;
    readonly onSave: () => void;
}

function Bar({ folder, shown, canSave, status, onOpen, onNew, onSave }: BarProps): ReactElement {
    const fileId = useId();
    const [called, setCalled] = useState("");
    const names = shown === undefined || shown.written ? folder.files : [...folder.files, shown.name].sort();
    return (
        <header className="wz-edit-bar">
            <Title />
            <span className="wz-edit-folder" title="The folder waldiez edit opened">
                {folder.folder}/
            </span>
            <label htmlFor={fileId}>Flow</label>
            <select
                id={fileId}
                value={shown?.name ?? ""}
                disabled={names.length === 0}
                onChange={event => {
                    onOpen(event.target.value);
                }}
            >
                {/* A folder with flows always has one open: only an empty one shows none. */}
                {shown === undefined && (
                    <option value="" disabled>
                        none here yet
                    </option>
                )}
                {names.map(name => (
                    <option key={name} value={name}>
                        {shown?.name === name && !shown.written ? `${name} (not saved yet)` : name}
                    </option>
                ))}
            </select>
            <form
                className="wz-edit-new"
                onSubmit={event => {
                    event.preventDefault();
                    onNew(called);
                    setCalled("");
                }}
            >
                <input
                    aria-label="New flow's name"
                    placeholder="New flow's name"
                    value={called}
                    onChange={event => {
                        setCalled(event.target.value);
                    }}
                />
                <button type="submit" disabled={called.trim() === ""}>
                    New
                </button>
            </form>
            <button type="button" className="wz-edit-save" disabled={!canSave} onClick={onSave}>
                Save
            </button>
            <span className="wz-edit-status" role="status">
                {status}
            </span>
        </header>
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

/** ``state`` with ``name`` among its files, sorted, once. */
function withFile(state: FolderState, name: string): FolderState {
    return state.files.includes(name) ? state : { ...state, files: [...state.files, name].sort() };
}

/** Ctrl+S (Cmd+S) saves, wherever the focus is. */
function useSaveKey(save: () => Promise<void>): void {
    useEffect(() => {
        const pressed = (event: KeyboardEvent): void => {
            if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
                event.preventDefault();
                void save();
            }
        };
        window.addEventListener("keydown", pressed);
        return () => {
            window.removeEventListener("keydown", pressed);
        };
    }, [save]);
}

/** Coming back to the page reads the folder's files again: one made or deleted elsewhere shows. */
function useFilesOnReturn(
    api: Api,
    setFolder: (change: (folder: FolderState | undefined) => FolderState | undefined) => void,
): void {
    useEffect(() => {
        const returned = (): void => {
            api.state().then(
                state => {
                    setFolder(folder => (folder === undefined ? folder : { ...folder, files: state.files }));
                },
                () => undefined, // the next return asks again; a save says what is wrong
            );
        };
        window.addEventListener("focus", returned);
        return () => {
            window.removeEventListener("focus", returned);
        };
    }, [api, setFolder]);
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
