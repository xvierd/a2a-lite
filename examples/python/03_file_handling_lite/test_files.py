"""Send A2A 1.0 file parts through the app without opening a port."""

import base64
import json

from agent import agent
from starlette.testclient import TestClient

from a2a_lite import FilePart


def send_message(skill: str, upload: FilePart | None = None, **params) -> dict:
    parts = [{"text": json.dumps({"skill": skill, "params": params})}]
    if upload is not None:
        parts.append(upload.to_a2a())

    with TestClient(agent.get_app()) as client:
        response = client.post(
            "/",
            headers={"A2A-Version": "1.0"},
            json={
                "jsonrpc": "2.0",
                "method": "SendMessage",
                "id": "1",
                "params": {"message": {"messageId": "msg-1", "role": "ROLE_USER", "parts": parts}},
            },
        )
    response.raise_for_status()
    (part,) = response.json()["result"]["message"]["parts"]
    return part


def test_analyze_uploaded_text():
    text = "Hello, this is a test file for A2A protocol."
    upload = FilePart(name="test_file.txt", data=text.encode(), mime_type="text/plain")
    part = send_message("analyze", upload)
    assert json.loads(part["text"]) == {
        "filename": "test_file.txt",
        "mime_type": "text/plain",
        "size_bytes": 44,
        "line_count": 1,
        "word_count": 9,
        "character_count": 44,
        "preview": text,
    }


def test_convert_to_upper_returns_native_file():
    upload = FilePart(name="greeting.txt", data="¡Hola, día!".encode(), mime_type="text/plain")
    part = send_message("convert_to_upper", upload)
    assert part["filename"] == "greeting_upper.txt"
    assert part["mediaType"] == "text/plain"
    assert base64.b64decode(part["raw"], validate=True) == "¡HOLA, DÍA!".encode()


def test_generate_report_without_upload():
    part = send_message("generate_report", format="csv")
    assert part["filename"] == "report.csv"
    assert part["mediaType"] == "text/csv"
    assert base64.b64decode(part["raw"], validate=True).splitlines() == [
        b"name,value",
        b"Item1,100",
        b"Item2,200",
        b"Item3,300",
    ]
