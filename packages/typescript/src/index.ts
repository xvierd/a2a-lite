/**
 * A2A Lite - Build A2A agents in 8 lines.
 *
 * Wraps the official @a2a-js/sdk with a simple, intuitive API.
 *
 * Simple:
 *   import { Agent } from 'a2a-lite';
 *
 *   const agent = new Agent({ name: "Bot", description: "My bot" });
 *
 *   agent.skill("greet", async ({ name }) => {
 *     return `Hello, ${name}!`;
 *   });
 *
 *   agent.run();
 *
 * Test it:
 *   import { AgentTestClient } from 'a2a-lite';
 *   const client = new AgentTestClient(agent);
 *   const result = await client.call("greet", { name: "World" });
 *
 * With streaming:
 *   agent.skill("chat", { streaming: true }, async function* ({ message }) {
 *     for (const word of String(message).split(' ')) {
 *       yield word + ' ';
 *     }
 *   });
 *
 * With auth:
 *   import { APIKeyAuth } from 'a2a-lite';
 *   const agent = new Agent({
 *     name: "SecureBot",
 *     auth: new APIKeyAuth({ keys: ["secret"] }),
 *   });
 */

// Core
export { Agent } from './agent.js';
export { LiteAgentExecutor } from './executor.js';

// Testing
export { AgentTestClient, AsyncAgentTestClient, TestClientError, TestResult } from './testing.js';

// Types
export type {
  AgentConfig,
  SkillConfig,
  SkillPartBindings,
  SkillPartHandler,
  SkillDefinition,
  SkillHandler,
  AuthProvider,
  AuthRequest,
  AuthResult,
  TaskState,
  TaskStatus,
  Task,
  TaskStore,
  LiteTextPart,
  LiteFilePart,
  LiteDataPart,
  LitePart,
  Artifact as IArtifact,
  Middleware,
  MiddlewareContext,
  MiddlewareNext,
} from './types.js';

// Re-export SDK types for advanced usage
export type { AgentCard, AgentSkill, Message, Part } from './types.js';

// Auth (optional)
export { NoAuth, APIKeyAuth, BearerAuth, CompositeAuth, OAuth2Auth } from './auth.js';
export type { OAuth2Config } from './auth.js';

// Tasks (optional)
export { InMemoryTaskStore, TaskContext } from './tasks.js';

// MCP (optional)
export { MCPClient, MCPError, ToolNotFoundError } from './mcp/index.js';
export type { MCPToolResult, MCPToolDescriptor } from './mcp/index.js';

// Parts (optional)
export { FilePart, DataPart, Artifact, textPart, parsePart } from './parts.js';

// Utils (optional)
export { isZodSchema, zodToJsonSchema, extractZodSchemas } from './utils/index.js';

// Middleware (optional)
export {
  loggingMiddleware,
  rateLimitMiddleware,
  errorHandlingMiddleware,
  timingMiddleware,
  requestIdMiddleware,
  corsMiddleware,
} from './middleware/index.js';

// Errors
export {
  A2ALiteError,
  SkillNotFoundError,
  ParamValidationError,
  RemoteAgentError,
  AuthRequiredError,
} from './errors.js';

// Orchestration
export {
  AgentNetwork,
  callRemoteSkill,
  callRemoteSkillResult,
  callRemoteSkillWithHandle,
  streamRemoteSkill,
  streamRemoteSkillEvents,
  subscribeToTask,
  listRemoteTasks,
  TaskHandle,
  getRemoteTask,
  cancelRemoteTask,
  discoverAgent,
  setTaskPushNotification,
  getTaskPushNotification,
  deleteTaskPushNotification,
} from './orchestration.js';
export type { AgentCardInfo, RemoteStreamEvent, RemoteSkillResult, TaskListQuery } from './orchestration.js';
export type { RemoteCallOptions, CredentialProvider } from './remote-auth.js';

// Push notifications (optional)
export { PushNotifier, LogPushNotifier, WebhookPushNotifier, TaskPushRegistry } from './push-notifications.js';
export type { PushEvent, WebhookPushNotifierOptions } from './push-notifications.js';

// Router
export { Router } from './router.js';

// Agent Card signatures (experimental)
export { signAgentCard, verifyAgentCard, canonicalizeAgentCard } from './signatures.js';
export type {
  SignaturePrivateKey,
  SignatureProtectedHeader,
  SignatureUnprotectedHeader,
  SignatureKeyResolver,
  AgentCardSigner,
  AgentCardVerifier,
} from './signatures.js';

// LLM (optional — requires peer deps)
export { openaiSkill, anthropicSkill, ollamaSkill, bedrockSkill } from './llm.js';
export type { OpenAISkillConfig, AnthropicSkillConfig, OllamaSkillConfig, BedrockSkillConfig } from './llm.js';

export type { AgentRuntime, RuntimeLimits, RuntimeStats, TelemetryObserver } from './runtime.js';

export { createPostgresPersistence, migratePostgresRuntime } from './persistence.js';
export type { ProtocolPersistence, PostgresPersistenceOptions } from './persistence.js';

export type { DurableDeliveryOptions, DurableDelivery, DeliveryStatus } from './postgres-delivery.js';

export type { DistributedExecution, DistributedExecutionOptions, ExecutionLease } from './postgres-execution.js';
