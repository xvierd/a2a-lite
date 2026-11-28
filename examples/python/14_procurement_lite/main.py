"""Run the Gemini procurement demo on loopback."""

import argparse
import asyncio
import json
import logging
from contextlib import AsyncExitStack, aclosing
from pathlib import Path
from secrets import token_hex
from typing import Literal

import uvicorn
from a2a_lite import AgentNetwork, ClientConfig
from a2a_lite.errors import RemoteAgentError
from negotiation import COMPLETE, SKILL, WAITING, create_buyer, create_supplier, status_case, task_case
from pydantic import BaseModel, ConfigDict, Field
from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

HERE = Path(__file__).resolve().parent
SHARED = HERE.parents[2] / "packages/python/examples/live_demos/static"
logger = logging.getLogger(__name__)


class Brief(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    brief: str = Field(min_length=1, max_length=600)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Literal["approve", "decline"]


async def read_body(request: Request, schema):
    if request.headers.get("content-type", "").split(";", 1)[0] != "application/json":
        raise HTTPException(415, "Send a JSON request.")
    try:
        return schema.model_validate(await request.json())
    except ValueError as exc:
        raise HTTPException(422, "Check the form fields and try again.") from exc


def create_app(network: AgentNetwork, buyer_url: str, supplier_url: str) -> Starlette:
    approval_lock = asyncio.Lock()
    gateway_calls: dict[str, list] = {}

    def call(method: str, source: str, params: dict, skill: str = "") -> dict:
        return {"source": source, "method": method, "endpoint": buyer_url, "params": params, "skill": skill}

    def view(task_id: str, state: str, case: dict | None) -> dict:
        return {"id": task_id, "state": state, "case": case, "gateway_calls": gateway_calls.get(task_id, [])}

    async def read_task(task_id: str) -> dict:
        try:
            return await network.get_task("buyer", task_id)
        except RemoteAgentError as exc:
            if exc.code == -32001:
                raise HTTPException(404, "This negotiation could not be found. Start another negotiation.") from exc
            raise

    def record_read(raw: dict) -> None:
        task_id = raw["id"]
        event = call("GetTask", "Demo → Buyer", {"id": task_id})
        event["response"] = {"id": task_id, "contextId": raw["contextId"], "state": raw["status"]["state"]}
        calls = gateway_calls.setdefault(task_id, [])
        if not calls or calls[-1] != event:
            calls.append(event)

    async def home(request: Request):
        return FileResponse(HERE / "static/index.html", headers={"Cache-Control": "no-cache"})

    async def card(request: Request):
        role = request.path_params["role"]
        endpoints = {"buyer": buyer_url, "supplier": supplier_url}
        if role not in endpoints:
            raise HTTPException(404, "Agent card not found.")
        return RedirectResponse(f"{endpoints[role].rstrip('/')}/.well-known/agent-card.json")

    async def start(request: Request):
        params = (await read_body(request, Brief)).model_dump()

        async def events():
            task_id = ""
            try:
                async with aclosing(network.stream_events("buyer", SKILL, timeout=40, **params)) as stream:
                    async for event in stream:
                        if "task" in event:
                            task = event["task"]
                            task_id = task["id"]
                            gateway_calls[task_id] = [call("SendStreamingMessage", "Demo → Buyer", params, SKILL)]
                            update = view(task_id, task["status"]["state"], status_case(task["status"]))
                        elif "statusUpdate" in event:
                            status = event["statusUpdate"]["status"]
                            case = status_case(status)
                            if case is None or status["state"] != "TASK_STATE_WORKING":
                                continue
                            update = view(task_id, status["state"], case)
                        else:
                            continue
                        yield json.dumps(update) + "\n"

                raw = await read_task(task_id)
                record_read(raw)
                case = task_case(raw)
                if case is None:
                    raise RuntimeError("The buyer did not return a negotiation result.")
                yield json.dumps(view(task_id, raw["status"]["state"], case)) + "\n"
            except Exception:
                logger.exception("Negotiation stream failed")
                yield json.dumps({"error": "The A2A negotiation stopped. Try starting another negotiation."}) + "\n"

        return StreamingResponse(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    async def snapshot(request: Request):
        raw = await read_task(str(request.path_params["task_id"]))
        record_read(raw)
        return JSONResponse(
            view(raw["id"], raw["status"]["state"], task_case(raw)),
            headers={"Cache-Control": "no-store"},
        )

    async def approve(request: Request):
        params = (await read_body(request, Decision)).model_dump()
        task_id = str(request.path_params["task_id"])
        async with approval_lock:
            raw = await read_task(task_id)
            state = raw["status"]["state"]
            if state == WAITING:
                await network.continue_task("buyer", task_id, SKILL, context_id=raw["contextId"], **params)
                gateway_calls.setdefault(task_id, []).append(
                    call(
                        "SendMessage",
                        "Human via Demo → Buyer",
                        {"taskId": task_id, "contextId": raw["contextId"], **params},
                        SKILL,
                    )
                )
                raw = await read_task(task_id)
            elif state != COMPLETE:
                raise HTTPException(409, "This task is not awaiting a decision.")
            record_read(raw)
        return JSONResponse(view(task_id, raw["status"]["state"], task_case(raw)))

    return Starlette(
        routes=[
            Route("/", home),
            Route("/cards/{role}", card),
            Route("/api/negotiations", start, methods=["POST"]),
            Route("/api/negotiations/{task_id:uuid}", snapshot),
            Route("/api/negotiations/{task_id:uuid}/decision", approve, methods=["POST"]),
            Mount("/static", StaticFiles(directory=HERE / "static"), name="static"),
            Mount("/shared", StaticFiles(directory=SHARED), name="shared"),
        ]
    )


async def serve(port: int):
    from gemini_buyer import model_session

    async with AsyncExitStack() as stack:
        gemini = await stack.enter_async_context(model_session())
        supplier = await stack.enter_async_context(await create_supplier().start())
        token = token_hex(24)
        buyer = await stack.enter_async_context(await create_buyer(supplier.url, token, gemini).start())
        network = AgentNetwork()
        network.add("buyer", buyer.url, client_config=ClientConfig(headers={"X-API-Key": token}))
        card = await network.discover("buyer")
        app = create_app(network, card.url, supplier.url)
        await uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port)).serve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8795)
    asyncio.run(serve(parser.parse_args().port))
