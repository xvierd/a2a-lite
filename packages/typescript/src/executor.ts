/**
 * LiteAgentExecutor - Wraps skill handlers into the A2A SDK's AgentExecutor interface.
 *
 * This is the bridge between a2a-lite's simple skill registration and the
 * official @a2a-js/sdk's execution model.
 */

import { AgentEvent, type AgentExecutor, type RequestContext, type ExecutionEventBus } from '@a2a-js/sdk/server';
import { Part, Role, TaskState, type Message, type Task } from '@a2a-js/sdk';
import { v4 as uuidv4 } from 'uuid';
import type {
  SkillDefinition,
  MiddlewareContext,
  Middleware,
  AuthProvider,
  TaskStore,
  Task as LiteTask,
  TaskStatus,
} from './types.js';
import { TaskContext, recordTaskStatus } from './tasks.js';
import { Artifact, DataPart, FilePart, TextPart, bindSkillParts } from './parts.js';
import { CANCEL_OBSERVER, type DistributedExecution, type ExecutionLease } from './postgres-execution.js';
import { MCPClient } from './mcp/index.js';
import { A2ALiteError, SkillNotFoundError } from './errors.js';

/** Tracks per-execution task state so error handling follows the v1.0 event rules. */
interface ExecutionState {
  taskStarted: boolean;
  taskId: string;
  contextId: string;
  /** The state ending this invocation. Input-required still allows a new invocation. */
  finalState?: TaskStatus['state'];
  controller: AbortController;
  localTask?: LiteTask;
  lease?: ExecutionLease;
  requestContext: RequestContext;
  events: number;
  outputBytes: number;
}

function endsTurn(state: TaskStatus['state']): boolean {
  return state !== 'submitted' && state !== 'working';
}

function isRichResult(result: unknown): result is Artifact | FilePart | DataPart | TextPart {
  return (
    result instanceof Artifact || result instanceof FilePart || result instanceof DataPart || result instanceof TextPart
  );
}

export class LiteAgentExecutor implements AgentExecutor {
  private freeTextSkill?: string;
  private skills: Map<string, SkillDefinition>;
  private errorHandler?: (error: Error) => Promise<unknown>;
  private middlewares: Middleware[];
  private onCompleteHooks: Array<(skill: string, result: unknown) => Promise<void> | void>;
  private authProvider?: AuthProvider;
  private taskStore?: TaskStore;
  private mcpServers: string[];
  private mcpClient?: MCPClient;
  private executions = new Map<ExecutionEventBus, ExecutionState>();
  private activeHandlers = 0;
  private executionTimeoutMs: number;
  private maxExecutions: number;
  private maxTaskHistory: number;
  private executionCoordinator?: DistributedExecution;
  private maxEvents: number;
  private maxOutputBytes: number;
  private waitForTerminal?: (id: string, context: RequestContext) => Promise<void>;

  constructor(options: {
    skills: Map<string, SkillDefinition>;
    freeTextSkill?: string;
    errorHandler?: (error: Error) => Promise<unknown>;
    middlewares?: Middleware[];
    onCompleteHooks?: Array<(skill: string, result: unknown) => Promise<void> | void>;
    authProvider?: AuthProvider;
    taskStore?: TaskStore;
    mcpServers?: string[];
    executionTimeoutMs?: number;
    maxExecutions?: number;
    maxTaskHistory?: number;
    executionCoordinator?: DistributedExecution;
    maxEventsPerExecution?: number;
    maxOutputBytes?: number;
    waitForTerminal?: (id: string, context: RequestContext) => Promise<void>;
  }) {
    this.maxEvents = options.maxEventsPerExecution ?? 4096;
    this.maxOutputBytes = options.maxOutputBytes ?? 1048576;
    this.waitForTerminal = options.waitForTerminal;
    this.executionCoordinator = options.executionCoordinator;
    this.executionTimeoutMs = options.executionTimeoutMs ?? 60000;
    this.maxExecutions = options.maxExecutions ?? 128;
    this.maxTaskHistory = options.maxTaskHistory ?? 256;
    this.skills = options.skills;
    this.freeTextSkill = options.freeTextSkill;
    this.errorHandler = options.errorHandler;
    this.middlewares = options.middlewares ?? [];
    this.onCompleteHooks = options.onCompleteHooks ?? [];
    this.authProvider = options.authProvider;
    this.taskStore = options.taskStore;
    this.mcpServers = options.mcpServers ?? [];

    // Create MCP client if servers are configured
    if (this.mcpServers.length > 0) {
      this.mcpClient = new MCPClient(this.mcpServers);
    }
  }

