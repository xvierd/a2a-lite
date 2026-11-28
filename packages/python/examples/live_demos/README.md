# Live A2A Lite demos

Run from the repository root with a Python environment that has A2A Lite installed.

```sh
python -m pip install -e packages/python
python packages/python/examples/20_streaming_negotiation.py ui
```

The demo server listens on loopback at port 8794. Use `ui --port 8800` to choose another port. The agents run on separate ephemeral loopback ports and stop when the demo server stops. Both examples use synthetic inputs and run without a model account.

## Offer negotiation

[Run a sample negotiation](http://127.0.0.1:8794/?demo=1). Change the opening price and budget, then start another negotiation. An opening price of $8,000 and a budget of $4,800 produces a deal on offer five. A budget of $3,000 produces no deal.

The demo calls the review agent through `SendStreamingMessage`. That agent delegates to the proposal agent through a second A2A 1.0 SSE stream. Each offer comes from the proposal agent. The review agent marks the first offer within budget and reads the remaining offers before it returns the decision. The browser receives the events from the demo server as newline-delimited JSON. Expand an entry in **A2A trace** to inspect the method, endpoint, skill arguments, or agent event.

### Run the agents directly

In two terminals, start the proposal agent and the review agent.

```sh
python packages/python/examples/20_streaming_negotiation.py proposal
python packages/python/examples/20_streaming_negotiation.py review
```

From another terminal, send a request with A2A 1.0.

```sh
curl -fsS http://localhost:8788/ \
  -H 'A2A-Version: 1.0' \
  -H 'Content-Type: application/json' \
  --data-binary @- <<'JSON'
{
  "jsonrpc": "2.0",
  "id": "negotiation-example",
  "method": "SendMessage",
  "params": {
    "message": {
      "messageId": "negotiation-example",
      "role": "ROLE_USER",
      "parts": [
        {"text": "{\"skill\":\"negotiate\",\"params\":{\"item\":\"GPU compute block\",\"budget\":85}}"}
      ]
    }
  }
}
JSON
```

## Human approval

[Open a sample review](http://127.0.0.1:8794/approval?demo=1). The document review agent creates a task in `TASK_STATE_INPUT_REQUIRED`. Choose **Approve**, **Request changes**, or **Reject**. The demo sends the decision in a continuation with the original task and context IDs. The agent records the outcome and `GetTask` reads the same task in `TASK_STATE_COMPLETED`.

Use **A2A trace** to inspect the submission, the waiting task, the continuation, and the completed task. The address bar includes the task ID so you can reload or reopen the review while the local server is running. Approval tasks are stored in memory. Decisions apply to the sample draft in the demo.

This uses the document review workflow from the [human-in-the-loop example](../../../../examples/python/09_human_in_loop_lite/README.md) with an A2A task.
