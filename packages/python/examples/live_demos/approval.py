"""Pause a document review until a person supplies a decision."""

import json
from typing import Literal

from a2a_lite import Agent, RuntimeConfig, TaskContext
from a2a_lite.auth import APIKeyAuth
from pydantic import BaseModel, ConfigDict, Field

SKILL = "approve_document"
WAITING = "TASK_STATE_INPUT_REQUIRED"
COMPLETE = "TASK_STATE_COMPLETED"
Choice = Literal["approve", "revise", "reject"]


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=600)


class Decision(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    decision: Choice
    note: str = Field(default="", max_length=240)


def create_approval_agent(token: str) -> Agent:
    agent = Agent(
        name="DocumentReviewAgent",
        description="Waits for a human decision before completing a document review",
        auth=APIKeyAuth(principals={token: "local-demo"}),
        runtime=RuntimeConfig(profile="authenticated"),
    )
    pending: dict[str, dict] = {}

    @agent.skill(SKILL, task=True)
    async def approve_document(
        task: TaskContext, title: str = "", body: str = "", decision: Choice | None = None, note: str = ""
    ) -> dict | None:
        """Submit a document or continue its task with a review decision."""
        if decision is None:
            document = Draft(title=title, body=body).model_dump()
            pending[task.task_id] = document
            await task.update("input-required", json.dumps({"document": document}))
            return None

        action = Decision(decision=decision, note=note)
        document = pending.pop(task.task_id, None)
        if document is None:
            raise ValueError("This task has no document awaiting a decision.")
        return {"document": document, **action.model_dump()}

    return agent


def review_snapshot(task: dict) -> dict:
    """Read the document and decision from the protocol task."""
    state = task["status"]["state"]
    if state == WAITING:
        part = task["status"]["message"]["parts"][0]
        payload = json.loads(part["text"])
        if payload.get("_type") == "status_update":
            payload = json.loads(payload["status"]["message"])
    elif state == COMPLETE:
        artifact = next(item for item in reversed(task["artifacts"]) if item["name"] == "result")
        part = artifact["parts"][0]
        payload = part["data"] if "data" in part else json.loads(part["text"])
    else:
        raise ValueError(f"Unexpected approval task state: {state}")

    return {"id": task["id"], "state": state, **payload}
