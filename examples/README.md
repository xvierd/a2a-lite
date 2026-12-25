# A2A Examples: SDK, Protocol and Lite

> These examples show A2A Lite in Python and TypeScript, with side-by-side comparisons against the official Python SDK. LLM integrations require provider configuration.
>
> The examples use **A2A 1.0** with `a2a-sdk 1.4.1` for Python and `@a2a-js/sdk 1.3.0` for TypeScript.

## Try code locally

Start with [Python](../packages/python/examples/01_hello_world.py) or [TypeScript](../packages/typescript/examples/01_hello_world.ts). To change a function and check its result in one process, try the built-in test client. These exercises require no model key, database or Docker service.

| Language | Prepare the checkout once | Run a local exercise |
| --- | --- | --- |
| Python | `make setup` | `packages/python/.venv/bin/python packages/python/examples/09_testing.py` |
| TypeScript | `make setup-ts` | `cd packages/typescript && npx tsx examples/09_testing.ts` |

## Run with Make

Run these commands from the repository root.

```sh
make help
make setup
make 01_hello_world_lite
```

The root Makefile runs each example's own Makefile. Run a Python example by its directory name and add `ts-` before a TypeScript directory name. For example, `make ts-11_production_path` runs the TypeScript learning path. You can also run `make -C examples/python/01_hello_world_lite` directly.

