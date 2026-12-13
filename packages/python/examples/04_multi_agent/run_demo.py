"""Call Finance directly, then ask Reporter to delegate the same analysis.

Run finance_agent.py and reporter_agent.py in separate terminals first.
"""

import asyncio
import json

import httpx

from a2a_lite import AgentNetwork

SAMPLE_EXPENSES = [
    {"description": "Uber ride to airport", "amount": 45.00},
    {"description": "Coffee at Starbucks", "amount": 5.50},
    {"description": "Netflix subscription", "amount": 15.99},
    {"description": "Grocery shopping at Whole Foods", "amount": 127.43},
    {"description": "Gas station fill-up", "amount": 55.00},
    {"description": "Amazon purchase", "amount": 89.99},
    {"description": "Restaurant dinner", "amount": 78.50},
    {"description": "Electric bill payment", "amount": 95.00},
]


async def main():
    network = AgentNetwork({"finance": "http://localhost:8787", "reporter": "http://localhost:8788"})

    category = await network.call("finance", "categorize", description="Uber ride", amount=25.00)
    print("Single categorization", json.dumps(category, indent=2))

    analysis = await network.call("finance", "analyze_spending", expenses=SAMPLE_EXPENSES)
    print("Spending analysis", json.dumps(analysis, indent=2))

    report = await network.call("reporter", "generate_report", expenses=SAMPLE_EXPENSES)
    print("Report from Reporter", json.dumps(report, indent=2))

    if "error" in category or "error" in analysis or report.get("data") != analysis:
        raise SystemExit("The two agents did not produce a matching report.")
    print("Demo complete!")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except httpx.ConnectError:
        raise SystemExit("Start finance_agent.py and reporter_agent.py before running this demo.") from None
