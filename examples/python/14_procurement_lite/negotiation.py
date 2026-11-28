"""A buyer negotiates against a separate supplier's offer catalog."""

from __future__ import annotations

import json
from contextlib import suppress
from time import perf_counter
from typing import Literal

from a2a_lite import Agent, AgentNetwork, RuntimeConfig, TaskContext
from a2a_lite.auth import APIKeyAuth
from pydantic import BaseModel, Field

SKILL = "negotiate_capacity"
WAITING = "TASK_STATE_INPUT_REQUIRED"
COMPLETE = "TASK_STATE_COMPLETED"
MAX_OFFERS = 4


class Requirements(BaseModel):
    budget_usd: int = Field(ge=0, le=1_000_000)
    delivery_hours: int = Field(ge=0, le=720)
    support_24_7: bool
    consider_prepayment: bool


Action = Literal["lower_price", "faster_delivery", "reserve_with_prepayment", "full_support", "stop"]


class Counteroffer(BaseModel):
    action: Action
    message: str = Field(min_length=1, max_length=180)


class Offer(BaseModel):
    code: str
    title: str
    price_usd: int
    delivery_hours: int
    support_24_7: bool
    payment: Literal["net_30", "prepaid"]


CATALOG = (
    Offer(
        code="priority",
        title="Priority capacity",
        price_usd=5300,
        delivery_hours=24,
        support_24_7=True,
        payment="net_30",
    ),
    Offer(
        code="flex", title="Flexible capacity", price_usd=4450, delivery_hours=96, support_24_7=True, payment="net_30"
    ),
    Offer(
        code="reserved",
        title="Reserved capacity",
        price_usd=4750,
        delivery_hours=48,
        support_24_7=True,
        payment="prepaid",
    ),
    Offer(
        code="business",
        title="Business-hours capacity",
        price_usd=4250,
        delivery_hours=24,
        support_24_7=False,
        payment="prepaid",
    ),
)


class ModelError(Exception):
    """An interpretation or counteroffer Gemini could not produce."""


def create_supplier() -> Agent:
    supplier = Agent("Capacity Supplier", "Quotes simulated GPU capacity with independent delivery and payment terms")

    @supplier.skill("quote_capacity")
    async def quote_capacity(
        item: str,
        excluded: list[str],
        price_below_usd: int | None = None,
        delivery_within_hours: int | None = None,
        require_24_7: bool = False,
        consider_prepayment: bool = False,
        counteroffer: str = "",
    ) -> dict:
        offer = next(
            (
                row
                for row in CATALOG
                if row.code not in excluded
                and (price_below_usd is None or row.price_usd < price_below_usd)
                and (delivery_within_hours is None or row.delivery_hours <= delivery_within_hours)
                and (not require_24_7 or row.support_24_7)
                and (row.payment != "prepaid" or consider_prepayment)
            ),
            None,
        )
        return {"item": item, "offer": offer.model_dump() if offer else None}

    @supplier.skill("confirm_offer")
    async def confirm_offer(code: str, approve_prepayment: bool = False) -> dict:
        offer = next((row for row in CATALOG if row.code == code), None)
        if offer is None or (offer.payment == "prepaid" and not approve_prepayment):
            return {"status": "declined"}
        return {"status": "confirmed", "offer": offer.model_dump()}

    return supplier


def rejection_reasons(offer: Offer, needs: Requirements) -> dict[str, str]:
    reasons = {}
    if offer.price_usd > needs.budget_usd:
        reasons["lower_price"] = f"USD {offer.price_usd:,} exceeds the USD {needs.budget_usd:,} budget."
    if offer.delivery_hours > needs.delivery_hours:
        reasons["faster_delivery"] = (
            f"Delivery in {offer.delivery_hours} h misses the {needs.delivery_hours} h deadline."
        )
    if needs.support_24_7 and not offer.support_24_7:
        reasons["full_support"] = "Business-hours support falls short of 24/7 coverage."
    return reasons


def apply_counter(terms: dict, action: Action, needs: Requirements, offer: Offer) -> None:
    if action == "lower_price":
        terms["price_below_usd"] = offer.price_usd
    elif action in ("faster_delivery", "reserve_with_prepayment"):
        terms["delivery_within_hours"] = needs.delivery_hours
        if action == "reserve_with_prepayment":
            terms["consider_prepayment"] = True
    elif action == "full_support":
        terms["require_24_7"] = True