  /**
   * Execute a skill based on the incoming request.
   * This is called by the SDK's request handler.
   *
   * A2A v1.0 event rules: the FIRST event published must be a task or a
   * message. Non-streaming skills publish a single message; streaming skills
   * publish the task first, then status updates per chunk, then completion.
   */
  async execute(requestContext: RequestContext, eventBus: ExecutionEventBus): Promise<void> {
    const execState: ExecutionState = {
      taskStarted: false,
      taskId: requestContext.taskId,
      contextId: requestContext.contextId,
      controller: new AbortController(),
      requestContext,
      events: 0,
      outputBytes: 0,
    };
    this.executions.set(eventBus, execState);

    try {
      // Extract message and parts from request
      const { text, parts } = this.extractMessageAndParts(requestContext);

      // Parse skill call
      const { skill: skillName, params } =
        !text && parts.length ? { skill: null, params: {} } : this.parseMessage(text);

      // Build middleware context
      const ctx: MiddlewareContext = {
        skill: skillName ?? '',
        params,
        message: text,
        metadata: { parts, eventBus, contextId: requestContext.contextId, requestContext },
      };

      // Define final handler
      const finalHandler = async (): Promise<unknown> => {
        return await this.executeSkill(skillName, params, eventBus, parts, execState);
      };

      // Execute through middleware chain
      let handler = finalHandler;
      for (let i = this.middlewares.length - 1; i >= 0; i--) {
        const middleware = this.middlewares[i];
        const next = handler;
        handler = async () => middleware(ctx, next);
      }

      if (this.activeHandlers >= this.maxExecutions) throw new Error('Agent execution capacity unavailable');
      this.activeHandlers++;
      const pending = Promise.resolve()
        .then(handler)
        .finally(() => {
          this.activeHandlers--;
        });
      const signal = execState.controller.signal;
      let onAbort!: () => void;
      const aborted = new Promise<never>((_resolve, reject) => {
        onAbort = () => reject(signal.reason);
        signal.addEventListener('abort', onAbort, { once: true });
      });
      const timer = setTimeout(
        () => execState.controller.abort(new Error('Task execution deadline exceeded')),
        this.executionTimeoutMs,
      );
      timer.unref();
      let result: unknown;
      try {
        result = await Promise.race([pending, aborted]);
      } finally {
        clearTimeout(timer);
        signal.removeEventListener('abort', onAbort);
      }

      if (!execState.taskStarted) {
        // Even a skill with no return value owes the caller one Message.
        const message = this.buildAgentMessage(this.resultParts(execState, result ?? null), requestContext.contextId);
        if (result instanceof Artifact) message.metadata = result.metadata;
        eventBus.publish(AgentEvent.message(message));
      }

      if (!execState.taskStarted || execState.finalState === 'completed') {
        for (const hook of this.onCompleteHooks) {
          try {
            await hook(skillName ?? '', result);
          } catch (hookError) {
            console.warn(`Completion hook error for skill '${skillName ?? ''}':`, hookError);
          }
        }
      }

      eventBus.finished();
    } catch (error) {
      if (execState.finalState === undefined) await this.handleError(error as Error, eventBus, execState);
    } finally {
      this.executions.delete(eventBus);
      if (!execState.taskStarted) await execState.lease?.release();
    }
  }

  /**
   * Build an A2A v1.0 agent message.
   */
  private buildAgentMessage(parts: Part[], contextId: string, taskId = ''): Message {
    return {
      messageId: uuidv4(),
      contextId,
      taskId,
      role: Role.ROLE_AGENT,
      parts,
      metadata: undefined,
      extensions: [],
      referenceTaskIds: [],
    };
  }

