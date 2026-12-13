# A2A Lite Examples

Progressive examples demonstrating A2A Lite features from simple to advanced.

The [learning-to-production example](../../../examples/python/12_production_path/README.md) covers the 1.2.0 managed runtime, real Task IDs, credentials and durable restart path.

## Examples

| # | File | Description | Features |
|---|------|-------------|----------|
| 01 | [01_hello_world.py](01_hello_world.py) | Minimal greeting agent | Basic skill |
| 02 | [02_calculator.py](02_calculator.py) | Multiple skills with error handling | Multi-skill, error handling |
| 03 | [03_async_agent.py](03_async_agent.py) | Async operations | async/await |
| 04 | [04_multi_agent/](04_multi_agent/) | Multiple agents communicating | Remote calls |
| 05 | [05_with_llm.py](05_with_llm.py) | OpenAI-compatible client | Chat, summarization, translation |
| 06 | [06_pydantic_models.py](06_pydantic_models.py) | Pydantic model validation | Pydantic, schemas |
| 06b | [06_task_handle_discovery.py](06_task_handle_discovery.py) | Agent card discovery and task handles | Discovery, TaskHandle |
| 07 | [07_middleware.py](07_middleware.py) | Middleware chain | Logging, timing |
| 07b | [07_client_streaming.py](07_client_streaming.py) | Consuming a remote SSE stream | delegate(stream=True) |
| 08 | [08_streaming.py](08_streaming.py) | Streaming responses | Generators, SSE |
| 09 | [09_testing.py](09_testing.py) | Unit testing with AgentTestClient | Testing |
| 10 | [10_file_handling.py](10_file_handling.py) | File uploads and downloads | FilePart, DataPart |
| 11 | [11_task_tracking.py](11_task_tracking.py) | Progress updates for long tasks | TaskContext |
| 12 | [12_with_auth.py](12_with_auth.py) | API key authentication | Auth |
| 13 | [13_mcp_tools.py](13_mcp_tools.py) | Call a local search tool | MCP, tool calling |
| 14 | [14_multi_agent_network.py](14_multi_agent_network.py) | AgentNetwork orchestration | Network, delegate |
| 15 | [15_llm_openai.py](15_llm_openai.py) | OpenAI-powered agent with streaming | LLM decorators |
| 16 | [16_llm_anthropic.py](16_llm_anthropic.py) | Anthropic-powered agent | LLM decorators |
| 17 | [17_llm_bedrock.py](17_llm_bedrock.py) | AWS Bedrock-powered agent | LLM decorators, Bedrock |
| 18 | [18_per_task_push.py](18_per_task_push.py) | Per-task push notifications via webhook | Push notifications |
| 19 | [19_capability_negotiation.py](19_capability_negotiation.py) | Capability negotiation via discovery | Discovery, TaskHandle |
| 20 | [20_streaming_negotiation.py](20_streaming_negotiation.py) | Streaming negotiation between agents with a [browser UI](live_demos/README.md) | Streaming, delegate |

## Running Examples

Run the examples from `packages/python`. Start with a greeting.

```bash
cd packages/python

# Editable install of this package (recommended in a checkout)
pip install -e .

# Terminal 1
python examples/01_hello_world.py

# Terminal 2
a2a-lite test http://localhost:8787 greet -p name=World
a2a-lite doctor http://localhost:8787
```

Stop the greeting agent with Ctrl+C before starting another example on port 8787.
For example 04, run these commands in three separate terminals, in order.

```bash
python examples/04_multi_agent/finance_agent.py
python examples/04_multi_agent/reporter_agent.py
python examples/04_multi_agent/run_demo.py
```

The client compares the direct spending analysis with the report that Reporter
requests from Finance. The other multi-agent scripts list their roles at the top.

### Showcase: Battleship (repo root)

Playable multi-agent A2A demo with web UI (not in this folder):

```bash
# From the repository root:
cd examples/python/11_battleship_lite
pip install -e ../../../packages/python
python agent.py               # http://localhost:8790/
# python arena.py             # http://localhost:8793/?mode=arena
```

→ [examples/python/11_battleship_lite/README.md](../../../examples/python/11_battleship_lite/README.md)

Side-by-side Google SDK vs Lite demos also live under [`examples/`](../../../examples/) at the repo root.

## Prerequisites

Most examples only need the core `a2a-lite` package. Some require extras:

```bash
# For MCP tools (example 13)
pip install 'a2a-lite[mcp]'

# For OpenAI (examples 05, 15)
pip install 'a2a-lite[openai]'

# For Anthropic (example 16)
pip install 'a2a-lite[anthropic]'

# For Bedrock (example 17)
pip install 'a2a-lite[bedrock]'

# For experimental gRPC (agent.run_grpc / build_grpc_server)
pip install 'a2a-lite[grpc]'
```

Example 13 includes a local MCP server. Start `python examples/13_mcp_tools.py tools`
before `python examples/13_mcp_tools.py`. Try `a2a-lite test http://localhost:8787 research -p query=MCP`.

The LLM examples require credentials for the selected provider. Example 18 needs
an API key shared by the client and worker and a public HTTPS webhook receiver.
Loopback callback URLs are rejected.

## Protocol Notes (A2A v1.0)

- Agent cards are at `/.well-known/agent-card.json` with `supportedInterfaces`.
- Wire methods are `SendMessage` / `SendStreamingMessage` (not `message/send`).
- Examples 06b, 07b, 18–20 cover discovery, TaskHandle, client streaming, push, and capability negotiation.
