"""Check each official SDK example's standalone HTTP launcher."""

import os
import runpy
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import pytest


@pytest.mark.parametrize(
    ("example", "default_port"),
    [
        ("01_hello_world_google", 8787),
        ("02_calculator_google", 8788),
        ("03_file_handling_google", 8789),
        ("05_auth_google", 8790),
        ("06_streaming_google", 8791),
        ("08_llm_integration_google", 8792),
    ],
)
@pytest.mark.parametrize("port_override", [None, 9876], ids=["default", "custom-port"])
def test_sdk_listener(example, default_port, port_override):
    # The standalone demos reuse module names such as skills and auth.
    env = {**os.environ, "LLM_PROVIDER": "test"}
    env.pop("PORT", None)
    if port_override is not None:
        env["PORT"] = str(port_override)
    port = port_override or default_port
    result = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), str(port)],
        cwd=Path(__file__).parent / example,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr
    assert f"http://127.0.0.1:{port}/.well-known/agent-card.json" in result.stdout


if __name__ == "__main__":
    sys.path.insert(0, str(Path.cwd()))
    with patch("uvicorn.run") as serve:
        example_globals = runpy.run_path("main.py", run_name="__main__")
    port = int(sys.argv[1])
    serve.assert_called_once()
    assert serve.call_args.kwargs["host"] == "127.0.0.1"
    assert serve.call_args.kwargs["port"] == port
    interfaces = example_globals["AGENT_CARD"].supported_interfaces
    assert {interface.url for interface in interfaces} == {f"http://127.0.0.1:{port}/"}
