/**
 * SPDX-License-Identifier: Apache-2.0
 */
/**
 * The flow format, schema 1: a `.waldiez` file as TypeScript types.
 *
 * They mirror the JSON Schema the Python loader checks against
 * (`waldiez/flow/schema/flow-1.json`) and the pydantic models beside it. A file
 * is only treated as a `Flow` once it has passed that schema (`parseFlow`), and
 * `types.test.ts` compares the keys declared here with the schema's, so the
 * two cannot drift apart unnoticed.
 *
 * Keys starting with `x-` are allowed by the format on most objects and are
 * not typed: they belong to whoever wrote them.
 */

/** Any JSON value. */
export type JsonValue = null | boolean | number | string | readonly JsonValue[] | JsonObject;
/** A JSON object. */
export interface JsonObject {
    readonly [key: string]: JsonValue;
}

/** The id of a model, tool, participant, conversation or transition. */
export type Id = string;

// ── models and tools ─────────────────────────────────────────────────────────

/** Where a model comes from. Keys and endpoints come from wactorz's environment. */
export type Provider = "system" | "anthropic" | "openai" | "gemini" | "nim" | "ollama";

/** A model a participant talks to. `system` is whatever wactorz runs on. */
export interface Model {
    readonly provider: Provider;
    readonly model?: string;
    readonly params?: ModelParams;
}

/** What a call to a model is asked to use. */
export interface ModelParams {
    readonly temperature?: number;
    readonly max_tokens?: number;
}

/** A tool registered with waldiez under `name` (entry-point group `waldiez.tools`). */
export interface RegisteredTool {
    readonly kind: "registered";
    readonly name: string;
    readonly description?: string;
}

/** A function by `module:function` reference. Export only. */
export interface ModuleTool {
    readonly kind: "module";
    readonly ref: string;
    readonly description?: string;
    readonly requires?: readonly string[];
}

/** Tools from an MCP server: by `url`, by registered `server` name, or started by `command`. */
export interface McpTool {
    readonly kind: "mcp";
    readonly description?: string;
    readonly url?: string;
    readonly server?: string;
    readonly command?: readonly string[];
    readonly env?: readonly string[];
    readonly include?: readonly string[];
}

export type Tool = RegisteredTool | ModuleTool | McpTool;

// ── participants ─────────────────────────────────────────────────────────────

/** Which participants this one may hand the turn to, and whether it may finish. */
export interface Handoffs {
    readonly to?: readonly Id[];
    readonly finish?: boolean;
}

/** A model with a prompt, tools and optionally a structured reply. */
export interface LlmParticipant {
    readonly kind: "llm";
    readonly name: string;
    readonly description?: string;
    readonly prompt: string | readonly string[];
    readonly model?: Id;
    readonly tools?: readonly Id[];
    readonly response_schema?: JsonObject;
    readonly handoffs?: Handoffs;
    readonly writes?: string;
}

/** A person, asked through the operator (the dashboard or the CLI). */
export interface HumanParticipant {
    readonly kind: "human";
    readonly name: string;
    readonly description?: string;
    readonly via?: "operator";
    readonly prompt?: string;
    readonly options?: readonly string[];
    readonly timeout_s?: number;
    readonly handoffs?: Handoffs;
    readonly writes?: string;
}

/** A deterministic step: a tool called with templated arguments, no model. */
export interface FunctionParticipant {
    readonly kind: "function";
    readonly name: string;
    readonly description?: string;
    readonly tool: Id;
    readonly args?: JsonObject;
    readonly writes?: string;
}

/** An existing wactorz actor, reached with `ask`. */
export interface AgentParticipant {
    readonly kind: "agent";
    readonly name: string;
    readonly description?: string;
    readonly actor: string;
    readonly timeout_s?: number;
    readonly writes?: string;
}

export type Participant = LlmParticipant | HumanParticipant | FunctionParticipant | AgentParticipant;
export type ParticipantKind = Participant["kind"];

// ── routing: conditions ──────────────────────────────────────────────────────

