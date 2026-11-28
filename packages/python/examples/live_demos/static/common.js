export const byId = (id) => document.getElementById(id);

export function setupPanes() {
  const workspace = document.querySelector(".workspace");
  const buttons = document.querySelectorAll("[data-show]");
  for (const button of buttons) {
    button.addEventListener("click", () => {
      workspace.dataset.pane = button.dataset.show;
      for (const option of buttons) option.setAttribute("aria-pressed", String(option === button));
    });
  }
}

export function setPhase(status, text) {
  const phase = byId("phase");
  phase.dataset.status = status;
  phase.textContent = text;
}

export async function postJson(url, payload) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!response.ok) throw new Error(await response.text());
  return response;
}

export async function readEvents(response, onEvent) {
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let pending = "";
  try {
    while (true) {
      const { value, done } = await reader.read();
      if (done) break;
      pending += value;
      const lines = pending.split("\n");
      pending = lines.pop();
      for (const line of lines) {
        if (line.trim()) onEvent(JSON.parse(line));
      }
    }
    if (pending.trim()) onEvent(JSON.parse(pending));
  } finally {
    await reader.cancel().catch(() => {});
  }
}

export function appendTrace(list, title, payload, { time, method } = {}) {
  const stickToEnd = list.scrollHeight - list.clientHeight - list.scrollTop < 30;
  const row = document.createElement("li");
  row.className = "trace-row";
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  if (time !== undefined) {
    const elapsed = document.createElement("span");
    elapsed.className = "trace-time";
    elapsed.textContent = time.toFixed(1) + "s ";
    summary.append(elapsed);
  }
  summary.append(title);
  if (method) {
    const label = document.createElement("code");
    label.className = "trace-method";
    label.textContent = method;
    summary.append(label);
  }
  const data = document.createElement("pre");
  data.textContent = JSON.stringify(payload, null, 2);
  details.append(summary, data);
  row.append(details);
  list.append(row);
  if (list.id === "events" && stickToEnd) list.scrollTop = list.scrollHeight;
  byId("trace-empty").hidden = true;
}
