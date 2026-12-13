# Hello World with A2A Lite

The [agent](agent.py) registers one Python function. Change the greeting, pass a different name or add a second skill. The wrapper builds the agent card and handles the protocol.

## Try it without running a server

From the repository root, run `make setup` once. Then run

```sh
cd examples/python/01_hello_world_lite
../../../packages/python/.venv/bin/python - <<'PY'
from agent import agent
from a2a_lite import AgentTestClient

print(AgentTestClient(agent).call("greet", name="Ana").data)
PY
```

You should see `Hello, Ana!`. This uses the same handler as the HTTP example. No model key, database or Docker service is required.

## 🏗️ Architecture

```
Client Request → A2A Lite → Your Function → A2A Response
                     ↓
            Auto-generated Agent Card
```

A2A Lite handles all the protocol details for you:
- ✅ Automatic agent card generation
- ✅ JSON-RPC parsing and formatting
- ✅ Skill routing
- ✅ Input schema generation from type hints
- ✅ Error handling

---

## 🚀 Setup and Run

### Step 1: Create Virtual Environment

```bash
# From the repository root:
cd examples/python/01_hello_world_lite
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
```

### Step 2: Install Dependencies

```bash
pip install -r requirements.txt
```

### Step 3: Run the Agent

```bash
python agent.py
```

The agent will start on `http://127.0.0.1:8787`

---

## 🧪 Testing the Agent

### Test 1: Get Agent Card (Discovery)

```bash
curl http://127.0.0.1:8787/.well-known/agent-card.json
```

**Response excerpt:**
```json
{
  "name": "HelloAgent",
  "description": "A simple greeting agent using A2A Lite",
  "version": "1.0.0",
  "supportedInterfaces": [
    {
      "url": "http://127.0.0.1:8787",
      "protocolBinding": "JSONRPC",
      "protocolVersion": "1.0"
    }
  ],
  "skills": [
    {
      "id": "greet",
      "name": "greet",
      "description": "Greet someone by name.",
      "inputModes": ["application/json"],
      "outputModes": ["application/json"]
    }
  ]
}
```

The card also advertises HTTP+JSON and agent capabilities. Use `agent.get_tool_schemas()` to inspect the input schemas generated from type hints. Standard A2A v1.0 skills omit `inputSchema` and `outputSchema`.

### Test 2: Call the Greet Skill

```bash
curl -X POST http://127.0.0.1:8787/ \
  -H "Content-Type: application/json" \
  -H "A2A-Version: 1.0" \
  -d '{
    "jsonrpc": "2.0",
    "method": "SendMessage",
    "id": "1",
    "params": {
      "message": {
        "role": "ROLE_USER",
        "parts": [
          {
            "text": "{\"skill\": \"greet\", \"params\": {\"name\": \"World\"}}"
          }
        ],
        "messageId": "msg-1"
      }
    }
  }'
```

**Expected Response:**
```json
{
  "jsonrpc": "2.0",
  "id": "1",
  "result": {
    "message": {
      "role": "ROLE_AGENT",
      "parts": [
        {
          "text": "Hello, World!"
        }
      ],
      "messageId": "msg-resp-1"
    }
  }
}
```

### Test 3: Run Unit Tests (No HTTP Required!)

```bash
python test_agent.py
```

A2A Lite includes a `TestClient` that tests agents without starting an HTTP server:

```python
from a2a_lite import AgentTestClient

client = AgentTestClient(agent)
result = client.call("greet", name="World")
assert result.data == "Hello, World!"
```

---

## How the example works

`@agent.skill()` registers the function under its Python name, `greet`. The argument annotation describes the input for the tool schema. The function still works on its own. Run `from agent import greet` in Python and try `greet("Ana")`. For a handler that awaits other work, use `async def`.

## Compare the SDK and the wrapper

Open the [official SDK example](../01_hello_world_google/main.py) to see the agent card, executor and routes that Lite sets up for you. Both examples expose a greeting skill.

## 🎯 Key Benefits of A2A Lite

### 1. **Progressive Complexity**
Start simple, add features as needed:

```python
# Level 1: Basic
@agent.skill()
def greet(name: str) -> str:
    return f"Hello, {name}!"

# Level 2: Pydantic models
from pydantic import BaseModel

class User(BaseModel):
    name: str
    email: str

@agent.skill("create_user")
async def create_user(user: User) -> dict:
    return {"id": 1, "name": user.name}

# Level 3: Middleware
@agent.middleware
async def log_calls(ctx, next):
    print(f"Calling: {ctx.skill}")
    return await next()
```

### 2. **Input schemas and validation**

The annotation `name: str` describes the expected input in the tool schema. A2A Lite passes primitive JSON values to the handler without automatically checking or converting them against annotations such as `str` and `int`. For example, sending `{"name": 42}` to this skill produces `Hello, 42!` because the f-string formats the number.

For runtime validation, check values in the skill or group them in a Pydantic model. Here `StrictInt` rejects a numeric string such as `"2"` when Lite constructs the model from the `numbers` object.

```python
from pydantic import BaseModel, StrictInt

class Numbers(BaseModel):
    a: StrictInt
    b: StrictInt

@agent.skill("add")
async def add(numbers: Numbers) -> int:
    return numbers.a + numbers.b

# Call with {"skill": "add", "params": {"numbers": {"a": 2, "b": 3}}}
```

### 3. **Built-in Testing**

```python
from a2a_lite import AgentTestClient

client = AgentTestClient(agent)

# Test without HTTP
result = client.call("greet", name="World")
assert result.data == "Hello, World!"

# Get agent card
card = client.get_agent_card()
assert "greet" in client.list_skills()
```

## Next steps

Try the [calculator](../02_calculator_lite/) for multiple skills, then [file handling](../03_file_handling_lite/) or [authentication](../05_auth_lite/). For protocol coverage, see the [feature matrix](../../../README.md#feature-matrix).

If port 8787 is busy, change the last line of `agent.py` to `agent.run(host="127.0.0.1", port=8788)`. Use the same port when calling the agent.
