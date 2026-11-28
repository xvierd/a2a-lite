"""Loopback browser client for the A2A Lite demos."""

import json
import logging
from asyncio import Lock, gather
from contextlib import AsyncExitStack, aclosing
from pathlib import Path
from secrets import token_hex
from typing import TypeVar

import uvicorn
from a2a_lite import AgentNetwork, ClientConfig
from a2a_lite.errors import RemoteAgentError
from pydantic import BaseModel, ConfigDict, Field
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .approval import COMPLETE, SKILL, WAITING, Decision, Draft, create_approval_agent, review_snapshot

STATIC = Path(__file__).with_name("static")
logger = logging.getLogger(__name__)
Model = TypeVar("Model", bound=BaseModel)


class Negotiation(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, allow_inf_nan=False)

    item: str = Field(min_length=1, max_length=80)
    opening_price: float = Field(ge=0.01, le=1_000_000)
    budget: float = Field(ge=0.01, le=1_000_000)


async def read_body(request: Request, model: type[Model]) -> Model:
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise HTTPException(415, "Send a JSON request.")
    try:
        return model.model_validate(await request.json())
    except ValueError as exc:
        raise HTTPException(422, "Check the form fields and try again.") from exc


def call_event(source: str, target: str, endpoint: str, method: str, params: dict, *, skill: str = "") -> dict:
    return {
        "type": "call",
        "source": source,
        "target": target,
        "endpoint": endpoint,
        "method": method,
        "skill": skill,
        "params": params,
    }


def create_app(network: AgentNetwork, urls: dict[str, str]) -> Starlette:
    approval_lock = Lock()

    async def home(request: Request):
        return FileResponse(STATIC / "negotiation.html", headers={"Cache-Control": "no-cache"})

    async def approval_page(request: Request):
        return FileResponse(STATIC / "approval.html", headers={"Cache-Control": "no-cache"})

    async def card(request: Request):
        name = request.path_params["name"]
        if name not in urls:
            raise HTTPException(404, "Agent card not found.")
        return RedirectResponse(f"{urls[name].rstrip('/')}/.well-known/agent-card.json")

    async def start_negotiation(request: Request):
        params = (await read_body(request, Negotiation)).model_dump()

        async def events():
            call = call_event(
                "Demo server", "Review agent", urls["review"], "SendStreamingMessage", params, skill="negotiate_live"
            )
            yield json.dumps(call) + "\n"
            try:
                async with aclosing(network.stream("review", "negotiate_live", **params)) as replies:
                    async for message in replies:
                        yield message.strip() + "\n"
            except Exception:
                logger.exception("Negotiation stream failed")
                yield (
                    json.dumps(
                        {"type": "error", "message": "The A2A stream was interrupted. Run the negotiation again."}
                    )
                    + "\n"
                )

        return StreamingResponse(
            events(),
            media_type="application/x-ndjson",
            headers={"Cache-Control": "no-store"},
        )

    async def read_task(task_id):
        try:
            task = await network.get_task("approval", task_id)
        except RemoteAgentError as exc:
            if exc.code == -32001:
                raise HTTPException(404, "This review could not be found. Start a new review.") from exc
            raise
        event = call_event("Demo server", "Document review agent", urls["approval"], "GetTask", {"id": task_id})
        event["response"] = task
        return task, event

    async def start_approval(request: Request):
        params = (await read_body(request, Draft)).model_dump()
        handle = await network.call("approval", SKILL, return_handle=True, **params)
        task, get_event = await read_task(handle.task_id)
        send_event = call_event(
            "Demo server", "Document review agent", urls["approval"], "SendMessage", params, skill=SKILL
        )
        return JSONResponse({"task": review_snapshot(task), "calls": [send_event, get_event]}, status_code=201)

    async def get_approval(request: Request):
        task, event = await read_task(str(request.path_params["task_id"]))
        return JSONResponse({"task": review_snapshot(task), "calls": [event]}, headers={"Cache-Control": "no-store"})

    async def decide_approval(request: Request):
        params = (await read_body(request, Decision)).model_dump()
        task_id = str(request.path_params["task_id"])
        async with approval_lock:
            task, event = await read_task(task_id)
            state = task["status"]["state"]
            if state == COMPLETE:
                return JSONResponse({"task": review_snapshot(task), "calls": [event]})
            if state != WAITING:
                raise HTTPException(409, "This review is unavailable for a decision.")
            await network.continue_task("approval", task_id, SKILL, context_id=task["contextId"], **params)
            task, final_event = await read_task(task_id)
        send_event = call_event(
            "Human via demo server",
            "Document review agent",
            urls["approval"],
            "SendMessage",
            {"message": {"taskId": task_id, "contextId": task["contextId"]}, **params},
            skill=SKILL,
        )
        return JSONResponse({"task": review_snapshot(task), "calls": [event, send_event, final_event]})

    return Starlette(
        routes=[
            Route("/", home),
            Route("/approval", approval_page),
            Route("/api/negotiations", start_negotiation, methods=["POST"]),
            Route("/api/approvals", start_approval, methods=["POST"]),
            Route("/api/approvals/{task_id:uuid}", get_approval),
            Route("/api/approvals/{task_id:uuid}/decision", decide_approval, methods=["POST"]),
            Route("/cards/{name}", card),
            Mount("/static", StaticFiles(directory=STATIC), name="static"),
        ]
    )


async def serve(create_proposal_agent, create_review_agent, port: int):
    async with AsyncExitStack() as stack:
        proposal = await stack.enter_async_context(await create_proposal_agent(delay=0.62).start())
        review = await stack.enter_async_context(await create_review_agent(proposal.url).start())
        token = token_hex(24)
        approval = await stack.enter_async_context(await create_approval_agent(token).start())
        network = AgentNetwork()
        network.add("review", review.url)
        network.add("approval", approval.url, client_config=ClientConfig(headers={"X-API-Key": token}))
        review_card, approval_card = await gather(network.discover("review"), network.discover("approval"))
        app = create_app(network, {"proposal": proposal.url, "review": review_card.url, "approval": approval_card.url})
        server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port))
        await server.serve()