  private resultParts(state: ExecutionState, result: unknown): Part[] {
    if (result instanceof Artifact) {
      const wire = result.toA2A();
      if (!wire.parts.length) throw new Error('An artifact requires at least one part.');
      this.checkBudget(state, JSON.stringify(wire));
      return wire.parts.map((part) => Part.fromJSON(part));
    }
    if (result instanceof FilePart || result instanceof DataPart) {
      const wire = result.toA2A();
      this.checkBudget(state, JSON.stringify(wire));
      return [Part.fromJSON(wire)];
    }
    if (result instanceof TextPart) result = result.text;
    const text =
      typeof result === 'object' ? JSON.stringify(result, null, state.taskStarted ? undefined : 2) : String(result);
    this.checkBudget(state, text);
    return [this.textPart(text)];
  }

  private publishArtifact(bus: ExecutionEventBus, state: ExecutionState, result: unknown): void {
    const artifact = result instanceof Artifact ? result : undefined;
    bus.publish(
      AgentEvent.artifactUpdate({
        taskId: state.taskId,
        contextId: state.contextId,
        artifact: {
          artifactId: uuidv4(),
          name: artifact?.name ?? 'result',
          description: artifact?.description ?? '',
          metadata: artifact?.metadata,
          parts: this.resultParts(state, result),
          extensions: [],
        },
        append: false,
        lastChunk: true,
        metadata: undefined,
      }),
    );
  }

  /**
   * Build an A2A v1.0 text part.
   */
  private textPart(text: string): Part {
    return {
      content: { $case: 'text', value: text },
      metadata: undefined,
      filename: '',
      mediaType: '',
    };
  }

