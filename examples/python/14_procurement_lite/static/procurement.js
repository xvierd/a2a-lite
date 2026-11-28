import { appendTrace, byId, postJson, readEvents, setPhase, setupPanes } from "/shared/common.js";

const usd = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 });
const waiting = "TASK_STATE_INPUT_REQUIRED";
const phases = {
  running: ["running", "Negotiating"],
  approval: ["waiting", "Approval required"],
  deal: ["success", "Deal confirmed"],
  no_deal: ["ready", "No agreement"],
  model_error: ["error", "Interrupted"],
};
const briefForm = byId("brief-form");
const decisionForm = byId("decision-form");
const offers = byId("offers");
const taskCalls = byId("task-calls");
const supplierCalls = byId("supplier-calls");
let current;
let busy = false;

function showRounds(rounds) {
  const nodes = rounds.map((round, index) => {
    const row = byId("offer-template").content.firstElementChild.cloneNode(true);
    const offer = round.offer;
    row.dataset.verdict = round.rejections.length ? "rejected" : "qualified";
    row.querySelector("[data-number]").textContent = String(index + 1).padStart(2, "0");
    row.querySelector("[data-price]").textContent = usd.format(offer.price_usd);
    row.querySelector("[data-title]").textContent = offer.title;
    row.querySelector("[data-terms]").textContent = [
      offer.delivery_hours + " h delivery",
      offer.support_24_7 ? "24/7 support" : "Business-hours support",
      offer.payment === "prepaid" ? "Prepayment" : "Net 30",
    ].join(" · ");
    row.querySelector("[data-verdict]").textContent = round.rejections.length ? "Rejected" : "Meets requirements";
    row.querySelector("[data-reason]").textContent = round.rejections.join(" ");
    if (round.counteroffer) {
      const counter = row.querySelector("[data-counter]");
      counter.querySelector("span").textContent = round.counteroffer.message;
      counter.hidden = false;
    }
    return row;
  });
  offers.replaceChildren(...nodes);
  byId("round-count").textContent = rounds.length ? rounds.length + (rounds.length === 1 ? " offer" : " offers") : "";
}

function showCalls(list, calls) {
  for (const call of calls.slice(list.childElementCount)) {
    const label = call.skill ? call.method + " · " + call.skill : call.method;
    const state = call.response?.state;
    const title = state ? call.source + " · " + state.replace("TASK_STATE_", "") : call.source;
    appendTrace(list, title, {
      endpoint: "POST " + call.endpoint,
      headers: {
        "A2A-Version": "1.0",
        ...(call.method === "SendStreamingMessage" && { Accept: "text/event-stream, application/json" }),
      },
      method: call.method,
      ...(call.skill && { skill: call.skill }),
      params: call.params,
      ...(call.response && { response: call.response }),
    }, { method: label });
  }
  list.previousElementSibling.hidden = !calls.length;
}

function render(update) {
  if (update.error) throw new Error(update.error);
  if (current?.id !== update.id) {
    taskCalls.replaceChildren();
    supplierCalls.replaceChildren();
    history.replaceState(null, "", "/?task=" + encodeURIComponent(update.id));
  }
  current = update;

  byId("task-fields").hidden = false;
  byId("task-id").textContent = update.id;
  byId("task-state").textContent = update.state;
  showCalls(taskCalls, update.gateway_calls);
  const modelCase = update.case;
  if (!modelCase) return;

  byId("model-name").textContent = modelCase.model;
  if (modelCase.requirements) {
    const limits = modelCase.requirements;
    byId("budget").textContent = usd.format(limits.budget_usd);
    byId("deadline").textContent = "Within " + limits.delivery_hours + " h";
    byId("required-support").textContent = limits.support_24_7 ? "24/7" : "Flexible";
    byId("requirements").hidden = false;
  }
  showRounds(modelCase.rounds);
  showCalls(supplierCalls, modelCase.calls);
  const [status, title] = phases[modelCase.outcome];
  setPhase(status, title);
  byId("outcome").dataset.status = status;
  const outcomeTitles = {
    approval: "Authorize prepayment",
    deal: title + (modelCase.selected ? " · " + usd.format(modelCase.selected.price_usd) : ""),
  };
  byId("outcome-title").textContent = outcomeTitles[modelCase.outcome] || title;
  let detail = modelCase.summary;
  if (modelCase.outcome === "approval") detail = "Approval resumes this A2A task.";
  if (modelCase.approval) detail = "Human decision submitted on the same task. " + detail;
  byId("outcome-detail").textContent = detail;
  decisionForm.hidden = update.state !== waiting;
  if (update.state === waiting) {
    decisionForm.action = "/api/negotiations/" + update.id + "/decision";
    decisionForm.querySelector("[value=approve]").textContent = "Approve " + usd.format(modelCase.selected.price_usd);
  }
}

async function runAction(form, action) {
  if (busy) return;
  busy = true;
  const buttons = form.querySelectorAll("button");
  for (const button of buttons) button.setAttribute("aria-disabled", "true");
  byId("error").textContent = "";
  try {
    await action();
  } catch (error) {
    byId("error").textContent = error.message;
    setPhase("error", "Interrupted");
  } finally {
    for (const button of buttons) button.setAttribute("aria-disabled", "false");
    busy = false;
  }
}

briefForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const brief = byId("brief");
  if (!brief.value.trim()) {
    brief.setCustomValidity("Enter a buyer brief.");
    brief.reportValidity();
    return;
  }
  await runAction(briefForm, async () => {
    current = null;
    for (const list of [offers, taskCalls, supplierCalls]) list.replaceChildren();
    byId("task-calls-title").hidden = true;
    byId("supplier-calls-title").hidden = true;
    byId("trace-empty").hidden = false;
    byId("requirements").hidden = true;
    byId("task-fields").hidden = true;
    byId("round-count").textContent = "";
    decisionForm.hidden = true;
    setPhase("running", "Negotiating");
    byId("outcome").dataset.status = "running";
    byId("outcome-title").textContent = "Gemini is reading the brief";
    byId("outcome-detail").textContent = "";
    byId("brief-panel").open = false;
    await readEvents(await postJson("/api/negotiations", { brief: brief.value.trim() }), render);
  });
});
byId("brief").addEventListener("input", () => byId("brief").setCustomValidity(""));

decisionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || current?.state !== waiting || !event.submitter) return;
  const focusTarget = byId("outcome-title");
  await runAction(decisionForm, async () => {
    render(await (await postJson(decisionForm.action, { decision: event.submitter.value })).json());
    focusTarget.tabIndex = -1;
    focusTarget.focus({ preventScroll: true });
  });
});

setupPanes();
const taskId = new URLSearchParams(location.search).get("task");
if (taskId) {
  await runAction(briefForm, async () => {
    const path = "/api/negotiations/" + encodeURIComponent(taskId);
    for (let attempt = 0; attempt < 40; attempt++) {
      const response = await fetch(path, { cache: "no-store" });
      if (!response.ok) throw new Error("This negotiation could not be loaded. Start a new negotiation.");
      const snapshot = await response.json();
      if (snapshot.case?.brief) byId("brief").value = snapshot.case.brief;
      byId("brief-panel").open = false;
      render(snapshot);
      if (!["TASK_STATE_SUBMITTED", "TASK_STATE_WORKING"].includes(snapshot.state)) return;
      await new Promise((resolve) => setTimeout(resolve, 1000));
    }
    throw new Error("The negotiation is still running. Reload to check its latest state.");
  });
}
