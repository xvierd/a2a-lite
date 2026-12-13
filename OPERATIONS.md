# Operating A2A Lite

A2A Lite keeps the first agent small and makes operational guarantees explicit. Start with messages, add tasks when callers need a queryable operation, then enable authentication and persistence as the application needs them. Select a deployment profile by its tested guarantees, not by the number of features enabled.

## Deployment profiles

| Profile | Identity | State | Intended use |
|---|---|---|---|
| `learning` | Authentication optional | Memory by default | Local exercises and disposable demos |
| `authenticated` | Verified, nonempty identity required | Memory allowed | Authenticated integrations whose task state may be discarded on restart |
| `durable` | Verified identity and authorized tenant required | Compatible durable backend required | Persistent tasks and callback configuration; execution recovery depends on the specific backend and skill contract |

The durable profile must fail startup if its database, migrations or required encryption configuration are unavailable. Startup readiness validates active configuration and schema access; it does not establish that every historical encrypted record can be decrypted. Readiness must fail when storage fails or the runtime starts draining. A durable task record does not reconstruct a running function after a crash. Use the language package's documented recovery mode and its failure tests before enabling multiple workers for a stateful skill.

Run one agent implementation per database schema and qualify the SDK/storage versions used by its replicas. Python and TypeScript share wire behavior and identity semantics and use independent database schemas. Do not point heterogeneous language replicas at the same tables. Mixed-version rolling upgrades require a separate compatibility check.

| Operational capability | Python | TypeScript |
|---|---|---|
| Database setup | `PersistenceConfig.migrate()` | Official `a2a-db upgrade`, then `migratePostgresRuntime()` for extensions |
| Atomic callback handoff | Managed SQL event trigger and outbox | Explicit `delivery` option |
| Cross-replica task events and cancellation | SDK database event stream and versioned task store | Explicit `execution` option, with `delivery` |
| Ordinary worker crash | Task becomes failed after lease expiry | Task becomes failed after lease expiry |
| Opt-in checkpoint recovery | `recoverable=True` reruns from the beginning with a checkpoint | Explicit continuation of a checkpoint-enabled skill |
| Default execution lease | 30 seconds | 15 seconds |

