# 10 — Persistence Lite: pluggable TaskStore + PushNotifier

Start the agent and send a message to see a completion notification. The example wires an in-memory `TaskStore` into the protocol layer and a `PushNotifier` into the application. Both skills return a `Message`, so these calls produce no task ID to query. For tasks that survive a restart, see [example 12](../12_production_path/).

## What each piece does

| Piece | What it does |
|---|---|
| `protocol_task_store` | Advanced SDK `TaskStore` extension point. Custom stores must honor request ownership and tenant scope; changing only the store does not provide shared event streams, durable callbacks or execution recovery. |
| `push_notifier` | Invoked automatically when a skill completes. Choose a local log or a webhook. |
| `LogPushNotifier` | Zero-config notifier for development. Events are written to the Python logger. |
| `WebhookPushNotifier` | Trusted agent-level notifier configured by the application. Reads `WEBHOOK_URL`, optionally signs with HMAC-SHA256 via `WEBHOOK_SECRET`, and retries within the process. It has no durable outbox. |

## Skills

| Skill | Description |
|---|---|
| `echo` | Returns the input message unchanged. Simple sanity check. |
| `slow_sum` | Adds two integers after an async sleep. Demonstrates that push notifications fire even for slow, long-running tasks. |

## How to run

### Development (no external service needed)

```bash
cd examples/python/10_persistence_lite
pip install a2a-lite
python agent.py
```

Send an echo request from another terminal.

```bash
curl http://localhost:8793/ \
  -H 'Content-Type: application/json' -H 'A2A-Version: 1.0' \
  -d '{"jsonrpc":"2.0","method":"SendMessage","id":"1","params":{"message":{
    "role":"ROLE_USER","messageId":"echo-1",
    "parts":[{"text":"{\"skill\":\"echo\",\"params\":{\"message\":\"hello\"}}"}]
  }}}'
```

The response contains `hello`. Look for `[A2A Push] skill=echo` in the agent's terminal. Stop example 09 first if it is still using port 8793.

### Trusted Application Webhook

```bash
WEBHOOK_URL=https://hooks.example.com/a2a python agent.py
```

Each completed skill POSTs a JSON payload to the webhook:

```json
{
  "skill": "slow_sum",
  "result": {"a": 3, "b": 4, "sum": 7, "delay_seconds": 1.0}
}
```

### With HMAC request signing

```bash
WEBHOOK_URL=https://hooks.example.com/a2a \
WEBHOOK_SECRET=mysecret \
python agent.py
```

Every request will include an `X-A2A-Signature: sha256=<hex>` header. Verify
it on your server with:

```python
import hashlib, hmac

def verify(body: bytes, secret: str, header: str) -> bool:
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header, f"sha256={expected}")
```

## Moving to Managed Persistence

Install `a2a-lite[sqlite]` for a single-host tutorial or `a2a-lite[postgresql]` for the qualified multi-replica path. Configure `PersistenceConfig` with a stable encryption key, run its explicit migration, and use authenticated principals with `RuntimeConfig(profile="durable")`. The [deployment guide](../../../packages/python/docs/production.md) covers the complete configuration and operational limits.

Dynamic per-task callbacks use the authenticated A2A push configuration operations and public HTTPS destinations. With managed SQL they use the transactional outbox and standard protocol payloads; the custom `{skill, result}` envelope above belongs only to the agent-level notifier. Recovering execution additionally requires `recoverable=True` and explicit checkpoint/idempotency design; durable state alone cannot resume arbitrary work.
