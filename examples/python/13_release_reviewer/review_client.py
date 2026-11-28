"""ADK consumers for the A2A verifier and the Gemini summary."""

import asyncio
import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from urllib.parse import urlsplit

import httpx
from a2a.client import ClientConfig as SDKConfig
from a2a.client import ClientFactory
from a2a_lite import AgentNetwork, ClientConfig
from google import genai
from google.adk.agents import LlmAgent
from google.adk.agents.remote_a2a_agent import RemoteA2aAgent
from google.adk.events import Event
from google.adk.models import Gemini
from google.adk.runners import InMemoryRunner
from google.genai import errors, types
from policy import EVIDENCE_MISMATCH, Decision, Evidence, Report
from pydantic import BaseModel
from server import SKILL

APP = "release_pilot"
USER = "local"
WAITING = "TASK_STATE_INPUT_REQUIRED"
COMPLETED = "TASK_STATE_COMPLETED"
SUMMARY_INSTRUCTION = (
    "Summarize the JSON verdict in English in up to two sentences. "
    "Copy the exact decision value. Identify any failed check or missing evidence. "
    "Base the summary entirely on the supplied decision and check outcomes."
)


class PilotError(Exception):
    """An error that can be displayed by the command-line client."""


async def run_turn(runner: InMemoryRunner, text: str) -> AsyncIterator[Event]:
    session = await runner.session_service.create_session(app_name=APP, user_id=USER)
    message = types.Content(role="user", parts=[types.Part(text=text)])
    try:
        async with asyncio.timeout(45):
            async for event in runner.run_async(user_id=USER, session_id=session.id, new_message=message):
                if event.error_code or event.error_message:
                    raise PilotError(f"ADK returned an error ({event.error_code or 'no code'}).")
                yield event
    finally:
        await runner.session_service.delete_session(app_name=APP, user_id=USER, session_id=session.id)


@dataclass(frozen=True)
class ReviewTask:
    task_id: str
    state: str
    report: Report
    detail: str | None = None

    @classmethod
    def from_wire(cls, task: dict) -> "ReviewTask":
        state = task["status"]["state"]
        if state == WAITING:
            part = task["status"]["message"]["parts"][0]
            payload = json.loads(part["text"])
            if payload.get("_type") == "status_update":
                payload = json.loads(payload["status"]["message"])
            report = Report.model_validate(payload["report"])
            detail = payload.get("detail")
            # A saved report with the original decision values also has the original mismatch message.
            if detail and report.decision != payload["report"]["decision"]:
                detail = EVIDENCE_MISMATCH
            return cls(task["id"], state, report, detail)
        if state == COMPLETED:
            for artifact in reversed(task.get("artifacts", [])):
                if artifact["name"] == "result":
                    part = artifact["parts"][0]
                    report = part["data"] if "data" in part else json.loads(part["text"])
                    return cls(task["id"], state, Report.model_validate(report))
        raise PilotError(f"Task {task['id']} returned no usable report ({state}).")


@dataclass
class ReviewPeer:
    runner: InMemoryRunner
    network: AgentNetwork

    async def discover(self) -> None:
        if self.network.get_card("verifier") is None:
            await self.network.discover("verifier")

    async def review(self, evidence: Evidence) -> ReviewTask:
        text = json.dumps({"skill": SKILL, "params": {"evidence": evidence.model_dump(mode="json")}})
        task = None
        async for event in run_turn(self.runner, text):
            payload = (event.custom_metadata or {}).get("a2a:response", {})
            if "status" in payload and "id" in payload:
                task = payload
        if task is None:
            raise PilotError("The remote agent returned no A2A task.")
        return ReviewTask.from_wire(task)

    async def status(self, task_id: str) -> ReviewTask:
        await self.discover()
        return ReviewTask.from_wire(await self.network.get_task("verifier", task_id))

    async def resume(self, task_id: str, evidence: Evidence) -> ReviewTask:
        await self.discover()
        handle = await self.network.continue_task("verifier", task_id, SKILL, evidence=evidence.model_dump(mode="json"))
        return ReviewTask.from_wire(await handle.get_status())


@asynccontextmanager
async def connect_peer(url: str, token: str) -> AsyncIterator[ReviewPeer]:
    base = httpx.URL(url.rstrip("/"))
    parsed = urlsplit(url)
    if (
        base.scheme != "http"
        or base.host != "127.0.0.1"
        or parsed.username is not None
        or parsed.query
        or parsed.fragment
    ):
        raise PilotError("Use an HTTP URL on 127.0.0.1 for the local verifier.")

    async def check_origin(request: httpx.Request) -> None:
        if (request.url.scheme, request.url.host, request.url.port) != (base.scheme, base.host, base.port):
            raise PilotError("The agent card advertised an endpoint outside the local verifier's origin.")

    headers = {"X-API-Key": token}
    async with httpx.AsyncClient(
        headers={**headers, "A2A-Version": "1.0"},
        timeout=15,
        trust_env=False,
        event_hooks={"request": [check_origin]},
    ) as http:
        factory = ClientFactory(SDKConfig(streaming=False, supported_protocol_bindings=["JSONRPC"], httpx_client=http))
        remote = RemoteA2aAgent(
            "verifier",
            str(base).rstrip("/") + "/.well-known/agent-card.json",
            a2a_client_factory=factory,
            use_legacy=False,
        )
        runner = InMemoryRunner(agent=remote, app_name=APP)
        network = AgentNetwork()
        network.add("verifier", url, client_config=ClientConfig(headers=headers))
        try:
            yield ReviewPeer(runner, network)
        finally:
            await runner.close()


class Summary(BaseModel):
    decision: Decision
    summary: str


@dataclass(frozen=True)
class Narration:
    decision: Decision
    summary: str
    input_tokens: int | None
    output_tokens: int | None


async def narrate(runner: InMemoryRunner, report: Report) -> Narration:
    # References stay in the verifier's report. Gemini receives the check outcomes.
    data = {"decision": report.decision, "checks": {item.check: item.status for item in report.findings}}
    text = None
    usage = None
    try:
        async for event in run_turn(runner, json.dumps(data, ensure_ascii=False)):
            if event.usage_metadata:
                usage = event.usage_metadata
            if event.is_final_response() and event.content:
                text = "".join(part.text or "" for part in event.content.parts or [] if not part.thought)
    except errors.APIError as exc:
        raise PilotError(f"Gemini returned HTTP {exc.code}. Check your API key, model access, and quota.") from None
    if not text:
        raise PilotError("Gemini returned no summary.")
    draft = Summary.model_validate_json(text)
    input_tokens = usage.prompt_token_count if usage else None
    output_tokens = None
    if input_tokens is not None and usage.total_token_count is not None:
        output_tokens = usage.total_token_count - input_tokens
    return Narration(draft.decision, draft.summary, input_tokens, output_tokens)


@asynccontextmanager
async def gemini_runner(key: str, model: str) -> AsyncIterator[InMemoryRunner]:
    options = types.HttpOptions(timeout=30_000, retry_options=types.HttpRetryOptions(attempts=1))
    with genai.Client(enterprise=False, api_key=key, http_options=options) as client:
        async with client.aio:
            agent = LlmAgent(
                name="gemini_reviewer",
                model=Gemini(model=model, client=client),
                instruction=SUMMARY_INSTRUCTION,
                output_schema=Summary,
                generate_content_config=types.GenerateContentConfig(temperature=0, max_output_tokens=1024),
            )
            runner = InMemoryRunner(agent=agent, app_name=APP)
            try:
                yield runner
            finally:
                await runner.close()
