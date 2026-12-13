"""Discover a data agent, delegate a lookup and read its task status.

Run each command in a separate terminal from packages/python.
    python examples/06_task_handle_discovery.py data
    python examples/06_task_handle_discovery.py orchestrator
    a2a-lite test http://localhost:8788 research -p topic=weather
"""

import sys

from a2a_lite import Agent


def create_data_agent():
    agent = Agent(name="DataAgent", description="Provides data lookups for various topics")

    # A task returns a result and an ID that the caller can use with GetTask.
    @agent.skill("lookup", description="Look up data for a given topic", task=True)
    async def lookup(topic: str) -> dict:
        data = {
            "weather": {"temp": "72F", "condition": "Sunny"},
            "stocks": {"AAPL": 185.50, "GOOG": 141.20},
            "news": {"headline": "AI agents are everywhere"},
        }
        return data.get(topic, {"error": f"No data for '{topic}'"})

    return agent


def create_orchestrator_agent():
    agent = Agent(name="OrchestratorAgent", description="Discovers and calls DataAgent")

    @agent.skill("research", description="Research a topic using the DataAgent")
    async def research(topic: str) -> dict:
        handle = await agent.delegate(
            "http://localhost:8787",
            "lookup",
            discover=True,  # Check the agent card for the skill.
            return_handle=True,  # Keep the task ID with the result.
            topic=topic,
        )
        task = await handle.get_status()
        return {
            "topic": topic,
            "task_id": handle.task_id,
            "state": task["status"]["state"],
            "data": handle.result,
        }

    return agent


if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "orchestrator"
    if role == "data":
        create_data_agent().run(port=8787)
    else:
        create_orchestrator_agent().run(port=8788)