  /**
   * Execute a skill with the given parameters.
   */
  private async executeSkill(
    skillName: string | null,
    params: Record<string, unknown>,
    eventBus: ExecutionEventBus,
    parts: Part[],
    execState: ExecutionState,
  ): Promise<unknown> {
    // Default to first skill only if there's exactly one
    if (!skillName) {
      if (this.skills.size === 0) {
        throw new SkillNotFoundError('', []);
      }
      if (this.skills.size === 1) {
        skillName = this.skills.keys().next().value!;
      } else {
        throw new SkillNotFoundError('', Array.from(this.skills.keys()));
      }
    }

    const skillDef = this.skills.get(skillName);
    if (!skillDef) {
      throw new SkillNotFoundError(skillName, Array.from(this.skills.keys()));
    }

    const { requestContext } = execState;
    bindSkillParts(skillDef, params, parts);
    if (skillDef.taskMode || skillDef.isStreaming || skillDef.needsTaskContext) {
      if (this.executionCoordinator) {
        execState.lease = await this.executionCoordinator.acquire(execState.taskId, execState.requestContext.context);
        execState.requestContext.context.state.set(CANCEL_OBSERVER, () => {
          const reason = new Error('Task canceled');
          reason.name = 'TaskCanceledError';
          if (execState.finalState === undefined && execState.taskStarted) {
            this.publishStatus(eventBus, execState, 'canceled');
            eventBus.finished();
          }
          execState.controller.abort(reason);
        });
        execState.lease.signal.addEventListener(
          'abort',
          () => {
            const reason = execState.lease!.signal.reason;
            if (
              reason instanceof Error &&
              reason.name === 'TaskCanceledError' &&
              execState.taskStarted &&
              execState.finalState === undefined
            ) {
              this.publishStatus(eventBus, execState, 'canceled');
              eventBus.finished();
            }
            execState.controller.abort(reason);
          },
          { once: true },
        );
      }

      const submitted = {
        state: TaskState.TASK_STATE_SUBMITTED,
        message: undefined,
        timestamp: new Date().toISOString(),
      };
      // A resumed INPUT_REQUIRED snapshot must not release the newly acquired lease.
      const task: Task = requestContext.task
        ? { ...requestContext.task, status: submitted }
        : {
            id: execState.taskId,
            contextId: execState.contextId,
            status: submitted,
            artifacts: [],
            history: requestContext.userMessage ? [requestContext.userMessage] : [],
            metadata: undefined,
          };
      eventBus.publish(AgentEvent.task(task));
      execState.taskStarted = true;
      const now = new Date();
      const localTask: LiteTask = {
        id: task.id,
        skill: skillName,
        params: { ...params },
        status: { state: 'submitted', timestamp: now },
        history: [],
        createdAt: now,
        updatedAt: now,
      };
      execState.localTask = localTask;
      this.taskStore?.update(localTask);
      if (skillDef.needsTaskContext) {
        const taskContext = new TaskContext(
          localTask,
          execState.controller.signal,
          this.maxTaskHistory,
          skillDef.checkpoint ? execState.lease : undefined,
        );
        taskContext.onStatusChange((status) => {
          this.taskStore?.update(localTask);
          // Finish only after handler result/error, so artifacts precede terminal events.
          if (!endsTurn(status.state)) {
            this.publishStatus(eventBus, execState, status.state, status.message, status.progress);
          }
        });
        params[skillDef.taskContextParam ?? 'task'] = taskContext;
      }
    }
    if (skillDef.needsMcp) {
      this.mcpClient ??= new MCPClient(this.mcpServers);
      params[skillDef.mcpParam ?? 'mcp'] = this.mcpClient;
    }

    let result: unknown = null;
    if (skillDef.isStreaming) {
      this.publishStatus(eventBus, execState, 'working');
      for await (const chunk of skillDef.handler(params) as AsyncGenerator<unknown>) {
        execState.controller.signal.throwIfAborted();
        if (execState.localTask && endsTurn(execState.localTask.status.state)) break;
        if (isRichResult(chunk)) this.publishArtifact(eventBus, execState, chunk);
        else this.publishStatus(eventBus, execState, 'working', String(chunk));
      }
    } else {
      result = await skillDef.handler(params);
    }
    execState.controller.signal.throwIfAborted();
    if (execState.taskStarted) {
      const hasResult = !skillDef.isStreaming && result !== undefined;
      if (hasResult) this.publishArtifact(eventBus, execState, result);
      const status = execState.localTask?.status;
      // The artifact carries the result. Status messages carry explicit questions
      // or errors, never a second copy of the successful return value.
      if (status && endsTurn(status.state)) {
        this.publishStatus(
          eventBus,
          execState,
          status.state,
          hasResult && status.state === 'completed' ? undefined : status.message,
          status.progress,
        );
      } else {
        this.publishStatus(eventBus, execState, 'completed');
      }
    }
    return result;
  }

  private checkBudget(state: ExecutionState, text: string): void {
    state.events++;
    state.outputBytes += Buffer.byteLength(text, 'utf8');
    if (state.events > this.maxEvents || state.outputBytes > this.maxOutputBytes)
      throw new Error('Task output limit exceeded');
  }

  private protocolState(state: TaskStatus['state']): TaskState {
    return {
      submitted: TaskState.TASK_STATE_SUBMITTED,
      working: TaskState.TASK_STATE_WORKING,
      'input-required': TaskState.TASK_STATE_INPUT_REQUIRED,
      completed: TaskState.TASK_STATE_COMPLETED,
      failed: TaskState.TASK_STATE_FAILED,
      canceled: TaskState.TASK_STATE_CANCELED,
    }[state];
  }

  private publishStatus(
    bus: ExecutionEventBus,
    state: ExecutionState,
    status: TaskStatus['state'],
    text?: string,
    progress?: number,
  ): void {
    if (state.finalState !== undefined) return;
    if (status !== 'canceled' || text !== undefined) this.checkBudget(state, text ?? '');
    this.emitStatus(bus, state, status, text, progress);
  }