/** Always holds. */
export interface Always {
    readonly kind: "always";
}
/** The turn that just ended was this participant's. */
export interface From {
    readonly kind: "from";
    readonly participant: Id;
}
/** The turn that just ended called this tool. */
export interface ToolCalled {
    readonly kind: "tool_called";
    readonly tool: Id;
}
/** The value at this dotted path in the conversation's context equals `value`. */
export interface ContextEquals {
    readonly kind: "context_equals";
    readonly key: string;
    readonly value: JsonValue;
}
/** The turn that just ended says this text, anywhere in it. */
export interface TextContains {
    readonly kind: "text_contains";
    readonly text: string;
    readonly case_sensitive?: boolean;
}
/**
 * The turn that just ended says only this text: the whitespace and punctuation
 * around both are left out ("Bye!" is "bye"; "I can't find the exit" is not "exit").
 */
export interface TextEquals {
    readonly kind: "text_equals";
    readonly text: string;
    readonly case_sensitive?: boolean;
}
/** Every (`all`) or some (`any`) of the conditions hold. */
export interface AllAny {
    readonly kind: "all" | "any";
    readonly of: readonly Condition[];
}
/** The condition does not hold. */
export interface Not {
    readonly kind: "not";
    readonly condition: Condition;
}

export type Condition = Always | From | ToolCalled | ContextEquals | TextContains | TextEquals | AllAny | Not;

// ── routing: targets ─────────────────────────────────────────────────────────

/** This participant speaks next. */
export interface ToParticipant {
    readonly kind: "participant";
    readonly participant: Id;
}
/** The next in turn order, the same speaker again, or the conversation's first speaker. */
export interface Relative {
    readonly kind: "round_robin" | "stay" | "initiator";
}
/** How a conversation ended: a `failure` stops an `agent.then` sequence. */
export type Outcome = "success" | "failure";
/** The conversation ends. */
export interface Terminate {
    readonly kind: "terminate";
    readonly reason?: string;
    readonly outcome?: Outcome;
}
/** Who picks the next speaker: a model, a coordinator participant, or chance. */
export type ChooseBy = { readonly model: Id } | { readonly participant: Id } | { readonly random: true };
/** Someone or something picks the next speaker among `among`. */
export interface Choose {
    readonly kind: "choose";
    readonly among: readonly Id[];
    readonly by: ChooseBy;
    readonly prompt?: string;
}
/** Run another conversation as a sub-conversation, then continue. */
export interface ToConversation {
    readonly kind: "conversation";
    readonly conversation: Id;
    readonly message?: string;
    readonly return_to?: Target;
    readonly writes?: string;
}

export type Target = ToParticipant | Relative | Terminate | Choose | ToConversation;

/** When `when` holds after a turn, `set` is applied and `then` decides who speaks. */
export interface Transition {
    readonly id: Id;
    readonly when: Condition;
    readonly then: Target;
    readonly priority?: number;
    readonly set?: JsonObject;
}

/** Transitions by priority, then the default target. */
export interface Routing {
    readonly transitions?: readonly Transition[];
    readonly default?: Target;
}

// ── conversations ────────────────────────────────────────────────────────────

/** Who speaks first, to what message. */
export interface Start {
    readonly speaker: Id;
    readonly message: string;
}

/** How a summary result is made. */
export interface Summary {
    readonly model?: Id;
    readonly prompt?: string;
}

/** What a conversation yields: the last turn, a participant's last turn, or a summary. */
export interface Result {
    readonly from: "last" | "participant" | "summary";
    readonly participant?: Id;
    readonly summary?: Summary;
}

/** Participants taking turns under routing rules, until something ends it. */
export interface Conversation {
    readonly name?: string;
    readonly description?: string;
    readonly participants: readonly Id[];
    readonly start: Start;
    readonly routing?: Routing;
    readonly max_turns?: number;
    /** How it ends when it has taken its most turns; absent, a success. */
    readonly max_turns_outcome?: "success" | "failure";
    readonly timeout_s?: number;
    readonly context?: JsonObject;
    readonly result?: Result;
}

// ── the wactorz binding ──────────────────────────────────────────────────────

/** A wactorz avatar: a ready-made `kind` and/or parts. Decoration only. */
export type Avatar = Readonly<Record<string, string | number>>;

