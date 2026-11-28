"""Negotiate a simulated purchase over A2A 1.0 and SSE.

Run `python examples/20_streaming_negotiation.py ui` from packages/python
to watch the agents negotiate in the browser. The proposal and review roles
also run as separate servers on ports 8787 and 8788. See live_demos/README.md.
"""

from __future__ import annotations

import argparse
import asyncio
import json
from contextlib import aclosing

from a2a_lite import Agent, AgentNetwork

OFFER_COUNT = 6


def create_proposal_agent(delay: float = 0.3) -> Agent:
    agent = Agent(
        name="ProposalAgent",
        description="Streams a series of price proposals for an item",
    )

    @agent.skill("make_offers", streaming=True, description="Stream descending price offers")
    async def make_offers(item: str, starting_price: float = 200.0, steps: int = 5):
        for step in range(1, steps + 1):
            if step > 1:
                await asyncio.sleep(delay)
            yield (
                json.dumps(
                    {
                        "step": step,
                        "item": item,
                        "price": round(starting_price * (1 - (step - 1) / 10), 2),
                        "currency": "USD",
                        "final_offer": step == steps,
                    }
                )
                + "\n"
            )

    return agent


def create_review_agent(proposal_url: str = "http://localhost:8787") -> Agent:
    network = AgentNetwork()
    network.add("proposal", proposal_url)
    agent = Agent(
        name="ReviewAgent",
        description="Evaluates streaming offers against a buyer's budget",
        network=network,
    )

    async def review_offers(item: str, budget: float, opening_price: float):
        params = {"item": item, "starting_price": opening_price, "steps": OFFER_COUNT}
        yield {
            "type": "call",
            "source": "Review agent",
            "target": "Proposal agent",
            "endpoint": proposal_url,
            "method": "SendStreamingMessage",
            "skill": "make_offers",
            "params": params,
        }

        offers = []
        accepted = None
        async with aclosing(await agent.delegate("proposal", "make_offers", stream=True, **params)) as chunks:
            async for chunk in chunks:
                try:
                    offer = json.loads(chunk)
                except json.JSONDecodeError:
                    continue

                offers.append(offer)
                if offer["price"] > budget:
                    review = "over_budget"
                elif accepted is None:
                    accepted = offer
                    review = "accepted"
                else:
                    review = "within_budget"
                yield {"type": "offer", "offer": offer, "review": review}

        result = {"item": item, "total_steps_streamed": len(offers)}
        if accepted is not None:
            result.update(
                outcome="deal",
                agreed_price=accepted["price"],
                accepted_at_step=accepted["step"],
                savings_vs_opening=round(offers[0]["price"] - accepted["price"], 2),
            )
        else:
            result.update(outcome="no_deal", budget=budget, lowest_offer=offers[-1]["price"] if offers else None)
        yield {"type": "result", "result": result}

    @agent.skill("negotiate", description="Accept the first streamed offer within budget")
    async def negotiate(item: str, budget: float) -> dict:
        async with aclosing(review_offers(item, budget, opening_price=budget * 2)) as events:
            async for event in events:
                if event["type"] == "offer":
                    offer = event["offer"]
                    print(f"[ReviewAgent] Offer {offer['step']} at ${offer['price']:.2f} ({event['review']})")
                elif event["type"] == "result":
                    return event["result"]

    @agent.skill("negotiate_live", streaming=True, description="Stream offers and the reviewer's decision")
    async def negotiate_live(item: str, budget: float, opening_price: float):
        async with aclosing(review_offers(item, budget, opening_price)) as events:
            async for event in events:
                yield json.dumps(event) + "\n"

    return agent


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("role", choices=("proposal", "review", "ui"), nargs="?", default="proposal")
    parser.add_argument("--port", type=int)
    args = parser.parse_args()
    if args.role == "ui":
        from live_demos.app import serve

        asyncio.run(serve(create_proposal_agent, create_review_agent, args.port or 8794))
    elif args.role == "proposal":
        create_proposal_agent().run(port=args.port or 8787)
    else:
        create_review_agent().run(port=args.port or 8788)


if __name__ == "__main__":
    main()
