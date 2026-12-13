# LLM Integration - A2A Lite (Python)

Try `info` without an API key. Then choose OpenAI or Anthropic to try `chat` and `chat_stream`. Both skills use the same provider and model. The streaming skill adds `streaming=True` to both decorators.

## 🚀 Quick Start

```bash
# From the repository root:
cd examples/python/08_llm_integration_lite
python -m venv venv
source venv/bin/activate
pip install -r requirements.txt

python agent.py
```

The agent listens on port 8792. To enable chat, set `OPENAI_API_KEY` in the agent's terminal and restart it. For Anthropic, install `pip install 'a2a-lite[anthropic]'` and set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY`. Use `LLM_MODEL` to select a model available to your account. Provider calls may incur charges.

---

## 🧪 Testing

```bash
# Agent configuration (no API key needed)
curl -X POST http://localhost:8792/ \
  -H "Content-Type: application/json" \
  -H "A2A-Version: 1.0" \
  -d '{
    "jsonrpc": "2.0",
    "method": "SendMessage",
    "id": "1",
    "params": {
      "message": {
        "role": "ROLE_USER",
        "messageId": "msg-1",
        "parts": [{"text": "{\"skill\": \"info\"}"}]
      }
    }
  }'

# Simple chat (requires the selected provider's key)
curl -X POST http://localhost:8792/ \
  -H "Content-Type: application/json" \
  -H "A2A-Version: 1.0" \
  -d '{
    "jsonrpc": "2.0",
    "method": "SendMessage",
    "id": "2",
    "params": {
      "message": {
        "role": "ROLE_USER",
        "messageId": "msg-2",
        "parts": [{"text": "{\"skill\": \"chat\", \"params\": {\"message\": \"Hello!\"}}"}]
      }
    }
  }'
```

To stream the reply, use `curl -N`, add `-H "Accept: text/event-stream"`, change the method to `SendStreamingMessage` and the skill to `chat_stream`.

---

## 📖 Code Comparison

### Google SDK Approach

```python
# ~377 lines (main.py) + llm_client.py + conversation.py + tools.py
# Custom LLM client, manual conversation memory, TaskUpdater plumbing
```

### A2A Lite Approach

```python
from a2a_lite import Agent
from a2a_lite.llm import openai_skill

agent = Agent(name="LLMAgent", description="AI assistant", version="1.0.0")

@agent.skill("chat")
@openai_skill(model="gpt-4o-mini", system_prompt="You are helpful.")
async def chat(message: str) -> str:
    ...  # handled by the decorator

# Streaming is one extra flag:
@agent.skill("chat_stream", streaming=True)
@openai_skill(model="gpt-4o-mini", streaming=True)
async def chat_stream(message: str) -> str:
    ...
```

---

## 🎯 How A2A Lite Simplifies LLM Integration

| Feature | Google SDK | A2A Lite |
|---------|------------|----------|
| **LLM Client** | Custom implementation | `@openai_skill` / `@anthropic_skill` |
| **Provider Switch** | `LLM_PROVIDER` env var | `LLM_PROVIDER` env var |
| **Streaming** | Manual SSE + TaskUpdater | `streaming=True` |
| **Wiring** | DefaultRequestHandler + routes | `agent.run()` |

See [Google SDK version](../08_llm_integration_google/) for comparison.

**Note**: unlike the Google SDK example (which implements conversation
memory and tool calling by hand), the A2A Lite decorators cover the
single-shot LLM call. For memory/tools, compose them in your own skill
code or use the Google SDK example as reference.
