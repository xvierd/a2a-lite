# Migrating A2A Lite (A2A Protocol v1.0)

## 1.4.0 → 1.4.1

Python and TypeScript HTTP agents and routers now listen on `127.0.0.1` by default. This includes TypeScript's managed `Agent.start()` and the Python `a2a-lite serve` command. The Python gRPC entry points `build_grpc_server()` and `run_grpc()` also use loopback, on port 50051.

If other machines need to connect, choose a network bind address explicitly and configure authentication for each reachable agent. In Python, pass `host=` to the server entry point. In TypeScript, pass `{ host }` to `start()` or `run()`. For an existing Python Docker deployment, pass `--host 0.0.0.0` to `a2a-lite serve` inside the container. To limit the published port to the Docker host, use `127.0.0.1:8787:8787` in Compose.

## 1.3.x → 1.4.0

The wire version stays at `1.0`. The Python lock uses [a2a-sdk 1.4.1](https://github.com/a2aproject/a2a-python/releases/tag/v1.4.1) and CI retains 1.2.2 and 1.3.1. TypeScript uses [@a2a-js/sdk 1.3.0](https://github.com/a2aproject/a2a-js/releases/tag/v1.3.0). The [upstream build check](tests/upstream-js/README.md) exercises the development SDK separately.

### Before starting a durable Python service

Back up each SQLite or PostgreSQL database and run `await storage.migrate()` once using the new `PersistenceConfig`. This updates the triggers that protect task writes, even on an existing version-1 schema. On continuation the SDK records the new user message while the previous paused status is still visible. The updated triggers let the same worker continue to `WORKING` and reject stale workers. Retain the existing encryption key and principal mapping. See the [deployment steps](packages/python/docs/production.md#sql-state-events-and-migrations).

### Update consumers and handlers

| Area | Change for callers |
| --- | --- |
| Ordinary messages | When a skill returns Python `None` or JavaScript `null` or `undefined`, the response now contains the JSON text `null`. |
| TypeScript handlers | `{ taskContext: true }` infers the type of `task`. Use `{ taskContext: 'job' }` for a different name. |
| Paused or failed generators | Read the final state and prompt from `status`. Resume input and authentication requests with the original task ID and owner. A pause ends the turn. Return from the handler after requesting input. |
| Result delivery | Read the result artifact once. Python marks complete artifacts with `lastChunk`. TypeScript no longer echoes the artifact as a second final status message. Test the session after reloading when using ADK. |
| Multipart input | Annotate Python arguments with `FilePart` or `DataPart`. Use `{ parts: { file: 'doc', data: 'meta' } }` in TypeScript. Send one matching native part or one named A2A part per argument. Ambiguous sources fail validation. |
| Multipart output | Read the ordered parts on the Message or Task artifact. Use task mode when you need an artifact name and description. Ordinary return values keep their existing text encoding. |
| Router | Send qualified skill IDs such as `weather/forecast` to the root. Discover `/weather/.well-known/agent-card.json` to use `forecast`, free text and all task operations. Mount a distinct agent per literal, non-overlapping prefix. |
| MCP | Install `a2a-lite[mcp]` in Python or `@modelcontextprotocol/sdk@^1.24.0` in Node. Register each endpoint by URL. Use a Python `MCPClient` annotation or the TypeScript option `{ mcp: true }`. Calls now reach the configured tool server. |

For CommonJS consumers, use Node 20.19.6 or a current Node 22 or 24 release. Node 20.11.1 failed loading the upstream SDK's ESM dependency through `require()` in local testing.

## 1.2.x → 1.3.0

Agent cards and the protocol header continue to use `1.0`. Python is tested with the minimum SDK 1.2.2 and the 1.3.1 baseline. TypeScript uses SDK 1.3.0.

- Custom peers and test doubles should echo the request ID, return `jsonrpc: "2.0"` and supply exactly one of `result` or `error`. A streaming error now propagates to the consumer, including after previously delivered chunks. Handle the exception when consuming an iterator.
- Register the agent's discovery URL with `AgentNetwork`. Discovery selects a compatible JSON-RPC endpoint and its advertised tenant. Keep the discovery URL available for refresh when the endpoint has a different path.
- Use the structured event API for parts, artifacts and task status changes. The text helpers remain available. Use task resubscription to follow an existing task over SSE. The existing webhook helpers continue to configure push delivery.
- Agents accepting natural-language input can explicitly designate a text entry skill. The existing JSON-in-text skill envelope remains available to invoke a particular skill. The [Google ADK qualification](tests/qualification/README.md) shows how this behaves for an external consumer.

| Operation | Python | TypeScript |
|---|---|---|
| Read one page of tasks | `network.list_tasks(...)` | `network.listTasks(...)` |
| Receive structured skill events | `network.stream_events(...)` | `network.streamEvents(...)` |
| Subscribe to an existing task | `network.subscribe_task(...)` | `network.subscribeToTask(...)` |
| Route plain text to a named skill | `Agent(..., free_text_skill="chat")` | `new Agent({ ..., freeTextSkill: 'chat' })` |

## 1.2.0 → 1.2.1 (Python and npm)

This documentation patch updates the package READMEs, corrects API examples and makes documentation links usable on PyPI/npm. It changes no runtime behavior, dependency requirements, protocol version or migration steps.

## 1.1.0 → 1.2.0

The basic skill API remains available. New runtime and storage features are opt-in, while finite
resource limits and identity validation apply to the managed server. Review limits for long-running
skills and large outputs before upgrading.

- **Protocol tasks:** opt into a queryable task for ordinary skills (`task=True` in Python or `task: true` in TypeScript). The injected TaskContext and remote TaskHandle use the same SDK task ID.
  An immediate Message does not create a queryable Task. Python and TypeScript can return a handle for a Message that explicitly references an existing task. The peer must actually serve that task for a subsequent lookup to succeed. For portable task creation, register a task-backed skill. Application-local task stores do not become protocol stores.
- **Stable identity:** map rotating API keys to stable principals. Verified OAuth issuers namespace
  subjects; tenant access needs explicit membership. Reserved `a2a:v1:` legacy IDs are escaped to avoid
  collisions. Existing records using those IDs or a different issuer/tenant mapping need an explicit
  ownership migration before enabling the new mapping. See [identity rules](OPERATIONS.md#stable-identities-and-tenant-authorization).
- **Managed runtime:** use the package's `start` API and close its returned runtime when embedding an
  agent. The application owns process signals. Configure admission, stream, payload, output and
  execution limits; check `/health/ready` before sending traffic. Cancellation remains cooperative.
- **Durable state:** configure the PostgreSQL adapter, run its migrations and provide an encryption
  keyring before selecting the durable profile. Startup fails on a missing prerequisite; there is no
  silent fallback to memory. Readiness does not verify decryption of every historical record: restore with callback dispatch disabled and check retained keys before enabling it. Back up encryption keys separately from the database.
- **Callback delivery:** with the documented durable-delivery option enabled, adapters persist an outbox with task events and retain a stable
  `X-A2A-Delivery-Id` through retries and replay. Receivers must commit that ID with their business effect.
  Deleting a subscription cancels queued work; an HTTP request already in flight can finish.
- **Multiple workers:** enable the documented coordination mode for the chosen language. Ordinary
  interrupted skills become failed tasks after their worker lease expires. Checkpoint recovery requires
  an explicit skill/application contract and fencing; it does not make external effects exactly once.

Run the [shared protocol, database and failure gates](tests/interop/README.md) before upgrading a
deployment. The [operator guide](OPERATIONS.md) covers restore, rotation, draining and incident checks.

## 1.0.x → 1.1.0

Basic skill registration remains unchanged. This release updates the official SDKs and tightens authentication, callback delivery and task handling:

- **Protocol authentication:** configured authentication now protects task and push operations as well as skill execution. HTTP requests without valid credentials return 401. Tokens and custom providers must identify a nonempty user; OAuth2 tokens without a usable subject/identity are rejected. An explicit `NoAuth` agent still exposes public messaging and tasks.
- **Per-task push:** configure authentication, use a real SDK task ID, and register callbacks through A2A operations or the authenticated client helpers. Callback URLs must use HTTPS, resolve only to public addresses, and contain no URL credentials or fragments. Redirects and environment proxies are disabled, and connections use validated DNS addresses while preserving TLS identity. Private/loopback destinations are no longer accepted.
- **Push storage and payloads:** SDK stores isolate configurations by task, owner and configuration ID. The old standalone `TaskPushRegistry` remains a deprecated local utility and no longer configures network delivery. Python `Agent.push_registry` exposes the SDK async store. Protocol callbacks now carry A2A event payloads and `X-A2A-Notification-Token`, rather than the old custom completion payload; explicitly configured completion notifiers are separate.
- **Task handles:** a peer must return a real `Task` with an ID. Requesting a task handle for a message-only response raises an error instead of inventing an unusable ID.
- **Lifecycle and REST:** Python closes SDK resources on HTTP and gRPC shutdown and uses `application/a2a+json` for REST success and error responses. TypeScript selects a compatible JSON-RPC interface from the agent card and carries authenticated identity into SDK task operations.

Callbacks that previously relied on an invented task ID, anonymous registration or a private URL must migrate before upgrading. Custom protocol stores must implement the SDK ownership/scoping contract; the default stores provide it automatically.

## Earlier 0.3 → 1.0 migration

a2a-lite 1.0.0 introduced the migration of both packages from A2A protocol **0.3** to **A2A protocol v1.0**. Version 1.1.0 uses the following official SDK baseline, checked on **2026-10-17**.

| Package | Version | Underlying SDK |
|---|---|---|
| `a2a-lite` (PyPI) | 1.1.0 | `a2a-sdk[http-server] >= 1.2.2` |
| `a2a-lite` (npm) | 1.1.0 | `@a2a-js/sdk 1.3.0` (Node >= 20) |

The latest stable specification is [A2A 1.0.1](https://github.com/a2aproject/A2A/releases/tag/v1.0.1). Protocol identifiers use only major and minor versions, so the `A2A-Version` header and agent cards remain **`1.0`**. SDK versions are independent: [Python 1.2.2](https://github.com/a2aproject/a2a-python/releases/tag/v1.2.2) and [TypeScript 1.3.0](https://github.com/a2aproject/a2a-js/releases/tag/v1.3.0).

## Basic API retained from 0.3

Basic agent construction and skill registration remain familiar. Apply the 1.1.0 security and task-handle requirements above as well as the protocol changes below:

- The 8-line agent: `Agent(...)` / `new Agent(...)`, `@agent.skill` / `agent.skill(...)`, and `agent.run()` work exactly as before.
- `AgentTestClient`, `AgentNetwork` + `delegate()`, `TaskHandle`, middleware, lifecycle hooks.
- Auth providers (`APIKeyAuth`, `BearerAuth`, `OAuth2Auth`).
- LLM skills, MCP client, Router, streaming (`yield` / `async function*`).

Applications using authentication, task handles or callbacks must review the 1.1.0 migration requirements even without direct SDK imports.

## Breaking changes

1. **The served protocol is A2A v1.0.** a2a-lite 1.0 agents cannot talk to 0.3 agents and vice versa. v0.3 is **not** supported (explicit decision — no compatibility mode). Lite clients detect a 0.3 agent card (root-level `url` + `protocolVersion`, no `supportedInterfaces`) and fail with a clear error telling you the peer speaks 0.3.
2. **Well-known path moved.** The agent card is now served at `GET /.well-known/agent-card.json`. The old `/.well-known/agent.json` is no longer served.
3. **AgentCard shape changed.** The served card now has `supportedInterfaces` (list of `{url, protocolBinding, protocolVersion}`) and **no root-level `url` or `protocolVersion`**. If you parse the card manually, select an interface supported by your client (for example `protocolBinding == "JSONRPC"` and `protocolVersion == "1.0"`), then use its `url`. The first advertised interface may use another transport.
4. **Python:** requires `a2a-sdk >= 1.2.2` (pulled in automatically by `pip install -U a2a-lite`).
5. **TypeScript:** requires **Node.js >= 20**.
6. **Parts on the wire:** v1.0 parts have **no `kind`/`type` discriminator** — a text part is just `{"text": "..."}`. This only affects you if you were parsing raw JSON payloads.
7. **`AgentTestClient` (Python) now accepts `headers=`** — optional HTTP headers sent with every request (e.g. auth headers). New parameter, not breaking.

## SDK 0.3 → 1.x equivalence table

Only relevant if you used types or helpers from the official SDKs directly (e.g. in a custom executor or a hybrid agent).

### Python (`a2a-sdk` 0.3.x → 1.2.2)

| 0.3 | 1.x |
|---|---|
| `A2AStarletteApplication` (removed) | Route factories: `create_agent_card_routes(card)`, `create_jsonrpc_routes(handler, rpc_url)`, `create_rest_routes(handler)` from `a2a.server.routes` |
| `a2a.utils.new_agent_text_message` (removed) | `a2a.helpers.new_text_message` (plus `new_text_part`, `get_message_text`, `new_task_from_user_message`, ...) |
| Pydantic types in `a2a.types` | Protobuf types in `a2a.types` — snake_case kwargs, `HasField()` for oneofs |
| `Role.user` / `TaskState.working` | `Role.ROLE_USER` / `TaskState.TASK_STATE_WORKING` |
| `A2AClient` | Hand-rolled client or `create_client` |
| `message/send`, `message/stream`, `tasks/get`, `tasks/cancel` | `SendMessage`, `SendStreamingMessage`, `GetTask`, `CancelTask` |
| `/.well-known/agent.json` | `/.well-known/agent-card.json` |
| Part `{"kind": "text", "text": ...}` | Part `{"text": ...}` (no discriminator) |
| `DefaultRequestHandler(executor, task_store)` | `DefaultRequestHandler(executor, task_store, agent_card)` — `agent_card` is now required |

### TypeScript (`@a2a-js/sdk` 0.3.x → 1.3.0)

| 0.3 | 1.x |
|---|---|
| `A2AExpressApp` | Express handlers from `@a2a-js/sdk/server/express`: `jsonRpcHandler({requestHandler, userBuilder})`, `restHandler(...)`, `agentCardHandler(...)` |
| `AgentCard` with root `url` / `protocolVersion` | `AgentCard` with `supportedInterfaces: AgentInterface[]` |
| String enums for `TaskState` / `Role` | Numeric enums + `taskStateToJSON()` / `roleToJSON()` |
| `message/send`, `tasks/get`, ... | `SendMessage`, `GetTask`, ... |
| — | Constants: `A2A_PROTOCOL_VERSION`, `A2A_VERSION_HEADER`, `AGENT_CARD_PATH` |
| — | Card signing: `generateAgentCardSignature`, `verifyAgentCardSignature` (also wrapped by a2a-lite as `signAgentCard` / `verifyAgentCard`) |

## Migration steps

### Python

```bash
pip install -U a2a-lite        # pulls a2a-sdk[http-server]>=1.2.2
# or
uv add --upgrade a2a-lite
```

Basic skills retain their registration API. If you pin `a2a-sdk` yourself, bump it to `>=1.2.2`; apply the 1.1.0 authentication, callback and TaskHandle requirements above.

### TypeScript

```bash
npm install a2a-lite@latest    # requires Node.js >= 20
```

Basic skill registration remains compatible. Review the 1.2.0 identity, runtime-limit and persistence requirements above before upgrading an existing deployment.

## New in 1.0.0 worth trying

- **REST (HTTP+JSON) transport** out of the box in Python and TypeScript (alongside JSON-RPC).
- **`securitySchemes` in the served agent card** when an auth provider is configured.
- **Signed Agent Cards** (TypeScript, experimental): `signAgentCard` / `verifyAgentCard` exported from `a2a-lite`.
- **`headers=` on Python `AgentTestClient`** for testing authenticated agents.
- Per-task push notifications now use the v1.0 `TaskPushNotificationConfig` methods (`CreateTaskPushNotificationConfig` / `Get` / `Delete`) in both languages.