Use `make setup-ts` before running TypeScript examples. Use `make setup-gemini` for the release reviewer, Gemini arena, and procurement demo. The Gemini demos read `GEMINI_API_KEY` from the environment or their existing local configuration. [Gemini key setup](python/13_release_reviewer/README.md#run-your-first-review)

| Shortcut | Opens |
|---|---|
| `make battleship` | [Human vs agent](http://127.0.0.1:8790/) |
| `make arena` or `make arena-gemini` | [Agent arena](http://127.0.0.1:8793/?mode=arena) |
| `make negotiation` or `make approval` | [Negotiation](http://127.0.0.1:8794/?demo=1) and [human approval](http://127.0.0.1:8794/approval?demo=1) |
| `make procurement` | [Gemini procurement](http://127.0.0.1:8795/) |

Use `PORT=8800` on the negotiation or procurement command to select another port. The arena accepts `ARENA_PORT`, `ARENA_PORT_A`, and `ARENA_PORT_B`. Press Ctrl+C in the terminal to stop a server.

## Installation

### Official A2A Python SDK

```bash
pip install "a2a-sdk[http-server]>=1.2.2,<2.0"
```

The HTTP server examples require the `http-server` extra. Each official SDK example listens on `127.0.0.1`. Set `PORT` to change the port used by its listener and its agent card.

- [PyPI package](https://pypi.org/project/a2a-sdk/)
- [Python SDK repository](https://github.com/a2aproject/a2a-python)
- [A2A protocol documentation](https://google.github.io/A2A/)

### A2A Lite

```bash
pip install a2a-lite
```

---

## Compare the code

Start with the [Lite greeting](python/01_hello_world_lite/agent.py) and the [same exercise with the official SDK](python/01_hello_world_google/main.py). In Lite you write the handler and register it as a skill. The wrapper sets up the protocol executor, card and routes. Try [arithmetic](python/02_calculator_lite/agent.py) next, then [streaming](python/06_streaming_lite/agent.py).

## Directory layout

```
examples/
├── README.md
├── python/
│   ├── 01_hello_world_google/         # Official SDK
│   ├── 01_hello_world_lite/           # A2A Lite
│   ├── 02_calculator_google/          # Official SDK
│   ├── 02_calculator_lite/            # A2A Lite
│   ├── 03_file_handling_google/       # Official SDK
│   ├── 03_file_handling_lite/         # A2A Lite
│   ├── 05_auth_google/                # Official SDK authentication
│   ├── 05_auth_lite/                  # A2A Lite authentication
│   ├── 06_streaming_google/           # Official SDK streaming
│   ├── 06_streaming_lite/             # A2A Lite streaming
│   ├── 08_llm_integration_google/     # Official SDK LLM integration
│   ├── 08_llm_integration_lite/       # A2A Lite LLM integration
│   ├── 09_human_in_loop_lite/         # Human-in-the-loop
│   ├── 10_persistence_lite/           # TaskStore and push notifications
│   ├── 11_battleship_lite/            # Battleship game and agent arena
│   ├── 12_production_path/            # Message, task, auth, and durable storage
│   ├── 13_release_reviewer/           # Release reviewer with Google ADK and Gemini
│   └── 14_procurement_lite/           # Gemini counteroffers and tracked prepayment approval
└── typescript/
    ├── 10_persistence_lite/           # Application storage
    └── 11_production_path/            # Production path with PostgreSQL
```

---

## Example guides

### From the first message to durable storage

The production paths build on the same agent at each step. Start with a message, then add task retrieval, streaming and cancellation, stable identity, and durable storage. The first steps run without an LLM account or a database.

- [Python](python/12_production_path/README.md)
- [TypeScript](typescript/11_production_path/README.md)

For replicas, restores, and capacity limits, see the [operations guide](../OPERATIONS.md) and the [interoperability tests](../tests/interop/README.md). The `10_persistence_lite` examples demonstrate local application storage. The production paths use protocol storage adapters for durable tasks.

### Release reviewer with Google ADK and Gemini

Review CI, interoperability, and packaging evidence in a durable A2A task. The 20-case benchmark compares the A2A review with a direct local call. [Pilot guide](python/13_release_reviewer/README.md)

### Live offer negotiation and human approval

Follow offers over A2A streaming or pause a document review while a person decides. Both browser demos show the protocol calls and run locally. [Live demos](../packages/python/examples/live_demos/README.md)

### GPU capacity negotiation with Gemini

See Gemini interpret a buyer brief and draft counteroffers against a supplier's catalog. Approve or decline prepayment on the same A2A task. [Procurement demo](python/14_procurement_lite/README.md)

### Basic

- **01_hello_world** demonstrates a simple agent and skill.
- **02_calculator** demonstrates multiple skills, validation, and artifacts.
- **03_file_handling** demonstrates files and binary data using `Part` with `raw`, `url`, and `data`.

### Intermediate

- **05_auth** demonstrates API keys, bearer tokens, and role-based access control.
- **06_streaming** streams updates through SSE with `TaskUpdater`.

### Advanced

- **08_llm_integration** demonstrates OpenAI and Claude integration with memory and tools.
- **09_human_in_loop** demonstrates two-step confirmation.
- **10_persistence** demonstrates a pluggable task store and push notifications.
- **11_battleship** lets you play an agent or watch two agents compete.

---

## Run an example

Start each example from the repository's `examples/` directory.

### Battleship

```bash
cd python/11_battleship_lite
pip install -e ../../../packages/python   # Local checkout
python agent.py    # Human vs bot → http://localhost:8790/
# python arena.py  # bot vs bot    → http://localhost:8793/?mode=arena
```

[Battleship guide](python/11_battleship_lite/README.md)

### Official SDK

```bash
cd python/01_hello_world_google
pip install "a2a-sdk[http-server]>=1.2.2,<2.0"
python main.py
```

### A2A Lite

```bash
cd python/01_hello_world_lite
pip install a2a-lite
python agent.py
```

---

## Official Python SDK API for A2A 1.0

```python
from starlette.applications import Starlette

from a2a.helpers import new_text_message
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.routes import (
    create_agent_card_routes,
    create_jsonrpc_routes,
    create_rest_routes,
)
from a2a.server.tasks import InMemoryTaskStore
from a2a.types import (
    AgentCapabilities, AgentCard, AgentInterface, AgentSkill,
)

# 1. Declare A2A 1.0 endpoints in supported_interfaces.
agent_card = AgentCard(
    name="HelloAgent",
    description="...",
    version="1.0.0",
    supported_interfaces=[
        AgentInterface(
            url="http://localhost:8787/",
            protocol_binding="JSONRPC",
            protocol_version="1.0",
        ),
    ],
    capabilities=AgentCapabilities(streaming=False),
    default_input_modes=["text/plain"],
    default_output_modes=["text/plain"],
    skills=[AgentSkill(id="greet", name="greet", description="...", tags=["hello"])],
)

# 2. Implement the required AgentExecutor.
class MyExecutor(AgentExecutor):
    async def execute(self, context: RequestContext, event_queue: EventQueue):
        # A non-streaming response contains one Message.
        await event_queue.enqueue_event(new_text_message("Hello!"))

    async def cancel(self, context: RequestContext, event_queue: EventQueue):
        pass

# 3. Create the handler and build the app with the SDK route factories.
handler = DefaultRequestHandler(
    agent_executor=MyExecutor(),
    task_store=InMemoryTaskStore(),
    agent_card=agent_card,
)
app = Starlette(
    routes=create_agent_card_routes(agent_card)
    + create_jsonrpc_routes(handler, rpc_url="/")
    + create_rest_routes(handler)
)
```

When streaming a task, emit the Task as the first event.

```python
from a2a.helpers import new_task_from_user_message, new_text_part
from a2a.server.tasks import TaskUpdater
from a2a.types import TaskState

task = context.current_task or new_task_from_user_message(context.message)
await event_queue.enqueue_event(task)
updater = TaskUpdater(event_queue, task.id, task.context_id)
await updater.start_work()
await updater.update_status(
    TaskState.TASK_STATE_WORKING,
    message=updater.new_agent_message([new_text_part("chunk...")]),
)
await updater.complete()                                 # Or call failed() or cancel().
```

---

## Choosing an SDK

### Official A2A SDK

- Control the full task lifecycle.
- Customize request handlers.
- Implement complex streaming flows or gRPC.
- Integrate SDK components directly into your application.

### A2A Lite

- Build agents with decorators.
- Start locally and add infrastructure with the durable profile.
- Add authentication, streaming, and LLM integrations with less setup code.

---

## Validation

Run each Python example in its own process because examples reuse module names. From the repository root with the development dependencies installed, run

```sh
for example in examples/python/*_lite/test_*.py; do
  packages/python/.venv/bin/python -m pytest -q "$example" || exit 1
done
npm --prefix packages/typescript run typecheck:examples
```

[Local 1.4.0 results](../tests/evidence/2026-12-13-1.4.0/README.md)

On October 17, 2026, all six official Python SDK examples passed syntax compilation, import, application construction, and agent card retrieval with `a2a-sdk 1.2.2`.

The Python package suite covers JSON-RPC, REST, and gRPC. The TypeScript persistence and production path examples passed type checking with SDK 1.3.0. The release records also cover interoperability, process failures, and restoration. [1.2.0 release evidence](../tests/evidence/2026-10-17-1.2.0/README.md)

---

## Resources

- [A2A protocol](https://google.github.io/A2A/)
- [Python SDK](https://github.com/a2aproject/a2a-python)
