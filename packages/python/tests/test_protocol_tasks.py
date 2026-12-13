"""Exercise A2A task, streaming and multipart contracts through the HTTP handler."""

import json
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from starlette.testclient import TestClient

from a2a_lite import Agent, Artifact, DataPart, FilePart, TaskContext
from a2a_lite.tasks import TaskStore


def rpc(client, method, params):
    response = client.post(
        "/",
        headers={"A2A-Version": "1.0"},
        json={"jsonrpc": "2.0", "id": uuid4().hex, "method": method, "params": params},
    )
    response.raise_for_status()
    if method == "SendStreamingMessage":
        return [json.loads(line[5:])["result"] for line in response.text.splitlines() if line.startswith("data:")]
    return response.json()


def message(skill, params=None, *, parts=(), previous=None, message_id=None):
    envelope = [{"text": json.dumps({"skill": skill, "params": params or {}})}] if skill else []
    msg = {"messageId": message_id or uuid4().hex, "role": "ROLE_USER", "parts": [*envelope, *parts]}
    if previous:
        msg.update(taskId=previous["id"], contextId=previous["contextId"])
    return {"message": msg}


def invoke(client, skill):
    return rpc(client, "SendMessage", message(skill))


@pytest.mark.parametrize("local_store", [None, "memory"])
def test_task_context_is_protocol_identity_without_separate_store(local_store):
    agent = Agent(name="Tasks", description="Protocol identities", task_store=local_store)

    @agent.skill("work")
    async def work(task: TaskContext):
        await task.update("working", "halfway", progress=0.5)
        return {"task_id": task.task_id}

    with TestClient(agent.get_app()) as client:
        task = invoke(client, "work")["result"]["task"]
        payload = json.loads(task["artifacts"][0]["parts"][0]["text"])
        assert payload["task_id"] == task["id"]
        assert rpc(client, "GetTask", {"id": task["id"]})["result"]["status"]["state"] == "TASK_STATE_COMPLETED"


def test_explicit_task_mode_and_message_mode():
    agent = Agent(name="Tasks", description="Explicit task mode")

    @agent.skill("tracked", task=True)
    async def tracked():
        return {"answer": 42}

    @agent.skill("simple")
    async def simple():
        return "hello"

    @agent.skill("missing")
    async def missing():
        return None

    with TestClient(agent.get_app()) as client:
        response = invoke(client, "tracked")
        task = response["result"]["task"]
        assert task["status"]["state"] == "TASK_STATE_COMPLETED"
        assert json.loads(task["artifacts"][0]["parts"][0]["text"]) == {"answer": 42}
        assert "message" in invoke(client, "simple")["result"]
        assert invoke(client, "missing")["result"]["message"]["parts"] == [{"text": "null"}]


def test_task_failure_is_persisted_without_message_after_task():
    agent = Agent(name="Tasks", description="Failure state")

    @agent.skill("fail", task=True)
    async def fail():
        raise ValueError("test failure")

    with TestClient(agent.get_app()) as client:
        task = invoke(client, "fail")["result"]["task"]
        assert task["status"]["state"] == "TASK_STATE_FAILED"
        assert rpc(client, "GetTask", {"id": task["id"]})["result"]["status"]["state"] == "TASK_STATE_FAILED"


@pytest.mark.parametrize("state", ["input-required", "auth-required", "failed", "canceled", "completed"])
def test_generator_stops_at_explicit_status(state):
    store = TaskStore()
    notifier = AsyncMock()
    agent = Agent(name="Tasks", description="Stream states", task_store=store, push_notifier=notifier)
    closed = []

    @agent.skill("work", streaming=True)
    async def work(task: TaskContext):
        try:
            yield "step"
            await task.update(state, "stop")
            if state in {"failed", "canceled", "completed"}:
                yield "must not renew a finished task"
        finally:
            closed.append(task.task_id)

    with TestClient(agent.get_app()) as client:
        events = rpc(client, "SendStreamingMessage", message("work"))
        task_id = events[0]["task"]["id"]
        states = [event["statusUpdate"]["status"]["state"] for event in events if "statusUpdate" in event]
        expected = f"TASK_STATE_{state.upper().replace('-', '_')}"
        assert states == ["TASK_STATE_WORKING", "TASK_STATE_WORKING", expected]
        assert rpc(client, "GetTask", {"id": task_id})["result"]["status"]["state"] == expected
        assert client.portal.call(store.get, task_id).status.state.value == state
        assert closed == [task_id]
        notifier.notify.assert_awaited_once()
        assert notifier.notify.await_args.args[0]["status"] == state


@pytest.mark.parametrize("state", ["input-required", "auth-required"])
def test_generator_resumes_same_task_after_pause(state):
    store = TaskStore()
    agent = Agent(name="Tasks", description="Resume stream", task_store=store)

    @agent.skill("work", streaming=True)
    async def work(task: TaskContext, resume: bool = False):
        yield "step"
        if not resume:
            await task.update(state, "continue?")

    with TestClient(agent.get_app()) as client:
        first = invoke(client, "work")["result"]["task"]
        assert first["status"]["state"] == f"TASK_STATE_{state.upper().replace('-', '_')}"
        assert first["status"]["message"]["parts"] == [{"text": "continue?"}]
        events = rpc(client, "SendStreamingMessage", message("work", {"resume": True}, previous=first))
        assert events[-1]["statusUpdate"]["taskId"] == first["id"]
        assert events[-1]["statusUpdate"]["status"]["state"] == "TASK_STATE_COMPLETED"
        assert client.portal.call(store.get, first["id"]).status.state.value == "completed"