The coordination extensions are opt-in reference implementations. A durable-state profile alone
does not guarantee distributed execution. Python additionally supports SQLite for a single-host
tutorial. TypeScript subscriptions use a persisted journal with bounded snapshot retention. For configuration and API details, see the [Python](packages/python/docs/production.md) and [TypeScript](packages/typescript/README.md#postgresql-transactional-delivery-and-replica-coordination) guides.

## Stable identities and tenant authorization

Map rotating API keys to an explicit principal such as `alice`. A key hash is useful for a small demo but changes when the key changes. During rotation, accept both keys for the same principal, verify that the new key can read existing tasks, then revoke the old key.

Use a verified issuer as the identity namespace for OAuth. The same subject from two issuers represents two different principals. Custom authentication providers must return the namespace and tenant memberships from trusted configuration or verified claims. A request's tenant field never grants membership by itself.

Identity keys preserve the original nonblank user ID, including leading or trailing whitespace. Namespaced identities use `a2a:v1:` followed by base64url of the compact UTF-8 JSON pair `[namespace, userId]`, without padding. Legacy IDs beginning with that prefix are escaped as `[null, originalUserId]`. This prevents a legacy ID from impersonating an encoded principal. Existing records using a raw reserved-prefix ID need an explicit ownership migration.

Default identities can access only the default tenant. Additional tenants require an explicit authorized set. Where an SDK does not partition storage by tenant, the owner key encodes `["owner", tenant, principalKey]` using the same prefix. The shared [identity vectors](tests/contracts/identity.json) define the encoding; storage adapters must still authorize membership before deriving a key.

Supply outbound credentials in headers or a credential provider. Providers run for each request, including discovery and task helpers, so credential rotation applies to an existing handle. Credentials are bound to the original origin. A discovered cross-origin URL needs an explicit trusted-origin policy; HTTP redirects do not carry credentials to a new destination.

## Tasks and runtime lifecycle

An immediate Message does not create a queryable Task or support a TaskHandle; a wire-level `message.taskId` alone is insufficient. Request task mode for an ordinary skill when callers need GetTask, cancellation, subscriptions or a TaskHandle. A skill's protocol TaskContext ID must be the same ID a remote caller receives. Application-local task stores remain separate from protocol persistence.

Embed an agent through its managed `start` operation and close the returned runtime during application shutdown. The executable application owns process signals. Stopping one agent must not terminate another agent or the host process. A graceful shutdown first refuses new work, then waits for accepted work within its configured grace period, and finally reports or reconciles interruptions.

Set finite admission, stream, payload, execution and retention limits for the workload. Admission limits bound accepted work; they are separate from the thread or connection pool size. Cooperative cancellation requires skills to observe their cancellation context. Blocking or uncooperative code needs a process or worker boundary for hard termination.

## Health and diagnostics

Probe `/health/live` to check that the HTTP runtime responds and `/health/ready` before routing work to it. A failed readiness check should remove the replica from traffic without immediately deleting durable state. Keep health responses small and free of credentials, connection strings or task contents.

Observe active work, admission rejection, task latency, failed storage operations and callback backlog. Use bounded labels such as operation, outcome and runtime profile. Keep task IDs, user IDs and tenant IDs out of metric labels; attach necessary correlation IDs to access-controlled structured logs or trace context instead. An observer failure must not change a task result.

## Callback delivery and receiver deduplication

Durable delivery needs an atomic handoff: the accepted task event and its pending delivery must commit together. A network sender added after an ordinary store save leaves a crash window. Use only the durable adapter's tested transaction or persisted-event mechanism for this guarantee.

Treat delivery as at least once. A receiver should use the Lite extension header `X-A2A-Delivery-Id` as an idempotency key: commit the business effect and that ID in one transaction, then return success. If the sender crashes after the receiver commits but before recording the acknowledgment, the retry carries the same ID. Replaying a failed delivery must retain that identity.

Deleting a subscription stops future queued attempts. A request already in flight may finish. Retain failed-delivery records long enough to diagnose and replay them, and apply a bounded retry count and delivery age. Replay only after correcting the receiver or its credentials; a permanent authorization error should not become an infinite retry loop.

Every attempt must retain public-HTTPS validation, pinned validated DNS, TLS hostname verification, disabled redirects/proxies and bounded response handling. Keep notification tokens and configured headers encrypted in storage and absent from logs. Retain old decryption keys until no active configuration or retained delivery references them; rotate by introducing a new key ID and re-encrypting through the adapter's supported operation.

## Backup, upgrades and incidents

For Python 1.4.0, rerun `await storage.migrate()` with the existing configuration before starting replicas. This refreshes execution triggers for continuation in both SQLite and PostgreSQL. If shutdown reports `uncooperative` while a write lock is held, revocation can continue while the event loop remains alive. Check the lease and worker state before assuming ownership has been released. [Upgrade notes](MIGRATION.md)

Back up the database and the external encryption-key configuration separately. Test restoration into an isolated database with the same schema version. Keep automatic callback dispatch disabled during validation. Verify task reads, owner and tenant isolation, configuration decryption and queued-delivery identities before allowing restored workers to send callbacks. A database dump without the necessary decryption keys cannot recover callback secrets.

During a rolling upgrade, keep overlapping workers on compatible schema and event formats. Run migrations before accepting new work, retain a rollback-compatible application version, and avoid destructive schema changes until old workers have drained. Do not roll back to code that derives different ownership keys without an explicit data migration.

| Incident | First action | Verify before reopening traffic |
|---|---|---|
| Admission saturation | Inspect active work and dependency latency; reduce incoming concurrency | Queues and active tasks return below configured limits |
| Database outage | Keep readiness false and stop accepting durable work | Writes, reads and ownership checks succeed; failures were not acknowledged as persisted |
| Callback receiver outage | Inspect retry age and permanent failures; repair receiver | Retry retains its delivery ID and deleted subscriptions remain inactive |
| Worker crash | Let the declared reconciliation or checkpoint mode handle accepted tasks | Interrupted tasks become explicit; a stale owner cannot overwrite a successor |
| Restore or rollback | Isolate workers and outbound callback dispatch | Access control, schema compatibility and deduplication survive restoration |

## Qualification

The [1.4.0 local qualification](tests/evidence/2026-12-13-1.4.0/README.md) records SDK compatibility, selected conformance cases and recovery results. [Previous release evidence](tests/evidence/2026-11-20-1.3.0/README.md)

Run the [interoperability gates](tests/interop/README.md) against the exact code and SDK versions being deployed. The four Lite client/server combinations cover the common JSON-RPC surface. The official SDK probes use discovery to exercise JSON-RPC and HTTP+JSON on both servers. The extended profile also exercises the independent upstream server. Python gRPC is optional and has its own package tests. [Google ADK and TCK qualification](tests/qualification/README.md)

Use the load runner to record hardware, workload, concurrency, throughput, p95/p99 and error rate. Its loopback memory profile measures framework behavior with a 20ms simulated I/O operation; it does not measure a database, TLS, a remote LLM or a production network. Establish latency, availability, recovery-time and acceptable-data-loss targets for the actual deployment before making a production capacity claim.

Run the [dependency checks](tests/security/README.md) on the resolved deployment environment as well
as the package development environment. Keep scan dates and dependency versions with test results.
The [interoperability workflow](.github/workflows/compatibility.yml) runs official consumer, ADK and card checks on pull requests. Main, scheduled and manual runs add the broader TCK profile and PostgreSQL crash recovery.
