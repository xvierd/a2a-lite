"""Serve several agents on one Starlette server.

    router = Router()
    router.mount("/weather", weather)
    router.mount("/hotels", hotels)
    router.run(port=8787)

GET /.well-known/agent-card.json advertises qualified skill IDs such as
``weather/forecast``. Send one text part containing
``{"skill":"weather/forecast","params":{"city":"Oslo"}}`` to the root JSON-RPC
interface (SendMessage or SendStreamingMessage) or append /message:send or
/message:stream to the HTTP+JSON interface. Attachments can accompany that
part. With one mount, its local skill IDs also work at the root.

GET /weather/.well-known/agent-card.json advertises the full child interface
at /weather, with local IDs such as ``forecast``. Use that interface for free
text and task operations, including tasks returned by root sends. The router
never searches other agents for a task. The router host and port determine
all advertised URLs, independent of an agent's standalone URL.
"""

from __future__ import annotations

import json
import re
from contextlib import AsyncExitStack, asynccontextmanager

import uvicorn
from google.protobuf.json_format import MessageToDict
from starlette.applications import Starlette
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse
from starlette.routing import BaseRoute, Route
from starlette.types import Receive, Scope, Send

from .agent import Agent, _authority_host, _display_host


def _base_url(host: str, port: int) -> str:
    return f"http://{_display_host(host)}:{port}"


class _MountedAgent:
    def __init__(self, agent: Agent, prefix: str, host: str, port: int) -> None:
        self.app = agent._build_app(host, port)
        runtime = self.app.state.runtime
        self.limit = runtime.state.config.max_request_bytes
        # Only the app's card changes. SDK 1.2.2 lacks the public accessor
        # for the card shared by discovery and the protocol handlers.
        self.card = getattr(runtime.handler, "agent_card", None) or runtime.handler._agent_card
        self.prefix = prefix
        self.host = host
        self.port = port
        self._set_url(port)

    def _set_url(self, port: int) -> None:
        for interface in self.card.supported_interfaces:
            interface.url = _base_url(self.host, port) + self.prefix

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        # ProtocolMiddleware checks the ASGI path itself for public discovery,
        # health and JSON-RPC. Starlette Mount only changes root_path.
        path = "/" + scope["path_params"].get("rest", "")
        if self.port == 0 and path == "/.well-known/agent-card.json" and scope.get("server"):
            self._set_url(scope["server"][1])
        local = dict(scope, path=path, root_path="", path_params={})
        local.pop("raw_path", None)
        await self.app(local, receive, send)


class _RootEndpoint:
    """Select exactly one existing child app and leave its response untouched."""

    def __init__(self, targets: dict[str, tuple[_MountedAgent, str]]) -> None:
        self.targets = targets
        self.limit = max(child.limit for child, _ in targets.values())

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        path = scope["path"].removeprefix(scope.get("root_path", ""))
        rpc = path == "/"
        body = bytearray()
        try:
            async for chunk in Request(scope, receive).stream():
                if len(body) + len(chunk) > self.limit:
                    await JSONResponse({"error": "Request size limit exceeded"}, status_code=413)(scope, receive, send)
                    return
                body.extend(chunk)
        except ClientDisconnect:
            return

        request_id = None
        try:
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError
            if rpc:
                if isinstance(payload.get("id"), (str, int)):
                    request_id = payload["id"]
                if payload.get("method") not in ("SendMessage", "SendStreamingMessage"):
                    error = {"code": -32601, "message": "Use the mounted agent URL for task operations"}
                    await JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": error})(scope, receive, send)
                    return
            params = payload["params"] if rpc else payload
            parts = params["message"]["parts"]
            # Reject ambiguous selections. The SDKs combine multiple text
            # parts differently. Preserve non-text parts and all other fields.
            (part,) = [p for p in parts if isinstance(p, dict) and "text" in p]
            call = json.loads(part["text"])
            child, name = self.targets[call["skill"]]
            if len(body) > child.limit:
                await JSONResponse({"error": "Request size limit exceeded"}, status_code=413)(scope, receive, send)
                return
            call["skill"] = name
            part["text"] = json.dumps(call, ensure_ascii=False, separators=(",", ":"))
            encoded = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        except (KeyError, TypeError, ValueError, RecursionError):
            message = "Expected one text part with a skill ID from the merged card"
            if rpc:
                error = {"code": -32602, "message": message}
                response = JSONResponse({"jsonrpc": "2.0", "id": request_id, "error": error})
            else:
                error = {"code": 400, "message": message, "status": "INVALID_ARGUMENT"}
                response = JSONResponse({"error": error}, status_code=400, media_type="application/a2a+json")
            await response(scope, receive, send)
            return

        # Replay just the rewritten request. Subsequent reads must still see
        # client disconnects, particularly while streaming SSE responses.
        delivered = False

        async def replay():
            nonlocal delivered
            if delivered:
                return await receive()
            delivered = True
            return {"type": "http.request", "body": encoded, "more_body": False}

        headers = [(key, value) for key, value in scope["headers"] if key.lower() != b"content-length"]
        headers.append((b"content-length", str(len(encoded)).encode()))
        await child(dict(scope, headers=headers, path_params={"rest": path.lstrip("/")}), replay, send)


