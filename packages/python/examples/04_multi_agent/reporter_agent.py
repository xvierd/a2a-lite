"""
Reporter agent that calls Finance agent and generates reports.

Run with:
  1. First start the finance agent: python examples/04_multi_agent/finance_agent.py
  2. Then start this agent: python examples/04_multi_agent/reporter_agent.py
"""

from a2a_lite import Agent

agent = Agent(
    name="ExpenseReporter",
    description="Generates expense reports using Finance agent",
)

FINANCE_AGENT_URL = "http://localhost:8787"


@agent.skill("generate_report", description="Generate expense report from raw expenses")
async def generate_report(expenses: list[dict]) -> dict:
    """Generate a full expense report by calling the Finance agent."""
    analysis = await agent.delegate(FINANCE_AGENT_URL, "analyze_spending", expenses=expenses)
    if "error" in analysis:
        return {"status": "failed", "error": analysis["error"]}
    return {
        "report_type": "expense_summary",
        "generated_by": "ExpenseReporter",
        "data": analysis,
        "status": "success",
    }


@agent.skill("quick_summary", description="Get a quick spending summary")
async def quick_summary(expenses: list[dict]) -> str:
    """Generate a human-readable summary."""
    report = await generate_report(expenses)

    if report["status"] == "failed":
        return f"Failed to generate report: {report.get('error', 'Unknown error')}"

    data = report["data"]
    return f"Expense Summary: {data['num_transactions']} transactions totaling ${data['total_spending']:.2f}"


if __name__ == "__main__":
    # Run on a different port since finance_agent uses 8787
    agent.run(port=8788)