def create_buyer(supplier_url: str, token: str, gemini) -> Agent:
    buyer = Agent(
        "Procurement Buyer",
        "Uses Gemini to negotiate capacity, and waits for human approval of prepayment",
        auth=APIKeyAuth(principals={token: "local-procurement"}),
        runtime=RuntimeConfig(profile="authenticated"),
    )
    suppliers = AgentNetwork()
    suppliers.add("supplier", supplier_url)
    pending: dict[str, dict] = {}

    async def supplier_call(case: dict, skill: str, **params) -> dict:
        began = perf_counter()
        response = await suppliers.call("supplier", skill, **params)
        case["calls"].append(
            {
                "source": "Buyer → Supplier",
                "method": "SendMessage",
                "endpoint": supplier_url,
                "skill": skill,
                "params": params,
                "response": response,
                "elapsed_ms": round((perf_counter() - began) * 1000),
            }
        )
        return response

    async def update(task: TaskContext, case: dict, state: str = "working") -> None:
        await task.update(state, json.dumps({"case": case}))

    async def accept(case: dict, *, approved: bool = False) -> dict:
        receipt = await supplier_call(case, "confirm_offer", code=case["selected"]["code"], approve_prepayment=approved)
        if receipt["status"] == "confirmed":
            case.update(outcome="deal", summary="The supplier confirmed the terms.")
        else:
            case.update(outcome="no_deal", summary="The supplier declined to confirm the offer.")
        return case

    async def bargain(task: TaskContext, case: dict) -> dict | None:
        needs = await gemini.interpret(case["brief"])
        case.update(requirements=needs.model_dump(), summary="Requesting the first quote.")
        await update(task, case)
        terms: dict = {"item": "GPU capacity block", "excluded": []}
        for _ in range(MAX_OFFERS):
            response = await supplier_call(case, "quote_capacity", **terms)
            if response["offer"] is None:
                case.update(outcome="no_deal", summary="The supplier has no quote that meets the counteroffer.")
                return case

            offer = Offer.model_validate(response["offer"])
            terms["excluded"] = [*terms["excluded"], offer.code]
            reasons = rejection_reasons(offer, needs)
            step = {"offer": offer.model_dump(), "rejections": list(reasons.values())}
            case["rounds"].append(step)
            if not reasons:
                case["selected"] = step["offer"]
                if offer.payment == "prepaid":
                    case.update(outcome="approval", summary="The terms fit. Approve prepayment to confirm the quote.")
                    pending[task.task_id] = case
                    await update(task, case, "input-required")
                    return None
                return await accept(case)

            case["summary"] = "Gemini is drafting a counteroffer."
            await update(task, case)
            actions = list(reasons)
            if "faster_delivery" in reasons and needs.consider_prepayment and not terms.get("consider_prepayment"):
                actions.append("reserve_with_prepayment")
            proposal = await gemini.counter(needs, offer, reasons, terms, actions)
            if proposal.action == "stop":
                case.update(outcome="no_deal", summary=proposal.message)
                return case
            if proposal.action not in actions:
                raise ModelError("Gemini returned a counteroffer outside the available actions.")

            apply_counter(terms, proposal.action, needs, offer)
            terms["counteroffer"] = proposal.message
            step["counteroffer"] = proposal.model_dump()
            case["summary"] = "The buyer is sending a counteroffer."
            await update(task, case)

        case.update(outcome="no_deal", summary="The negotiation ended after all four rounds.")
        return case

    @buyer.skill(SKILL, task=True)
    async def negotiate_capacity(
        task: TaskContext, brief: str = "", decision: Literal["approve", "decline"] | None = None
    ):
        if decision is not None:
            case = pending[task.task_id]
            case["approval"] = decision
            if decision == "approve":
                await accept(case, approved=True)
            else:
                case.update(outcome="no_deal", summary="Prepayment was declined. The negotiation is closed.")
            pending.pop(task.task_id)
            return case

        case = {
            "brief": brief,
            "model": gemini.model,
            "requirements": None,
            "rounds": [],
            "calls": [],
            "selected": None,
            "approval": None,
            "outcome": "running",
            "summary": "Gemini is reading the buyer brief.",
        }
        await update(task, case)
        try:
            return await bargain(task, case)
        except ModelError as exc:
            case.update(outcome="model_error", summary=str(exc))
            return case

    return buyer


def status_case(status: dict) -> dict | None:
    for part in (status.get("message") or {}).get("parts", []):
        with suppress(ValueError, KeyError, TypeError, AttributeError):
            message = json.loads(part["text"])
            if message.get("_type") == "status_update":
                message = json.loads(message["status"]["message"])
            if "case" in message:
                return message["case"]
    return None


def task_case(raw: dict) -> dict | None:
    if raw["status"]["state"] == COMPLETE:
        for artifact in reversed(raw.get("artifacts", [])):
            if artifact.get("name") == "result":
                part = artifact["parts"][0]
                return part["data"] if "data" in part else json.loads(part["text"])
    return status_case(raw["status"])
