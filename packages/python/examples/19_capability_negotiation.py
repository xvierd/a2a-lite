"""Choose a specialist by reading its agent card, then track the delegated task.

Run each command in a separate terminal from packages/python.
    python examples/19_capability_negotiation.py specialist_a
    python examples/19_capability_negotiation.py specialist_b
    python examples/19_capability_negotiation.py orchestrator
    a2a-lite test http://localhost:8789 find_and_analyze -p 'text=One sentence. Another one.'
"""

import sys

import httpx

from a2a_lite import Agent, AgentNetwork, discover


def create_specialist_a() -> Agent:
    agent = Agent(name="AnalystAgent", description="Deep text analysis specialist")

    @agent.skill("analyze", description="Analyze words and sentences", task=True)
    async def analyze(text: str) -> dict:
        words = text.split()
        sentences = [s.strip() for s in text.split(".") if s.strip()]
        avg_word_len = sum(len(w) for w in words) / max(len(words), 1)
        return {
            "agent": "AnalystAgent",
            "word_count": len(words),
            "sentence_count": len(sentences),
            "avg_word_length": round(avg_word_len, 2),
            "complexity": "high" if avg_word_len > 5 else "low",
        }

    return agent


def create_specialist_b() -> Agent:
    agent = Agent(name="SummarizerAgent", description="Text summarization specialist")

    @agent.skill("summarize", description="Summarize a document into bullet points")
    async def summarize(text: str, max_points: int = 3) -> dict:
        sentences = [s.strip() for s in text.split(".") if s.strip()]
        return {"agent": "SummarizerAgent", "bullets": sentences[:max_points], "total_sentences": len(sentences)}

    return agent


def create_orchestrator() -> Agent:
    # Ask the summarizer first so you can see why the agent chooses the analyst.
    network = AgentNetwork({"specialist_b": "http://localhost:8788", "specialist_a": "http://localhost:8787"})
    agent = Agent(name="OrchestratorAgent", description="Selects a specialist by skill", network=network)

    @agent.skill("find_and_analyze", description="Find an agent offering text analysis")
    async def find_and_analyze(text: str) -> dict:
        for name, url in network.list().items():
            try:
                card = await discover(url)
            except httpx.HTTPError as error:
                print(f"Could not reach {name}: {error}")
                continue

            skills = [skill["id"] for skill in card.skills]
            print(f"{card.name} offers {skills}")
            if "analyze" not in skills:
                continue

            handle = await agent.delegate(name, "analyze", discover=True, return_handle=True, text=text)
            task = await handle.get_status()
            return {
                "negotiated_agent": card.name,
                "task_id": handle.task_id,
                "state": task["status"]["state"],
                "analysis": handle.result,
            }

        return {"error": "No available agent offers the analyze skill"}

    return agent


if __name__ == "__main__":
    role = sys.argv[1] if len(sys.argv) > 1 else "orchestrator"
    if role == "specialist_a":
        create_specialist_a().run(port=8787)
    elif role == "specialist_b":
        create_specialist_b().run(port=8788)
    else:
        create_orchestrator().run(port=8789)
