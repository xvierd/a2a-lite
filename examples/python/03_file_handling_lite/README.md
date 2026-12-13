# File Handling - A2A Lite (Python)

> **File upload and processing agent using A2A Lite.**

This agent analyzes UTF-8 text, converts it to uppercase and generates reports. It uses A2A Lite 1.4.0 or later to receive and return native A2A file parts.

---

## 📁 Files Overview

| File | Purpose |
|------|---------|
| `agent.py` | File processing agent |
| `requirements.txt` | Dependencies |
| `test_files.py` | In-memory JSON-RPC requests and file response checks |

---

## 🚀 Quick Start

```bash
# From the repository root:
cd examples/python/03_file_handling_lite
python -m venv venv
source venv/bin/activate
python -m pip install -e ../../../packages/python
python agent.py
```

To use the published package, install it with `python -m pip install -r requirements.txt` in place of the editable install.

---

## 🧪 Testing

### Upload and Analyze a File

This agent offers three skills. The first part contains a JSON string that selects `analyze`. The second carries the file bytes as base64 in `raw`, together with `filename` and `mediaType`. Lite binds the file to `file: FilePart`, so `params` stays empty.

```bash
curl -X POST http://localhost:8789/ \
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
          {"text": "{\"skill\":\"analyze\",\"params\":{}}"},
          {
            "raw": "SGVsbG8sIHRoaXMgaXMgYSB0ZXN0IGZpbGUgZm9yIEEyQSBwcm90b2NvbC4=",
            "filename": "test_file.txt",
            "mediaType": "text/plain"
          }
        ],
        "messageId": "msg-1"
      }
    }
  }'
```

The sample contains `Hello, this is a test file for A2A protocol.` with no trailing newline. Parse the JSON string in `result.message.parts[0].text` to see 44 bytes, 9 words and 1 line.

### Receive a file

Change `analyze` to `convert_to_upper` in the text part and keep the same file part. The response in `result.message.parts[0]` contains the uppercase bytes as base64.

```json
{
  "raw": "SEVMTE8sIFRISVMgSVMgQSBURVNUIEZJTEUgRk9SIEEyQSBQUk9UT0NPTC4=",
  "filename": "test_file_upper.txt",
  "mediaType": "text/plain"
}
```

The `generate_report` skill only needs a text part. For CSV, send `{"skill":"generate_report","params":{"format":"csv"}}` as its text.

Run `python -m pytest -q test_files.py` with pytest installed to exercise all three skills in memory.

---

## 📖 Key Concepts

### FilePart Abstraction

A2A Lite provides `FilePart` to handle file uploads:

```python
from a2a_lite import FilePart

@agent.skill("analyze")
async def analyze(file: FilePart) -> dict:
    data = await file.read_bytes()
    content = data.decode("utf-8")

    return {
        "filename": file.name,
        "size_bytes": len(data),
        "preview": content[:200]
    }
```

### Creating File Responses

```python
from a2a_lite import FilePart

@agent.skill("generate")
async def generate() -> FilePart:
    content = b"Generated file content..."
    return FilePart(name="output.txt", data=content)
```

---

## 🔍 Comparison with Google SDK

| Task | Google SDK | A2A Lite |
|------|------------|----------|
| File Parsing | Manual base64 decode | `file.read_*()` methods |
| MIME Type Handling | Manual | `file.mime_type` carries the supplied `mediaType` |
| File Response | Manual part construction | Return `FilePart` directly |

See [Google SDK version](../03_file_handling_google/) for comparison.
