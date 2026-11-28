import { appendTrace, byId, postJson, readEvents, setPhase, setupPanes } from "./common.js";

const offerCount = byId("progress").max;
const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 0 });
const decisions = { over_budget: "Above budget", accepted: "Accepted", within_budget: "Within budget" };
const form = byId("negotiation-form");
const start = byId("start");
const rows = byId("offer-rows");
const calls = byId("calls");
const log = byId("events");

let running = false;

function resetOffers() {
  rows.replaceChildren();
  for (let step = 1; step <= offerCount; step++) {
    const row = byId("offer-row").content.firstElementChild.cloneNode(true);
    row.querySelector("[data-round]").textContent = String(step).padStart(2, "0");
    rows.append(row);
  }
  byId("offer-count").textContent = "0 of " + offerCount + " offers";
  byId("progress").value = 0;
}

function showResult(status, label, value, detail) {
  byId("result").dataset.status = status;
  byId("result-label").textContent = label;
  byId("result-value").textContent = value;
  byId("result-detail").textContent = detail;
}

function showAgreement(step, price) {
  showResult("success", "Accepted offer " + step, usd.format(price), "First offer within the buyer’s budget.");
}

function showOffer(event, scale, elapsed) {
  const { offer, review } = event;
  const row = rows.children[offer.step - 1];
  row.dataset.status = review;
  row.querySelector("[data-price]").textContent = usd.format(offer.price);
  row.querySelector(".bar").style.setProperty("--offer-portion", (offer.price / scale * 100) + "%");
  row.querySelector("[data-review]").textContent = decisions[review];
  byId("progress").value = offer.step;
  byId("offer-count").textContent = offer.step + " of " + offerCount + " offers";
  appendTrace(log, "Offer " + offer.step + " · " + decisions[review], event, { time: elapsed });
  if (review === "accepted") showAgreement(offer.step, offer.price);
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (running) return;
  running = true;
  const values = new FormData(form);
  const params = {
    item: values.get("item").trim(),
    opening_price: Number(values.get("opening_price")),
    budget: Number(values.get("budget")),
  };
  const scale = Math.max(params.opening_price, params.budget);
  rows.style.setProperty("--budget-portion", (params.budget / scale * 100) + "%");
  byId("budget-marker").textContent = "Budget " + usd.format(params.budget);
  start.setAttribute("aria-disabled", "true");
  for (const input of form.querySelectorAll("input")) input.readOnly = true;
  byId("error").textContent = "";
  resetOffers();
  calls.replaceChildren();
  log.replaceChildren();
  byId("trace-empty").hidden = false;
  setPhase("running", "Streaming");
  showResult("ready", "Decision", "Waiting for offers", "The review agent accepts the first offer within budget.");
  const began = performance.now();
  let result;
  try {
    await readEvents(await postJson("/api/negotiations", params), (message) => {
      const elapsed = (performance.now() - began) / 1000;
      if (message.type === "call") {
        appendTrace(calls, message.source + " → " + message.target, {
          endpoint: "POST " + message.endpoint,
          headers: { "A2A-Version": "1.0", Accept: "text/event-stream" },
          method: message.method,
          skill: message.skill,
          params: message.params,
        }, { method: message.method });
      } else if (message.type === "offer") {
        showOffer(message, scale, elapsed);
      } else if (message.type === "result") {
        result = message.result;
        appendTrace(log, "Review agent · Decision returned", result, { time: elapsed });
      } else if (message.type === "error") {
        throw new Error(message.message);
      }
    });
    if (!result) throw new Error("The stream ended before the reviewer returned a decision.");
    if (result.outcome === "deal") {
      setPhase("success", "Deal reached");
    } else {
      setPhase("waiting", "No deal");
      const detail = result.lowest_offer == null ? "The proposal agent sent zero offers." :
        "Lowest offer " + usd.format(result.lowest_offer) + " · Budget " + usd.format(params.budget);
      showResult("waiting", "Decision", "No offer within budget", detail);
    }
  } catch (error) {
    setPhase("error", "Interrupted");
    byId("error").textContent = error.message;
    showResult("error", "Decision", "Stream interrupted", "Start another negotiation to try again.");
  } finally {
    running = false;
    start.setAttribute("aria-disabled", "false");
    for (const input of form.querySelectorAll("input")) input.readOnly = false;
  }
});

setupPanes();
resetOffers();
if (new URLSearchParams(location.search).get("demo") === "1") form.requestSubmit();
