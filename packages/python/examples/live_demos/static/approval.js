import { appendTrace, byId, postJson, setPhase, setupPanes } from "./common.js";

const waiting = "TASK_STATE_INPUT_REQUIRED";
const decisions = { approve: "Approved", revise: "Changes requested", reject: "Rejected" };
const draft = byId("draft-form");
const review = byId("decision-form");
const log = byId("events");
let currentTask;
let busy = false;

function updateOutcome(status, value, detail = "") {
  byId("result").dataset.status = status;
  byId("result-value").textContent = value;
  byId("result-detail").textContent = detail;
}

function updateSteps(current) {
  for (const [index, step] of [...byId("steps").children].entries()) {
    step.dataset.status = index < current ? "done" : index === current ? "current" : "upcoming";
    if (index === current) step.setAttribute("aria-current", "step");
    else step.removeAttribute("aria-current");
  }
}

function updateUrl(taskId) {
  const path = taskId ? "/approval?task=" + encodeURIComponent(taskId) : "/approval";
  history.replaceState(null, "", path);
}

function renderTask(payload) {
  currentTask = payload.task;
  const needsDecision = currentTask.state === waiting;
  draft.hidden = true;
  byId("review-document").hidden = false;
  review.hidden = !needsDecision;
  byId("new-review").hidden = needsDecision;
  byId("task-id").textContent = currentTask.id;
  byId("task-state").textContent = currentTask.state;
  byId("document-title").textContent = currentTask.document.title;
  byId("document-body").textContent = currentTask.document.body;
  updateSteps(needsDecision ? 1 : 2);
  if (needsDecision) {
    setPhase("waiting", "Awaiting decision");
    updateOutcome("waiting", "Human input required", "The agent will resume this task with your decision.");
  } else {
    setPhase("success", "Task completed");
    updateOutcome(
      currentTask.decision === "approve" ? "success" : "ready",
      decisions[currentTask.decision],
      currentTask.note || "The decision completed the same task.",
    );
  }
  updateUrl(currentTask.id);

  for (const call of payload.calls) {
    const title = call.method === "SendMessage" ? call.source + " → Review agent" :
      call.response.status.state === waiting ? "Task waiting for input" : "Task completed";
    appendTrace(log, title, {
      endpoint: "POST " + call.endpoint,
      headers: { "A2A-Version": "1.0" },
      method: call.method,
      ...(call.skill && { skill: call.skill }),
      params: call.params,
      ...(call.response && { response: call.response }),
    }, { method: call.method });
  }
}

async function runAction(form, load) {
  if (busy) return;
  busy = true;
  const buttons = form.querySelectorAll("button");
  for (const button of buttons) button.setAttribute("aria-disabled", "true");
  byId("error").textContent = "";
  try {
    renderTask(await load());
  } catch (error) {
    byId("error").textContent = error.message;
  } finally {
    for (const button of buttons) button.setAttribute("aria-disabled", "false");
    busy = false;
  }
}

draft.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy) return;
  const values = Object.fromEntries(new FormData(draft));
  await runAction(draft, async () => (await postJson("/api/approvals", values)).json());
  if (event.submitter && review.getClientRects().length) byId("decision-title").focus({ preventScroll: true });
});

review.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (busy || !currentTask || currentTask.state !== waiting || !event.submitter) return;
  const params = { decision: event.submitter.value, note: review.elements.note.value };
  const url = "/api/approvals/" + currentTask.id + "/decision";
  await runAction(review, async () => (await postJson(url, params)).json());
  if (!byId("new-review").hidden) byId("new-review").focus({ preventScroll: true });
});

byId("new-review").addEventListener("click", () => {
  currentTask = null;
  draft.hidden = false;
  review.reset();
  byId("review-document").hidden = true;
  byId("new-review").hidden = true;
  byId("error").textContent = "";
  log.replaceChildren();
  byId("trace-empty").hidden = false;
  updateSteps(0);
  setPhase("ready", "Ready");
  updateOutcome("ready", "Waiting for a draft");
  updateUrl();
  draft.elements.title.focus();
});

setupPanes();
updateSteps(0);
const query = new URLSearchParams(location.search);
const taskId = query.get("task");
if (taskId) {
  await runAction(draft, async () => {
    const response = await fetch("/api/approvals/" + encodeURIComponent(taskId), { cache: "no-store" });
    if (!response.ok) throw new Error("This review could not be loaded. Submit a draft to start again.");
    return response.json();
  });
} else if (query.get("demo") === "1") {
  draft.requestSubmit();
}
