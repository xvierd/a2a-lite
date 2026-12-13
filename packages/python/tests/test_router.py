"""Discover the router and call the SDK transports at the advertised URLs."""

import asyncio
import json
import socket
from contextlib import asynccontextmanager, nullcontext
from uuid import uuid4

import httpx
import pytest
import uvicorn

from a2a_lite import Agent, Router, RuntimeConfig
from a2a_lite.auth import APIKeyAuth
from a2a_lite.orchestration import discover

CARD = "/.well-known/agent-card.json"
VERSION = {"A2A-Version": "1.0"}


def message(skill, **params):
    return {
        "message": {
            "messageId": uuid4().hex,
            "role": "ROLE_USER",
            "parts": [{"text": json.dumps({"skill": skill, "params": params})}],
        }
    }


def rpc(params, method="SendMessage"):
    return {"jsonrpc": "2.0", "id": "request", "method": method, "params": params}


@asynccontextmanager
async def embedded(router):
    app = router.build_app("agents.example", 8123)
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test", follow_redirects=False, headers=VERSION
        ) as client,
    ):
        yield client


@asynccontextmanager
async def serve(router):
    """Start the real ASGI listener and let discovery resolve its ephemeral port."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        host, port = sock.getsockname()
        origin = f"http://{host}:{port}"
        server = uvicorn.Server(uvicorn.Config(router.build_app(host, 0), log_level="error"))
        server.capture_signals = nullcontext
        running = asyncio.create_task(server.serve(sockets=[sock]))
        try:
            while not server.started:
                if running.done():
                    await running
                    pytest.fail("Router did not start")
                await asyncio.sleep(0.01)
            async with httpx.AsyncClient(base_url=origin, follow_redirects=False, headers=VERSION) as client:
                yield client
        finally:
            server.should_exit = True
            await running


async def test_discover_then_send_to_both_interfaces_over_http():
    router = Router()
    seen = []

    def mount(prefix, name, key):
        agent = Agent(name, name, auth=APIKeyAuth(keys=[key]), url="https://standalone.example")

        @agent.middleware
        async def record(ctx, next_handler):
            seen.append((name, ctx.skill))
            return await next_handler()

        @agent.skill("find")
        async def find(city: str):
            return f"{name} in {city}"

        router.mount(prefix, agent)
        return agent

    weather = mount("weather/", "Weather", "secret")
    mount("/travel/hotels", "Hotels", "other")
    async with serve(router) as client:
        origin = str(client.base_url).rstrip("/")
        for prefix in ("", "/weather", "/travel/hotels"):
            card = await discover(origin + prefix)
            assert card.url == origin + prefix
            interfaces = {item["protocolBinding"]: item["url"] for item in card.raw["supportedInterfaces"]}
            assert interfaces == {"JSONRPC": card.url, "HTTP+JSON": card.url}
            if not prefix:
                assert [s["id"] for s in card.skills] == ["weather/find", "travel/hotels/find"]
                assert "weather/apiKey" in card.skills[0]["securityRequirements"][0]["schemes"]
                assert "apiKeySecurityScheme" in card.raw["securitySchemes"]["weather/apiKey"]
            else:
                assert [s["id"] for s in card.skills] == ["find"]
                assert "apiKeySecurityScheme" in card.raw["securitySchemes"]["apiKey"]

            for skill in card.skills:
                hotels = "hotels" in (prefix or skill["id"])
                key = "other" if hotels else "secret"
                expected = "Hotels in Malmö" if hotels else "Weather in Malmö"
                body = message(skill["id"], city="Malmö")
                for binding, url in interfaces.items():
                    jsonrpc = binding == "JSONRPC"
                    endpoint = url if jsonrpc else url + "/message:send"
                    data = rpc(body) if jsonrpc else body
                    media = "application/json" if jsonrpc else "application/a2a+json"
                    headers = {"Content-Type": media}
                    assert (await client.post(endpoint, json=data, headers=headers)).status_code == 401
                    response = await client.post(endpoint, json=data, headers={**headers, "X-API-Key": key})
                    assert response.status_code == 200
                    assert response.headers["content-type"].startswith(media)
                    result = response.json()["result"] if jsonrpc else response.json()
                    assert result["message"]["parts"] == [{"text": expected}]
    assert seen.count(("Weather", "find")) == seen.count(("Hotels", "find")) == 4
    assert weather.build_agent_card().supported_interfaces[0].url == "https://standalone.example"


@pytest.mark.parametrize("prefix", ["", "/weather"])
@pytest.mark.parametrize("binding", ["JSONRPC", "HTTP+JSON"])
async def test_stream_and_read_task_only_through_its_owner(prefix, binding):
    agent = Agent("Weather", "Forecast", auth=APIKeyAuth(keys=["alice", "bob"]))
    other = Agent("Hotels", "Hotels", auth=APIKeyAuth(keys=["alice"]))
    router = Router()

    release = asyncio.Event()

    @agent.skill("forecast", streaming=True)
    async def forecast():
        yield "sunny"
        await release.wait()
        yield "cloudy"

    router.mount("/weather", agent)
    router.mount("/hotels", other)
    async with serve(router) as client:
        card = (await client.get(prefix + CARD)).json()
        assert card["capabilities"]["streaming"]
        url = next(item["url"] for item in card["supportedInterfaces"] if item["protocolBinding"] == binding)
        params = message(card["skills"][0]["id"])
        body = rpc(params, "SendStreamingMessage") if binding == "JSONRPC" else params
        endpoint = url if binding == "JSONRPC" else url + "/message:stream"
        assert (await client.post(endpoint, json=body)).status_code == 401
        headers = {"X-API-Key": "alice"}
        events = []
        try:
            async with client.stream("POST", endpoint, json=body, headers=headers, timeout=3) as response:
                assert response.status_code == 200
                assert response.headers["content-type"].startswith("text/event-stream")
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        event = json.loads(line[5:])
                        events.append(event["result"] if binding == "JSONRPC" else event)
                        # The second chunk cannot be produced before the first reaches the client.
                        if "sunny" in line:
                            release.set()
            assert release.is_set() and "cloudy" in json.dumps(events)
        finally:
            release.set()
        assert events[-1]["statusUpdate"]["status"]["state"] == "TASK_STATE_COMPLETED"
        task_id = events[0]["task"]["id"]
        query = rpc({"id": task_id}, "GetTask")
        assert (await client.post("/weather", json=query, headers=headers)).json()["result"]["id"] == task_id
        assert (await client.get(f"/weather/tasks/{task_id}", headers=headers)).status_code == 200
        assert (await client.post("/hotels", json=query, headers=headers)).json()["error"]["code"] == -32001
        assert (await client.get(f"/weather/tasks/{task_id}", headers={"X-API-Key": "bob"})).status_code == 404
        assert (await client.post("/", json=query, headers=headers)).json()["error"]["code"] == -32601


async def test_mounts_share_one_lifespan_and_accept_both_slash_forms():
    agent = Agent("Agent", "Lifecycle")
    events = []
    agent.on_startup(lambda: events.append("started"))
    agent.on_shutdown(lambda: events.append("closed"))

    @agent.skill("check")
    async def check():
        return "ready"

    router = Router()
    router.mount("/agent", agent)
    async with embedded(router) as client:
        assert (await client.get("/agent/health/ready")).json() == {"ready": True}
        for prefix in ("", "/agent"):
            card = (await client.get(prefix + CARD)).json()
            assert {i["url"] for i in card["supportedInterfaces"]} == {"http://agents.example:8123" + prefix}
        for path in ("/", "/agent", "/agent/"):
            response = await client.post(path, json=rpc(message("check")))
            assert response.status_code == 200
            assert response.json()["result"]["message"]["parts"] == [{"text": "ready"}]
        assert events == ["started"]
    assert events == ["started", "closed"]


async def test_startup_failure_closes_earlier_children():
    events = []
    first, second = Agent("First", "First"), Agent("Second", "Second")
    first.on_shutdown(lambda: events.append("closed"))

    @second.on_startup
    async def fail():
        raise RuntimeError("startup failed")

    router = Router()
    router.mount("first", first)
    router.mount("second", second)
    with pytest.raises(RuntimeError, match="startup failed"):
        async with embedded(router):
            pytest.fail("Broken child became ready")
    assert events == ["closed"]


async def test_no_fallback_for_ambiguous_requests_or_oversized_input():
    router = Router()
    calls = []
    for name, limit in (("one", 256), ("two", 1024)):
        agent = Agent(name, name, runtime=RuntimeConfig(max_request_bytes=limit))

        @agent.skill("echo")
        async def echo(text: str = ""):
            calls.append(text)
            return text

        router.mount(name, agent)

    async with embedded(router) as client:
        ambiguous = message("one/echo")
        ambiguous["message"]["parts"] += message("two/echo")["message"]["parts"]
        for body in (message("echo"), message("unknown/echo"), ambiguous, {}):
            assert (await client.post("/", json=rpc(body))).json()["error"]["code"] == -32602
            response = await client.post("/message:send", json=body)
            assert response.status_code == 400 and response.json()["error"]["status"] == "INVALID_ARGUMENT"
        assert (await client.post("/", json=rpc(message("one/echo", text="x" * 300)))).status_code == 413
        assert (await client.post("/", json=rpc(message("two/echo", text="x" * 2000)))).status_code == 413
        assert not calls


def test_reject_ambiguous_or_nonliteral_mounts():
    router = Router()
    assert router.build_merged_card()["supportedInterfaces"] == []
    weather = Agent("Weather", "Forecast")
    router.mount("weather", weather)
    with pytest.raises(ValueError):
        router.mount("alias", weather)
    for prefix in ("/", "weather/", "/weather/alerts", "/../weather", "/:agent", "/.well-known", "/{path}"):
        with pytest.raises(ValueError):
            router.mount(prefix, Agent("Other", "Invalid"))