/** What the flow agent needs from the machine it runs on. */
export interface Requires {
    readonly packages?: readonly string[];
    readonly ram_mb?: number;
}

/** A day of the week, as wactorz names it. */
export type Day = "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "sun";

/** A run every `seconds`, at most a year (31536000). */
export interface IntervalSchedule {
    readonly type: "interval";
    readonly seconds: number;
}

/** A run every day at `at` (`HH:MM`). */
export interface DailySchedule {
    readonly type: "daily";
    readonly at: string;
    readonly tz?: string;
}

/** A run at `at` (`HH:MM`) on each of `days`. */
export interface WeeklySchedule {
    readonly type: "weekly";
    readonly at: string;
    readonly days: readonly Day[];
    readonly tz?: string;
}

/** One run, at the ISO 8601 moment `at`. */
export interface OnceSchedule {
    readonly type: "once";
    readonly at: string;
    readonly tz?: string;
}

/** A run at each time a cron expression names. Export only. */
export interface CronSchedule {
    readonly type: "cron";
    readonly expr: string;
    readonly tz?: string;
}

/**
 * When the flow agent runs by itself: wactorz's schedule, tagged by `type`
 * (not `kind`, as the format's other tagged objects are). `tz` is an IANA zone.
 */
export type Schedule = IntervalSchedule | DailySchedule | WeeklySchedule | OnceSchedule | CronSchedule;

/** How the flow runs as one wactorz agent. */
export interface Agent {
    readonly name: string;
    readonly description?: string;
    readonly subscribes?: string | readonly string[];
    readonly publishes?: string;
    readonly schedule?: Schedule;
    readonly schedule_input?: JsonObject;
    readonly input_schema?: JsonObject;
    readonly output_schema?: JsonObject;
    readonly concurrency?: number;
    readonly max_run_turns?: number;
    readonly requires?: Requires;
    readonly entry: Id;
    readonly then?: readonly Id[];
    readonly output?: JsonObject;
    readonly avatar?: Avatar;
}

// ── editor data ──────────────────────────────────────────────────────────────

/** Where the canvas was looking. */
export interface Viewport {
    readonly x?: number;
    readonly y?: number;
    readonly zoom?: number;
}

/** A position on the canvas: a frame's own, or a node's inside its frame. */
export interface Point {
    readonly x: number;
    readonly y: number;
}

/**
 * Where a conversation's frame is, and each node inside it, relative to the
 * frame: a participant by its id, the others as `@start`, `@end`, `@router`
 * and `@choose:<where>` (no id has an `@`).
 */
export interface FramePlacement {
    readonly x?: number;
    readonly y?: number;
    readonly nodes?: Readonly<Record<string, Point>>;
}

/** How a participant looks, in every frame it is drawn in. */
export interface ParticipantLook {
    readonly avatar?: Avatar;
    readonly color?: string;
}

/**
 * Editor-only data. `build()` ignores it. A placement that is missing, or
 * names what is not there, falls back to the automatic layout.
 */
export interface Ui {
    readonly viewport?: Viewport;
    readonly conversations?: Readonly<Record<Id, FramePlacement>>;
    readonly participants?: Readonly<Record<Id, ParticipantLook>>;
}

// ── the file ─────────────────────────────────────────────────────────────────

/** Which engine a flow asks for; native wactorz when unset. */
export type Engine = "wactorz" | "ag2" | "langgraph";

/** A `.waldiez` file, schema 1. */
export interface Flow {
    readonly schema: 1;
    readonly version?: string;
    readonly id: Id;
    readonly name: string;
    readonly description?: string;
    readonly tags?: readonly string[];
    readonly createdAt?: string;
    readonly updatedAt?: string;
    readonly engine?: Engine;
    readonly models?: Readonly<Record<Id, Model>>;
    readonly tools?: Readonly<Record<Id, Tool>>;
    readonly participants: Readonly<Record<Id, Participant>>;
    readonly conversations: Readonly<Record<Id, Conversation>>;
    readonly agent: Agent;
    readonly ui?: Ui;
}
