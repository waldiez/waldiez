/**
 * SPDX-License-Identifier: Apache-2.0
 */
/** The page's bar: the folder's flows to pick from, New, Save, and what last happened. */
import { useId, useState, type ReactElement } from "react";

import logo from "../../assets/logo.svg";
import type { FolderState } from "./api";
import type { Shown } from "./opening";

export function Title(): ReactElement {
    return (
        <h1>
            <img src={logo} alt="" />
            Waldiez canvas
        </h1>
    );
}

export interface BarProps {
    readonly folder: FolderState;
    readonly shown: Shown | undefined;
    readonly canSave: boolean;
    readonly status: string;
    readonly onOpen: (name: string) => void;
    readonly onNew: (called: string) => void;
    readonly onSave: () => void;
}

export function Bar({ folder, shown, canSave, status, onOpen, onNew, onSave }: BarProps): ReactElement {
    const fileId = useId();
    const [called, setCalled] = useState("");
    // The one open is there too when no file is: not written yet, or deleted since.
    const names =
        shown === undefined || folder.files.includes(shown.name)
            ? folder.files
            : [...folder.files, shown.name].sort();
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
