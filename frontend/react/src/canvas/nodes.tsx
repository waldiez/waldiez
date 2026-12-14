/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * What each kind of node looks like. Each draws only what its data says: the
 * graph decides what a node is, the run how it is doing.
 *
 * An avatar is decoration: the participant's name and how it is doing are
 * written beside it, so the image carries no text of its own.
 */
import { Handle, Position, type Node, type NodeProps, type NodeTypes } from "@xyflow/react";
import { memo, type ReactElement } from "react";

import { avatarUrl, lookFor, type CharacterKind, type Mood } from "../avatars";
import type { BindingNode, ChooseNode, FrameNode, ParticipantNode, RouterNode, StopNode } from "./graph";
import { triggerLines } from "./binding";
import type { FrameLive } from "./live";
import { ending } from "./RunTimeline";

// Node data is a record to the canvas library, which an interface becomes by extending one.
export interface CardData extends Record<string, unknown> {
    readonly node: ParticipantNode;
    readonly mood: Mood;
    /** What it just said, while it is the one speaking. */
    readonly said?: string;
    /** The run is held before its turn. */
    readonly next?: boolean;
}
export interface FrameData extends Record<string, unknown> {
    readonly node: FrameNode;
    readonly live?: FrameLive;
}
export interface StopData extends Record<string, unknown> {
    readonly node: StopNode | RouterNode;
}
export interface ChooseData extends Record<string, unknown> {
    readonly node: ChooseNode;
}
export interface BindingData extends Record<string, unknown> {
    readonly node: BindingNode;
}

export type CardNode = Node<CardData, "participant">;
export type FrameBoxNode = Node<FrameData, "frame">;
export type StopPillNode = Node<StopData, "start" | "end" | "router">;
export type ChooseBoxNode = Node<ChooseData, "choose">;
export type BindingBoxNode = Node<BindingData, "trigger" | "publish">;
export type CanvasNode = CardNode | FrameBoxNode | StopPillNode | ChooseBoxNode | BindingBoxNode;

/** How each mood reads, beside the avatar that shows it. */
export const MOOD_WORDS: Readonly<Record<Mood, string>> = {
    idle: "",
    speaking: "speaking",
    thinking: "thinking",
    waiting: "waiting",
    failed: "failed",
};

/**
 * What a card says of a participant in a run: that it speaks next, in a held one, or its mood.
 * A person whose turn it is has been asked: the run waits on them.
 */
export function cardWords({ mood, next, node }: Pick<CardData, "mood" | "next" | "node">): string {
    if (next === true) {
        return "speaks next";
    }
    return mood === "thinking" && node.data.kind === "human" ? "asked" : MOOD_WORDS[mood];
}

/** What a frame says while the run is held at its start or its end. */
export const HELD_WORDS = { start: "starts next", end: "ends next" } as const;

/** A frame's handles: its sides for the sequence, its top for sub-conversations. */
export const FRAME_HANDLES = {
    left: "in-left",
    right: "out-right",
    topIn: "in-top",
    topOut: "out-top",
} as const;

function FrameEnds(): ReactElement {
    return (
        <>
            <Handle
                type="target"
                id={FRAME_HANDLES.left}
                position={Position.Left}
                isConnectable={false}
                className="wz-handle"
            />
            <Handle
                type="source"
                id={FRAME_HANDLES.right}
                position={Position.Right}
                isConnectable={false}
                className="wz-handle"
            />
            <Handle
                type="target"
                id={FRAME_HANDLES.topIn}
                position={Position.Top}
                isConnectable={false}
                className="wz-handle"
            />
            <Handle
                type="source"
                id={FRAME_HANDLES.topOut}
                position={Position.Top}
                isConnectable={false}
                className="wz-handle"
            />
        </>
    );
}

/** A card's top and bottom handles, for edges that go back along its row or skip a card. */
export const CARD_HANDLES = {
    topIn: "in-top",
    topOut: "out-top",
    bottomIn: "in-bottom",
    bottomOut: "out-bottom",
} as const;

/**
 * Edges join nodes here; nothing on a read-only canvas is joined by hand. An
 * edge that names no handle takes the first of its type: the sides.
 */
function Ends({ row = false }: { readonly row?: boolean }): ReactElement {
    return (
        <>
            <Handle type="target" position={Position.Left} isConnectable={false} className="wz-handle" />
            <Handle type="source" position={Position.Right} isConnectable={false} className="wz-handle" />
            {row ? (
                <>
                    <Handle
                        type="target"
                        id={CARD_HANDLES.topIn}
                        position={Position.Top}
                        isConnectable={false}
                        className="wz-handle wz-handle-in"
                    />
                    <Handle
                        type="source"
                        id={CARD_HANDLES.topOut}
                        position={Position.Top}
                        isConnectable={false}
                        className="wz-handle wz-handle-out"
                    />
                    <Handle
                        type="target"
                        id={CARD_HANDLES.bottomIn}
                        position={Position.Bottom}
                        isConnectable={false}
                        className="wz-handle wz-handle-in"
                    />
                    <Handle
                        type="source"
                        id={CARD_HANDLES.bottomOut}
                        position={Position.Bottom}
                        isConnectable={false}
                        className="wz-handle wz-handle-out"
                    />
                </>
            ) : null}
        </>
    );
}

