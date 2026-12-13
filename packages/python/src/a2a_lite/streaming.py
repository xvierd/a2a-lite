"""
Streaming support for A2A Lite agents.

Enables generator-based streaming for LLM-style responses:

    @agent.skill("chat", streaming=True)
    async def chat(message: str):
        async for chunk in llm.stream(message):
            yield chunk
"""

from __future__ import annotations

import inspect
from collections.abc import AsyncGenerator, Callable, Generator
from contextlib import aclosing, closing, nullcontext
from typing import Any, Union

from .parts import Artifact, DataPart, FilePart, TextPart, _emit_artifact, _result_parts
from .tasks import TaskContext


def is_generator_function(func: Callable) -> bool:
    """Check if a function is a generator (sync or async)."""
    return inspect.isgeneratorfunction(func) or inspect.isasyncgenfunction(func)


async def collect_generator(gen: Union[Generator, AsyncGenerator]) -> list[Any]:
    """Collect all items from a generator into a list."""
    items = []
    if inspect.isasyncgen(gen):
        async for item in gen:
            items.append(item)
    else:
        for item in gen:
            items.append(item)
    return items


async def _start_task(context, event_queue):
    """Send a new task once. The SDK attaches follow-up messages to the existing task."""
    from a2a.helpers import new_task_from_user_message
    from a2a.server.tasks import TaskUpdater

    task = context.current_task
    if task is None:
        task = new_task_from_user_message(context.message)
        task.id, task.context_id = context.task_id, context.context_id
        await event_queue.enqueue_event(task)
    updater = TaskUpdater(event_queue, task.id, task.context_id)
    await updater.start_work()
    return updater


async def stream_generator(
    gen: Union[Generator, AsyncGenerator],
    event_queue,
    context=None,
    updater=None,
    task_context: TaskContext | None = None,
) -> None:
    """
    Stream generator output through the A2A event queue.

    When a TaskUpdater is provided (production path), the A2A 1.x strict
    event rules apply: status updates via TaskUpdater and task completion
    at the end unless the skill already paused or finished the task.
    When only a RequestContext is provided, the updater is created here.

    Without either (direct unit testing), each chunk is enqueued as a
    single text message (legacy simple behavior).
    """
    from a2a.helpers import new_message, new_text_part
    from a2a.types import TaskState

    if updater is None and context is not None:
        updater = await _start_task(context, event_queue)

    async def emit(chunk: Any) -> None:
        if updater is not None and isinstance(chunk, Artifact):
            await _emit_artifact(updater, chunk)
            return
        if isinstance(chunk, (Artifact, TextPart, FilePart, DataPart)):
            parts = _result_parts(chunk)
        else:
            parts = [new_text_part(str(chunk))]

        if updater is not None:
            await updater.update_status(
                TaskState.TASK_STATE_WORKING,
                message=updater.new_agent_message(parts),
            )
        else:
            await event_queue.enqueue_event(new_message(parts))

    if inspect.isasyncgen(gen):
        async with aclosing(gen):
            async for chunk in gen:
                if task_context is not None and task_context._turn_ended:
                    return
                await emit(chunk)
    else:
        with closing(gen) if inspect.isgenerator(gen) else nullcontext():
            for chunk in gen:
                if task_context is not None and task_context._turn_ended:
                    return
                await emit(chunk)

    if updater is not None and (task_context is None or not task_context._turn_ended):
        await updater.complete()
