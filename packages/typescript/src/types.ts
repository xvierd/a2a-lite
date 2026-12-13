/**
 * Core types for A2A Lite TypeScript.
 *
 * These types extend and simplify the official @a2a-js/sdk types.
 */

// Re-export SDK types that we use directly (A2A v1.0)
export type {
  AgentCard,
  AgentInterface,
  AgentSkill,
  AgentCapabilities,
  Message,
  Part,
  Task as A2ATask,
  TaskStatus as A2ATaskStatus,
  TaskStatusUpdateEvent,
  TaskArtifactUpdateEvent,
  SecurityScheme,
  SecurityRequirement,
} from '@a2a-js/sdk';

export interface AgentConfig {
  name: string;
  description: string;
  version?: string;
  url?: string;
  auth?: AuthProvider;
  taskStore?: TaskStore | 'memory';
  /**
   * Explicit task store passed directly to the A2A protocol layer.
   * When provided, this store is used by the SDK's DefaultRequestHandler
   * instead of its internal InMemoryTaskStore.  Useful for persistence
   * across restarts (e.g. a Redis-backed store).
   */
  persistence?: import('./persistence.js').ProtocolPersistence;
  protocolPushStore?: import('@a2a-js/sdk/server').PushNotificationStore;
  protocolTaskStore?: import('@a2a-js/sdk/server').TaskStore;
  /**
   * Push notifier called after every skill completion.
   * Use `LogPushNotifier` in development or `WebhookPushNotifier` for production.
   */
  pushNotifier?: import('./push-notifications.js').PushNotifier;
  /** Existing skill that receives plain text in its message parameter. */
  freeTextSkill?: string;
  network?: import('./orchestration.js').AgentNetwork;
  corsOrigins?: string[];
  production?: boolean;
  profile?: 'learning' | 'authenticated' | 'durable';
  limits?: import('./runtime.js').RuntimeLimits;
  telemetry?: import('./runtime.js').TelemetryObserver;
  mcpServers?: string[]; // MCP server URLs
}

/**
 * Bind exactly one A2A part of each configured kind to a named skill parameter.
 * Files accept raw bytes or a URL. Data must be a JSON object.
 */
export interface SkillPartBindings {
  file?: string;
  data?: string;
}

type BoundPart<Key, Value> = Key extends string ? (string extends Key ? unknown : Record<Key, Value>) : unknown;

/** Infer explicitly injected arguments while leaving ordinary parameters unchanged. */
export type SkillPartHandler<
  Bindings extends SkillPartBindings,
  Mcp extends SkillConfig['mcp'] = undefined,
  Context extends SkillConfig['taskContext'] = undefined,
> = (
  params: Record<string, unknown> &
    BoundPart<Bindings['file'], import('./parts.js').FilePart> &
    BoundPart<Bindings['data'], import('./parts.js').DataPart> &
    BoundPart<Mcp extends true ? 'mcp' : Mcp, import('./mcp/index.js').MCPClient> &
    BoundPart<Context extends true ? 'task' : Context, import('./tasks.js').TaskContext>,
) => ReturnType<SkillHandler>;

export interface SkillConfig {
  name?: string;
  description?: string;
  tags?: string[];
  streaming?: boolean;
  /** Return an A2A Task even for a non-streaming skill. */
  task?: boolean;
  /** Opt in to explicit checkpoints; arbitrary skill code is never automatically replayed. */
  checkpoint?: boolean;
  taskContext?: boolean | string; // true or param name
  interaction?: boolean;
  mcp?: boolean | string; // true or param name
  /** Require the specified file/data parts and pass them as FilePart/DataPart instances. */
  parts?: SkillPartBindings;
}

export interface SkillDefinition {
  name: string;
  description: string;
  tags: string[];
  handler: SkillHandler;
  inputSchema: Record<string, unknown>;
  outputSchema: Record<string, unknown>;
  isStreaming: boolean;
  taskMode?: boolean;
  checkpoint?: boolean;
  needsTaskContext: boolean;
  needsInteraction: boolean;
  taskContextParam?: string; // Name of the parameter that receives TaskContext
  needsMcp: boolean; // Whether skill needs MCPClient injection
  mcpParam?: string; // Name of the parameter that receives MCPClient
  parts?: SkillPartBindings;
}

export type SkillHandler = (params: Record<string, unknown>) => Promise<unknown> | AsyncGenerator<unknown>;

// Auth types
export interface AuthRequest {
  headers: Record<string, string>;
  queryParams?: Record<string, string>;
}

export interface AuthResult {
  authenticated: boolean;
  /** Public access was allowed without verifying an identity (for example, NoAuth). */
  anonymous?: boolean;
  userId?: string;
  namespace?: string;
  /** Verified tenant membership. Omission permits only the default (empty) tenant. */
  authorizedTenants?: readonly string[] | ReadonlySet<string>;
  scopes?: Set<string>;
  error?: string;
}

export interface AuthProvider {
  authenticate(request: AuthRequest): Promise<AuthResult>;
  getScheme(): Record<string, unknown>;
}

// Task types
export type TaskState = 'submitted' | 'working' | 'input-required' | 'completed' | 'failed' | 'canceled';

export interface TaskStatus {
  state: TaskState;
  message?: string;
  progress?: number;
  timestamp: Date;
}

export interface Task {
  id: string;
  skill: string;
  params: Record<string, unknown>;
  status: TaskStatus;
  history: TaskStatus[];
  createdAt: Date;
  updatedAt: Date;
}

export interface TaskStore {
  create(skill: string, params: Record<string, unknown>): Task;
  get(id: string): Task | undefined;
  update(task: Task): void;
  delete(id: string): boolean;
  list(options?: { skill?: string; state?: TaskState }): Task[];
}

// Simplified Part types for a2a-lite
export interface LiteFilePart {
  type: 'file';
  name: string;
  mimeType: string;
  data?: Buffer;
  uri?: string;
}

export interface LiteDataPart {
  type: 'data';
  data: Record<string, unknown>;
  mimeType?: string;
}

export interface LiteTextPart {
  type: 'text';
  text: string;
}

export type LitePart = LiteTextPart | LiteFilePart | LiteDataPart;

export interface Artifact {
  name?: string;
  description?: string;
  parts: LitePart[];
  metadata?: Record<string, unknown>;
}

// Middleware types
export interface MiddlewareContext {
  skill: string;
  params: Record<string, unknown>;
  message: string;
  metadata: Record<string, unknown>;
}

export type MiddlewareNext = () => Promise<unknown>;
export type Middleware = (ctx: MiddlewareContext, next: MiddlewareNext) => Promise<unknown>;
