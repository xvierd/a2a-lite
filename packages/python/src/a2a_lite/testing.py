"""
Testing utilities for A2A Lite agents.

Makes testing agents as simple as:

    from a2a_lite.testing import AgentTestClient

    def test_my_agent():
        client = AgentTestClient(agent)
        result = client.call("greet", name="World")
        assert result == "Hello, World!"
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any
from uuid import uuid4


@dataclass
class TestResult:
    """
    Structured result from a test client call.

    Provides multiple ways to access the result:
    - .data — parsed Python object (dict, list, int, str, etc.)
    - .text — raw text string
    - .json() — parse text as JSON (raises on invalid JSON)
    - .raw_response — the full A2A response dict
    """

    __test__ = False  # Helper class imported into pytest modules.

    _data: Any
    _text: str
    raw_response: dict[str, Any]

    @property
    def data(self) -> Any:
        """The parsed result value."""
        return self._data

    @property
    def text(self) -> str:
        """The raw text representation."""
        return self._text

    def json(self) -> Any:
        """Parse the text as JSON."""
        return json.loads(self._text)

    def __eq__(self, other: Any) -> bool:
        """Allow direct comparison with the data value for convenience."""
        if isinstance(other, TestResult):
            return self._data == other._data
        return self._data == other

    def __repr__(self) -> str:
        return f"TestResult(data={self._data!r})"


class AgentTestClient:
    """
    Simple test client for A2A Lite agents.

    Example:
        agent = Agent(name="Test", description="Test")

        @agent.skill("add")
        async def add(a: int, b: int) -> int:
            return a + b

        # In your test
        client = AgentTestClient(agent)
        assert client.call("add", a=2, b=3) == 5
    """

    def __init__(self, agent, headers: dict[str, str] | None = None):
        """
        Create a test client for an agent.

        Args:
            agent: The A2A Lite Agent instance to test
            headers: Optional HTTP headers sent with every request
                (e.g. auth headers for authenticated agents)
        """
        self.agent = agent
        self.headers = dict(headers or {})
        self._app = None
        self._client = None

    def _get_client(self):
        """Lazily create the test client."""
        if self._client is None:
            from starlette.testclient import TestClient as StarletteTestClient

            self._app = self.agent.get_app()
            self._client = StarletteTestClient(self._app)
        return self._client

    def __enter__(self):
        self._get_client().__enter__()
        return self

    def __exit__(self, *args):
        if self._client is not None:
            self._client.__exit__(*args)
            self._client = None

    def call(self, skill: str, **params) -> Any:
        """
        Call a skill and return the result.

        Args:
            skill: Name of the skill to call
            **params: Parameters to pass to the skill

        Returns:
            The skill's return value (parsed from JSON if possible)

        Example:
            result = client.call("greet", name="World")
        """
        client = self._get_client()

        message = json.dumps({"skill": skill, "params": params})
        request_body = {
            "jsonrpc": "2.0",
            "method": "SendMessage",
            "id": uuid4().hex,
            "params": {
                "message": {
                    "role": "ROLE_USER",
                    "parts": [{"text": message}],
                    "messageId": uuid4().hex,
                }
            },
        }

        request_headers = {"A2A-Version": "1.0", **self.headers}
        response = client.post("/", json=request_body, headers=request_headers)
        response.raise_for_status()
        data = response.json()

        # Extract the actual result from A2A response
        return self._extract_result(data)

    def _extract_result(self, response: dict) -> TestResult:
        """Extract the skill result from A2A response."""
        if "error" in response:
            raise TestClientError(response["error"])

        result = response.get("result", {})

        # A2A v1.0: result.message.parts (tolerate bare result.parts too)
        candidates = []
        if isinstance(result.get("message"), dict):
            candidates.append(result["message"])
        if "parts" in result:
            candidates.append(result)
        task = result.get("task", {})
        candidates.extend(task.get("artifacts", []))
        if not task.get("artifacts") and task.get("status", {}).get("message"):
            candidates.append(task["status"]["message"])

        for candidate in candidates:
            for part in candidate.get("parts", []):
                if "text" in part:
                    text = part.get("text", "")
                    # Try to parse as JSON
                    try:
                        data = json.loads(text)
                    except json.JSONDecodeError:
                        data = text
                    return TestResult(_data=data, _text=text, raw_response=response)

        return TestResult(_data=result, _text=json.dumps(result), raw_response=response)

    def get_agent_card(self) -> dict[str, Any]:
        """
        Fetch the agent card.

        Returns:
            The agent card as a dictionary
        """
        client = self._get_client()
        response = client.get("/.well-known/agent-card.json")
        response.raise_for_status()
        return response.json()

    def list_skills(self) -> list[str]:
        """
        Get list of available skill names.

        Returns:
            List of skill names
        """
        card = self.get_agent_card()
        return [s.get("name", s.get("id")) for s in card.get("skills", [])]

    def stream(self, skill: str, **params) -> list[Any]:
        """
        Call a streaming skill and collect all results.

        .. warning::
            This method calls the handler directly and does **not** exercise
            middleware, auth, or the event queue. A full-pipeline streaming
            test would require SSE client support, which is out of scope for
            this utility.

        Args:
            skill: Name of the skill to call
            **params: Parameters to pass to the skill

        Returns:
            List of all streamed values

        Example:
            results = client.stream("count", limit=3)
            assert len(results) == 3
        """
        import asyncio

        # Access skills directly from agent
        skill_def = self.agent._skills.get(skill)

        if not skill_def:
            raise TestClientError(f"Unknown skill: {skill}")

        # Call handler directly and collect results
        results = []

        async def run_handler():
            handler = skill_def.handler
            gen = handler(**params)

            # Handle both async and sync generators
            if hasattr(gen, "__anext__"):
                async for value in gen:
                    results.append(value)
            elif hasattr(gen, "__next__"):
                for value in gen:
                    results.append(value)
            else:
                # Not a generator, just a coroutine
                result = await gen
                results.append(result)

        # Handle both sync and async calling contexts
        try:
            asyncio.get_running_loop()
            # Already in an async context — run in a separate thread
            import concurrent.futures

            with concurrent.futures.ThreadPoolExecutor(1) as pool:
                pool.submit(asyncio.run, run_handler()).result()
        except RuntimeError:
            # No running loop — safe to use asyncio.run()
            asyncio.run(run_handler())
        return results


class TestClientError(Exception):
    """Error from test client."""

    __test__ = False


# Async version for async tests
class AsyncAgentTestClient:
    """
    Async test client for A2A Lite agents.

    Example:
        async def test_my_agent():
            client = AsyncAgentTestClient(agent)
            result = await client.call("greet", name="World")
            assert result == "Hello, World!"
    """

    def __init__(self, agent, headers: dict[str, str] | None = None):
        self.agent = agent
        self.headers = dict(headers or {})
        self._app = None
        self._client = None
        self._lifespan = None

    async def _get_client(self):
        """Lazily create the async test client."""
        if self._client is None:
            import httpx

            self._app = self.agent.get_app()
            self._lifespan = self._app.router.lifespan_context(self._app)
            await self._lifespan.__aenter__()
            self._client = httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self._app),
                base_url="http://testserver",
            )
        return self._client

    async def call(self, skill: str, **params) -> Any:
        """
        Call a skill and return the result.

        Args:
            skill: Name of the skill to call
            **params: Parameters to pass to the skill

        Returns:
            The skill's return value
        """
        client = await self._get_client()

        message = json.dumps({"skill": skill, "params": params})
        request_body = {
            "jsonrpc": "2.0",
            "method": "SendMessage",
            "id": uuid4().hex,
            "params": {
                "message": {
                    "role": "ROLE_USER",
                    "parts": [{"text": message}],
                    "messageId": uuid4().hex,
                }
            },
        }

        request_headers = {"A2A-Version": "1.0", **self.headers}
        response = await client.post("/", json=request_body, headers=request_headers)
        response.raise_for_status()
        data = response.json()

        return self._extract_result(data)

    def _extract_result(self, response: dict) -> TestResult:
        """Extract the skill result from A2A response."""
        if "error" in response:
            raise TestClientError(response["error"])

        result = response.get("result", {})

        # A2A v1.0: result.message.parts (tolerate bare result.parts too)
        candidates = []
        if isinstance(result.get("message"), dict):
            candidates.append(result["message"])
        if "parts" in result:
            candidates.append(result)
        task = result.get("task", {})
        candidates.extend(task.get("artifacts", []))
        if not task.get("artifacts") and task.get("status", {}).get("message"):
            candidates.append(task["status"]["message"])

        for candidate in candidates:
            for part in candidate.get("parts", []):
                if "text" in part:
                    text = part.get("text", "")
                    try:
                        data = json.loads(text)
                    except json.JSONDecodeError:
                        data = text
                    return TestResult(_data=data, _text=text, raw_response=response)

        return TestResult(_data=result, _text=json.dumps(result), raw_response=response)

    async def close(self):
        """Close the client."""
        if self._client:
            await self._client.aclose()
            self._client = None
        if self._lifespan is not None:
            await self._lifespan.__aexit__(None, None, None)
            self._lifespan = None

    async def __aenter__(self) -> AsyncAgentTestClient:
        """Enter async context manager."""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> None:
        """Exit async context manager, ensuring cleanup."""
        await self.close()