class Router:
    """Route qualified skill IDs at the root and mount each full agent app once."""

    def __init__(self) -> None:
        self._mounts: list[tuple[str, Agent]] = []

    def mount(self, prefix: str, agent: Agent) -> None:
        """Register a distinct agent under a literal, non-overlapping URL path."""
        prefix = (prefix if prefix.startswith("/") else "/" + prefix).rstrip("/")
        segments = prefix[1:].split("/")
        if segments[0] == ".well-known" or any(
            segment in (".", "..") or not re.fullmatch(r"[\w.~-]+", segment, re.ASCII) for segment in segments
        ):
            raise ValueError(f"Invalid agent prefix: {prefix!r}")
        for path, other in self._mounts:
            if other is agent or (path + "/").startswith(prefix + "/") or (prefix + "/").startswith(path + "/"):
                raise ValueError(f"Agent or prefix already mounted: {prefix!r}")
        self._mounts.append((prefix, agent))

    def build_merged_card(self, host: str = "localhost", port: int = 8787) -> dict:
        """Describe the send endpoints, with per-skill security from each child."""
        skills = []
        schemes = {}
        streaming = False
        for prefix, agent in self._mounts:
            namespace = prefix[1:] + "/"
            card = MessageToDict(agent.build_agent_card(host, port))
            streaming |= card["capabilities"].get("streaming", False)
            for key, scheme in card.get("securitySchemes", {}).items():
                schemes[namespace + key] = scheme
            for skill in card.get("skills", []):
                requirements = skill.get("securityRequirements") or card.get("securityRequirements", [])
                skills.append(
                    {
                        **skill,
                        "id": namespace + skill["id"],
                        "description": f"[{agent.name}] {skill.get('description', '')}",
                        "inputModes": ["application/json"],
                        "securityRequirements": [
                            {"schemes": {namespace + key: value for key, value in req["schemes"].items()}}
                            for req in requirements
                        ],
                    }
                )

        base_url = _base_url(host, port)
        return {
            "name": " + ".join(agent.name for _, agent in self._mounts) or "Router",
            "description": "; ".join(agent.description for _, agent in self._mounts) or "Multi-agent router",
            "version": "1.0.0",
            "supportedInterfaces": [
                {"url": base_url, "protocolBinding": "JSONRPC", "protocolVersion": "1.0"},
                {"url": base_url, "protocolBinding": "HTTP+JSON", "protocolVersion": "1.0"},
            ]
            if skills
            else [],
            "capabilities": {"streaming": streaming, "pushNotifications": False},
            "securitySchemes": schemes,
            "defaultInputModes": ["application/json"],
            "defaultOutputModes": ["application/json"],
            "skills": skills,
        }

    def build_app(self, host: str = "localhost", port: int = 8787) -> Starlette:
        """Own child lifespans. Use port=0 to advertise the ASGI listener's port."""
        merged_card = self.build_merged_card(host, port)

        async def merged_card_handler(request: Request) -> JSONResponse:
            if port == 0 and request.scope.get("server"):
                for interface in merged_card["supportedInterfaces"]:
                    interface["url"] = _base_url(host, request.scope["server"][1])
            return JSONResponse(merged_card)

        routes: list[BaseRoute] = [Route("/.well-known/agent-card.json", endpoint=merged_card_handler)]
        children = []
        targets = {}
        for prefix, agent in self._mounts:
            child = _MountedAgent(agent, prefix, host, port)
            children.append(child.app)
            # Both /weather and /weather/ must accept POST without a redirect.
            routes.extend([Route(prefix, child), Route(prefix + "/{rest:path}", child)])
            for skill in child.card.skills:
                name = skill.id
                targets[f"{prefix[1:]}/{name}"] = (child, name)
                if len(self._mounts) == 1:
                    targets.setdefault(name, (child, name))
        if targets:
            root = _RootEndpoint(targets)
            routes.extend(Route(path, root, methods=["POST"]) for path in ("/", "/message:send", "/message:stream"))

        @asynccontextmanager
        async def lifespan(app):
            async with AsyncExitStack() as stack:
                for sub_app in children:
                    await stack.enter_async_context(sub_app.router.lifespan_context(sub_app))
                yield

        return Starlette(routes=routes, lifespan=lifespan)

    def run(self, host: str = "127.0.0.1", port: int = 8787, log_level: str = "info") -> None:
        """Start the HTTP server for all mounted agents on loopback by default."""
        print(f"Starting A2A Lite Router\nBind: {_authority_host(host)}:{port}")
        for prefix, agent in self._mounts:
            auth_status = agent._startup_auth(host, port, prefix)
            print(f"  {prefix} -> {agent.name} ({len(agent._skills)} skills) | Authentication: {auth_status}")
        uvicorn.run(self.build_app(host, port), host=host, port=port, log_level=log_level)