  private emitStatus(
    bus: ExecutionEventBus,
    state: ExecutionState,
    status: TaskStatus['state'],
    text?: string,
    progress?: number,
  ): void {
    if (endsTurn(status)) {
      const task = state.localTask;
      // A generator may end, throw, or be canceled without a TaskContext
      // update. Keep its optional Lite store aligned with the protocol.
      if (task && task.status.state !== status && this.skills.get(task.skill)?.isStreaming) {
        recordTaskStatus(task, { state: status, message: text, progress, timestamp: new Date() }, this.maxTaskHistory);
        this.taskStore?.update(task);
      }
      state.finalState = status;
    }
    bus.publish(
      AgentEvent.statusUpdate({
        taskId: state.taskId,
        contextId: state.contextId,
        status: {
          state: this.protocolState(status),
          message:
            text !== undefined
              ? this.buildAgentMessage([this.textPart(text)], state.contextId, state.taskId)
              : undefined,
          timestamp: new Date().toISOString(),
        },
        metadata: progress === undefined ? undefined : { progress },
      }),
    );
  }

  /**
   * Parse message to extract skill name and params.
   */
  private parseMessage(message: string): { skill: string | null; params: Record<string, unknown> } {
    try {
      const data = JSON.parse(message);
      if (typeof data === 'object' && data !== null && 'skill' in data) {
        return { skill: data.skill, params: data.params ?? {} };
      }
    } catch {
      // Not JSON
    }
    return { skill: (message && this.freeTextSkill) || null, params: { message } };
  }

  /**
   * Extract message text and any file/data parts from request context.
   * A2A v1.0 parts carry their content in a oneof: `content.$case`.
   */
  private extractMessageAndParts(context: RequestContext): {
    text: string;
    parts: Part[];
  } {
    let text = '';
    const parts: Part[] = [];

    const message = context.userMessage;
    if (message?.parts) {
      for (const part of message.parts) {
        const content = part.content;
        if (content?.$case === 'text') {
          text = content.value;
        } else if (content?.$case === 'raw' || content?.$case === 'url' || content?.$case === 'data') {
          parts.push(part);
        }
      }
    }

    return { text, parts };
  }

  /**
   * Handle execution errors.
   *
   * If a task was already started (streaming skill), the error is published
   * as a failed status update; otherwise as a single message (the first —
   * and only — event).
   */
  private async handleError(error: Error, eventBus: ExecutionEventBus, execState: ExecutionState): Promise<void> {
    let errorResult: unknown;

    if (error instanceof A2ALiteError) {
      errorResult = error.toResponse();
    } else if (this.errorHandler) {
      try {
        errorResult = await this.errorHandler(error);
      } catch (handlerError) {
        errorResult = {
          error: error.message,
          handlerError: (handlerError as Error).message,
          type: error.name,
        };
      }
    } else {
      errorResult = {
        error: error.message,
        type: error.name,
      };
    }

    const errorText = JSON.stringify(errorResult);

    if (execState.finalState !== undefined) return;
    if (execState.taskStarted) {
      // The failure event must still fit when the output budget caused the error.
      this.emitStatus(eventBus, execState, 'failed', errorText);
    } else {
      eventBus.publish(AgentEvent.message(this.buildAgentMessage([this.textPart(errorText)], execState.contextId)));
    }
    eventBus.finished();
  }

  /**
   * Handle cancellation requests.
   *
   * Abort the skill and publish one cancellation status for the SDK to persist.
   */
  async cancelTask(taskId: string, eventBus: ExecutionEventBus): Promise<void> {
    const state = this.executions.get(eventBus);
    if (!state || state.taskId !== taskId || state.finalState !== undefined) return;
    state.controller.abort(new Error('Task canceled'));
    this.publishStatus(eventBus, state, 'canceled');
    eventBus.finished();
  }

  async closeMcp(): Promise<void> {
    await this.mcpClient?.close();
  }

  async close(): Promise<void> {
    try {
      const pending = [...this.executions.entries()];
      for (const [bus, state] of pending) await this.cancelTask(state.taskId, bus);
      await Promise.all(
        pending
          .filter(([, state]) => state.taskStarted && state.finalState !== 'input-required')
          .map(([, state]) => this.waitForTerminal?.(state.taskId, state.requestContext)),
      );
    } finally {
      await this.closeMcp();
    }
  }
}