function Card({ data }: NodeProps<CardNode>): ReactElement {
    const { node, mood, said, next } = data;
    const words = cardWords(data);
    const { data: participant } = node;
    const kind: CharacterKind = participant.kind;
    const character = {
        name: participant.name,
        kind,
        ...(node.avatar === undefined ? {} : { avatar: node.avatar }),
    };
    const { model } = node;
    return (
        <div className={`wz-card wz-kind-${kind}`} data-mood={mood} data-held={next === true}>
            <Ends row />
            {node.turn === undefined ? null : (
                <span className="wz-card-turn" title={`Takes turn ${String(node.turn)} in order`}>
                    {node.turn}
                </span>
            )}
            <img
                className="wz-avatar"
                src={avatarUrl(lookFor(character, mood))}
                alt=""
                width={64}
                height={64}
            />
            <div className="wz-card-body">
                <div className="wz-card-name" title={participant.name}>
                    {participant.name}
                </div>
                <div className="wz-chips">
                    <span className="wz-chip wz-chip-kind">{kind}</span>
                    {model === undefined ? null : <span className="wz-chip">{model}</span>}
                    {node.canFinish ? <span className="wz-chip wz-chip-finish">can finish</span> : null}
                </div>
                {node.facts.length === 0 ? null : (
                    <div className="wz-card-facts" title={node.facts.join("\n")}>
                        {node.facts.join(" · ")}
                    </div>
                )}
                {words === "" ? null : <div className="wz-mood">{words}</div>}
            </div>
            {said === undefined ? null : <p className="wz-said">{said}</p>}
        </div>
    );
}

/** Where a run stands in a conversation, beyond its turns: held, or ended and how. */
function Standing({ live }: { readonly live: FrameLive }): ReactElement {
    return (
        <>
            {live.held === undefined ? null : <span className="wz-frame-held">{HELD_WORDS[live.held]}</span>}
            {live.ended === undefined ? null : (
                <span className="wz-frame-ended" data-outcome={live.ended.outcome}>
                    {ending(live.ended.outcome, live.ended.reason).words}
                </span>
            )}
        </>
    );
}

function Frame({ data }: NodeProps<FrameBoxNode>): ReactElement {
    const { node, live } = data;
    return (
        <div
            className="wz-frame"
            data-current={live?.current === true}
            data-held={live?.held !== undefined}
            data-outcome={live?.ended?.outcome}
        >
            <FrameEnds />
            <div className="wz-frame-head">
                {node.step === undefined ? null : <span className="wz-step">{node.step}</span>}
                <span className="wz-frame-title">{node.title}</span>
                <span className="wz-frame-turns">
                    {live === undefined
                        ? `max ${String(node.maxTurns)} turns`
                        : `turn ${String(live.turns)} of ${String(node.maxTurns)}`}
                </span>
                {node.facts.map(fact => (
                    <span key={fact} className="wz-frame-fact">
                        {fact}
                    </span>
                ))}
                {live === undefined ? null : <Standing live={live} />}
            </div>
            <div className="wz-frame-foot">
                {node.chips.map(chip => (
                    <span key={chip} className="wz-chip">
                        {chip}
                    </span>
                ))}
            </div>
        </div>
    );
}

function Stop({ data }: NodeProps<StopPillNode>): ReactElement {
    const { node } = data;
    return (
        <div className={`wz-stop wz-stop-${node.type}`}>
            <Ends />
            {node.type === "router" ? null : node.type}
        </div>
    );
}

function Choose({ data }: NodeProps<ChooseBoxNode>): ReactElement {
    const { node } = data;
    return (
        <div className="wz-choose" title={node.prompt}>
            <Ends />
            <span className="wz-choose-label">choose</span>
            <span className="wz-choose-by">by {node.by}</span>
        </div>
    );
}

/** A run's fields, as the binding's nodes list them: "{alert, host, text}". */
function fieldsOf(fields: readonly string[]): string | undefined {
    return fields.length === 0 ? undefined : `{${fields.join(", ")}}`;
}

/** A binding node's heading: "subscribes", "scheduled" (a schedule and no topic), or "publishes". */
function headOf(node: BindingNode): string {
    if (node.type === "publish") {
        return "publishes";
    }
    return node.topics.length === 0 ? "scheduled" : "subscribes";
}

/**
 * The flow agent's binding to wactorz: what starts a run (its topics, its
 * schedule) and where its output is published, with the fields of each.
 */
function Binding({ data }: NodeProps<BindingBoxNode>): ReactElement {
    const { node } = data;
    const lines = node.type === "trigger" ? triggerLines(node) : [node.topic];
    const fields = fieldsOf(node.fields);
    const all = [...lines, ...(fields === undefined ? [] : [fields])].join("\n");
    return (
        <div className={`wz-binding wz-binding-${node.type}`} title={all}>
            {node.type === "trigger" ? (
                <Handle type="source" position={Position.Right} isConnectable={false} className="wz-handle" />
            ) : (
                <Handle type="target" position={Position.Left} isConnectable={false} className="wz-handle" />
            )}
            <span className="wz-binding-head">{headOf(node)}</span>
            {lines.map(line => (
                <span key={line} className="wz-binding-line">
                    {line}
                </span>
            ))}
            {fields === undefined ? null : <span className="wz-binding-fields">{fields}</span>}
        </div>
    );
}

/** The canvas's node kinds, by the `type` the graph gives them. */
export const NODE_TYPES: NodeTypes = {
    participant: memo(Card),
    frame: memo(Frame),
    start: memo(Stop),
    end: memo(Stop),
    router: memo(Stop),
    choose: memo(Choose),
    trigger: memo(Binding),
    publish: memo(Binding),
};