def test_follow_up_history_notifications_and_bounded_local_store():
    notifier = AsyncMock()
    store = TaskStore(max_size=1)
    agent = Agent(name="Tasks", description="Turns", task_store=store, push_notifier=notifier)

    @agent.skill("turn")
    async def turn(task: TaskContext, index: int):
        if index < 2:
            await task.update("input-required", "continue?")
            return None
        return 42

    @agent.skill("fail", task=True)
    async def fail():
        raise ValueError("fixture failure")

    with TestClient(agent.get_app()) as client:
        task = None
        for i in range(3):
            params = message("turn", {"index": i}, previous=task, message_id=f"m{i}")
            task = rpc(client, "SendMessage", params)["result"]["task"]
        saved = rpc(client, "GetTask", {"id": task["id"], "historyLength": 50})["result"]
        assert [m["messageId"] for m in saved["history"] if m["role"] == "ROLE_USER"] == ["m0", "m1", "m2"]
        assert invoke(client, "fail")["result"]["task"]["status"]["state"] == "TASK_STATE_FAILED"
        notifications = [call.args[0] for call in notifier.notify.await_args_list]
        assert [(event["status"], event["result"]) for event in notifications] == [
            ("input-required", None),
            ("input-required", None),
            ("completed", 42),
            ("failed", None),
        ]
        newest = rpc(client, "SendMessage", message("turn", {"index": 2}))["result"]["task"]
        assert [task.id for task in client.portal.call(store.list)] == [newest["id"]]


RAW = {"raw": "aGk=", "filename": "hi.txt", "mediaType": "text/plain"}
URL = {"url": "https://files.example/file.pdf", "filename": "file.pdf", "mediaType": "application/pdf"}
DATA = {"data": {"answer": 42}, "mediaType": "application/vnd.example+json"}


@pytest.mark.parametrize("as_task", [False, True])
@pytest.mark.parametrize("part", [RAW, URL, DATA, {**RAW, "raw": ""}])
def test_typed_parameter_and_result_round_trip(as_task, part):
    agent = Agent(name="Parts", description="Parts")

    @agent.skill("echo", task=as_task)
    async def echo(doc: FilePart | None = None, payload: DataPart | None = None):
        if doc is not None and doc.is_bytes:
            assert await doc.read_bytes() == doc.data
        return doc or payload

    with TestClient(agent.get_app()) as client:
        name = "payload" if part is DATA else "doc"
        for request in (message("echo", parts=[part]), message("echo", {name: part}), message(None, parts=[part])):
            response = rpc(client, "SendMessage", request)["result"]
            result = response["task"]["artifacts"][0] if as_task else response["message"]
            assert result["parts"] == [part]


@pytest.mark.parametrize("as_task", [False, True])
def test_multipart_artifact_keeps_order_and_metadata(as_task):
    agent = Agent(name="Parts", description="Artifact")

    @agent.skill("report", task=as_task)
    async def report(doc: FilePart, payload: DataPart):
        output = Artifact(name="report", description="Daily report", metadata={"lang": "en"})
        output.add_text("summary").add_file(doc)
        output.parts.append(payload)
        return output

    with TestClient(agent.get_app()) as client:
        response = rpc(client, "SendMessage", message("report", parts=[DATA, RAW]))["result"]
        result = response["task"]["artifacts"][0] if as_task else response["message"]
        assert result["parts"] == [{"text": "summary"}, RAW, DATA]
        assert result["metadata"] == {"lang": "en"}
        if as_task:
            assert result["name"] == "report"
            assert result["description"] == "Daily report"


def test_standalone_binding_refuses_ambiguity_and_preserves_named_arguments():
    notifier = AsyncMock()
    agent = Agent(name="Parts", description="Disambiguation", push_notifier=notifier)

    @agent.skill("files")
    async def files(left: FilePart, right: FilePart):
        return Artifact().add_file(left).add_file(right)

    with TestClient(agent.get_app()) as client:
        for request in (
            message("files", parts=[RAW]),
            message("files", {"left": RAW}, parts=[RAW, URL]),
            message("files", {"left": RAW, "right": URL}, parts=[RAW]),
        ):
            response = rpc(client, "SendMessage", request)["result"]["message"]
            error = json.loads(response["parts"][0]["text"])
            assert error["type"] == "ParamValidationError"
            assert error["validation_errors"][0]["type"] == "ambiguous_part"
            assert notifier.notify.await_args.args[0]["status"] == "failed"
        request = message("files", {"left": RAW}, parts=[URL, DATA])
        assert rpc(client, "SendMessage", request)["result"]["message"]["parts"] == [RAW, URL]
        assert notifier.notify.await_args.args[0]["status"] == "completed"


def test_complete_artifacts_have_last_chunk_even_for_single_result():
    agent = Agent(name="Parts", description="Streaming results")

    @agent.skill("answer", task=True)
    async def answer():
        return 42

    @agent.skill("report", streaming=True)
    async def report():
        yield DataPart({"step": 1})
        yield Artifact(name="report").add_text("summary").add_file(FilePart.from_a2a(RAW))

    with TestClient(agent.get_app()) as client:
        for skill, parts in (("answer", [{"text": "42"}]), ("report", [{"text": "summary"}, RAW])):
            events = rpc(client, "SendStreamingMessage", message(skill))
            update = events[-2]["artifactUpdate"]
            assert update["lastChunk"] is True
            assert update["artifact"]["parts"] == parts
            assert events[-1]["statusUpdate"]["status"]["state"] == "TASK_STATE_COMPLETED"
            if skill == "report":
                progress = events[-3]["statusUpdate"]["status"]["message"]
                assert progress["parts"][0]["data"] == {"step": 1}
