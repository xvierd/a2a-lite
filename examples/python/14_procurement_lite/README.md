# GPU capacity negotiation with Gemini

The buyer uses Gemini to interpret a natural-language brief and draft counteroffers. The supplier is a separate A2A Lite agent with its own simulated capacity catalog. The buyer checks each quote against the budget, delivery deadline, and support requirement. The maximum budget stays in the buyer's checks.

With the sample brief, the buyer asks for a lower price after the USD 5,300 quote. The USD 4,450 option arrives too late. Gemini then asks for reserved capacity with prepayment subject to human approval. The supplier quotes USD 4,750 with delivery in 48 hours and 24/7 support.

## Run locally

Use the Python environment already set up for the release reviewer. Run these commands from the repository root. [Release reviewer setup](../13_release_reviewer/README.md)

```sh
uv sync --project examples/python/13_release_reviewer --python 3.13
examples/python/13_release_reviewer/.venv/bin/python examples/python/14_procurement_lite/main.py
```

The service reads `GEMINI_API_KEY` from the current environment, this example's `.env`, or the release reviewer's `.env`, in that order. Set `PROCUREMENT_GEMINI_MODEL` to choose a model. Use `--port` to change the default port of 8795. Both agents listen on separate ephemeral loopback ports. [Open the negotiation](http://127.0.0.1:8795/)

Expand **Buyer brief** to change the scenario. Use a sample brief with a USD budget and a delivery deadline. Gemini receives the brief and the offer data needed to draft counteroffers. The two agents exchange the quotes over A2A 1.0, and the demo server relays updates to the UI.

## Inspect the approval gate

The buyer exposes a tracked task, observed over `SendStreamingMessage` and `GetTask`. A qualifying prepaid quote moves the task into `TASK_STATE_INPUT_REQUIRED`. Approving or declining sends `SendMessage` with the original task and context IDs. Approval asks the supplier to confirm the existing quote. Declining closes the negotiation. Both decisions return the same task in `TASK_STATE_COMPLETED`.

Expand **A2A trace** to inspect the actual calls, terms, and task IDs. The address bar keeps the task ID for reopening the result while the service is running. This example stores tasks in memory and uses a simulated catalog and payment decision.
