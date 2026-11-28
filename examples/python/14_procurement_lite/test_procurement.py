"""Exercise the approval gate through the real A2A transport."""

import asyncio
import json
from contextlib import AsyncExitStack

import httpx
import pytest
from a2a_lite import AgentNetwork, ClientConfig
from main import create_app
from negotiation import COMPLETE, WAITING, Counteroffer, Requirements, create_buyer, create_supplier


class BuyerFixture:
    model = "gemini-test-fixture"

    async def interpret(self, brief):
        return Requirements(budget_usd=4800, delivery_hours=48, support_24_7=True, consider_prepayment=True)

    async def counter(self, needs, offer, reasons, terms, actions):
        if "reserve_with_prepayment" in actions:
            return Counteroffer(
                action="reserve_with_prepayment", message="Can you reserve capacity with conditional prepayment?"
            )
        return Counteroffer(action="lower_price", message="Can you quote a lower Net 30 price?")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("decision", "outcome", "confirmation_count"), [("approve", "deal", 1), ("decline", "no_deal", 0)]
)
async def test_human_decision_continues_the_same_a2a_task(decision, outcome, confirmation_count):
    async with AsyncExitStack() as stack:
        supplier = await stack.enter_async_context(await create_supplier().start())
        buyer = await stack.enter_async_context(await create_buyer(supplier.url, "local-test", BuyerFixture()).start())
        network = AgentNetwork()
        network.add("buyer", buyer.url, client_config=ClientConfig(headers={"X-API-Key": "local-test"}))
        client = await stack.enter_async_context(
            httpx.AsyncClient(
                transport=httpx.ASGITransport(app=create_app(network, buyer.url, supplier.url)),
                base_url="http://test",
            )
        )

        response = await client.post("/api/negotiations", json={"brief": "A synthetic buyer brief."})
        response.raise_for_status()
        snapshots = [json.loads(line) for line in response.text.splitlines()]
        paused = snapshots[-1]
        assert paused["state"] == WAITING
        assert [round_["offer"]["price_usd"] for round_ in paused["case"]["rounds"]] == [5300, 4450, 4750]
        assert [bool(round_["rejections"]) for round_ in paused["case"]["rounds"]] == [True, True, False]
        assert all(call["skill"] == "quote_capacity" for call in paused["case"]["calls"])
        assert "budget_usd" not in paused["case"]["calls"][1]["params"]
        assert paused["case"]["calls"][2]["params"]["consider_prepayment"] is True

        resource = "/api/negotiations/" + paused["id"]
        assert (await client.get(resource)).json() == paused
        results = await asyncio.gather(
            *(client.post(resource + "/decision", json={"decision": decision}) for _ in range(2))
        )
        first, retried = (result.raise_for_status().json() for result in results)
        assert first == retried
        assert first["id"] == paused["id"]
        assert first["state"] == COMPLETE
        assert first["case"]["outcome"] == outcome
        continued = next(call for call in first["gateway_calls"] if call["source"].startswith("Human"))
        assert continued["params"]["taskId"] == paused["id"]
        confirmations = [call for call in first["case"]["calls"] if call["skill"] == "confirm_offer"]
        assert len(confirmations) == confirmation_count
        assert (await client.get(resource)).json() == first
