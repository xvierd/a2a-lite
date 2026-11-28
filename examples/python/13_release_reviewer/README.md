# Local release reviewer with Google ADK and Gemini

Google ADK discovers the `review_release` skill in the A2A Lite agent card and sends evidence through A2A 1.0 over JSON-RPC. The verifier issues a decision with source links and stores the task in SQLite. A second ADK agent uses Gemini to summarize the decision and check results.

## Run your first review

From the repository root, set up the example with Python 3.13 and `uv`.

```sh
cd examples/python/13_release_reviewer
uv sync --python 3.13
```

Create a Gemini API key, then run the zsh command from the example directory to save it in the Git-ignored `.env`. The prompt hides the key as you enter it. [Google AI Studio](https://aistudio.google.com/apikey)

```zsh
(
  umask 077
  read -rs 'pilot_gemini_key?Paste your GEMINI_API_KEY and press Enter: '
  printf '\n'
  if [[ -n $pilot_gemini_key ]]; then
    printf 'GEMINI_API_KEY=%s\n' "$pilot_gemini_key" > .env
    chmod 600 .env
  fi
)
```

```sh
.venv/bin/python pilot.py review --gemini
```

The review uses recorded evidence for `python/v1.3.0`. Its JSON output includes the task ID, decision, source links, Gemini summary, and token counts. Read the decision in `report.decision`. Use `--gemini` to enable external calls and `--model` to select a model. An exported `GEMINI_API_KEY` takes precedence over the example's `.env`. [1.3.0 release evidence](../../../tests/evidence/2026-11-20-1.3.0/README.md) · [Gemini 3.5 Flash-Lite](https://aistudio.google.com/docs/models/gemini-3.5-flash-lite)

## Review your own release

Save a JSON file with the release tag, full lowercase commit SHA, and a `checks` object. Supply a commit, status, and source link for each check. The client sends the file to the local verifier, which includes the source links in the report.

```json
{
  "tag": "python/v1.3.0",
  "commit": "e86e340b0fe1386e0e23e9b1e65ee93c529adb0c",
  "checks": {
    "ci": {
      "status": "passed",
      "commit": "e86e340b0fe1386e0e23e9b1e65ee93c529adb0c",
      "source": "https://github.com/xvierd/a2a-lite/actions/runs/44842022765"
    }
  }
}
```

```sh
.venv/bin/python pilot.py review --evidence release.json --gemini
```

The required checks are `ci` for the test matrix, `interop` for compatibility, and `package` for the target registry (`python` or `npm`). Each check has status `passed`, `failed`, or `pending`. A failure on the target commit yields `blocked`. If all three checks pass on that commit, the decision is `ready`. A missing or pending check, or one for another commit, yields `needs_evidence` when no failed check blocks the release.

## Pause and resume a task

```sh
.venv/bin/python pilot.py review --case missing-package
.venv/bin/python pilot.py status TASK_ID
.venv/bin/python pilot.py resume TASK_ID --case add-package
```

Replace `TASK_ID` with the `task_id` from the first result. Each command starts and stops the local server. The first leaves the task in `TASK_STATE_INPUT_REQUIRED`. The last adds the packaging check and completes the same task. Runtime files and the local credential live in `build/state/` by default. Place `--state-dir` before the subcommand to select another directory.

## Compare direct and A2A reviews

```sh
.venv/bin/python pilot.py benchmark
```

The benchmark compares the full report and expected decision across 20 cases, including one recorded release and 19 synthetic cases. It reports the p95 verification time and total time for the local function and the Python A2A server. A2A timings include loopback HTTP, ADK, and SQLite. Before measuring, the client discovers the agent and completes one review.

With `benchmark --gemini`, both routes use the same model and prompt. The benchmark makes 40 Gemini calls and reports how often the summary matches the decision, along with token counts. Pass `--input-usd` and `--output-usd` with the per-million-token rates to estimate the cost of each review. [Gemini pricing](https://aistudio.google.com/docs/pricing)

## Try the same client against TypeScript

Install the TypeScript dependencies with `npm ci --prefix ../../../packages/typescript` if needed. Run a review on the Python server to create the local credential, then start the TypeScript verifier.

```sh
.venv/bin/python pilot.py review
../../../packages/typescript/node_modules/.bin/tsx verifier.mts
```

From another terminal in the same directory, point ADK at the TypeScript port.

```sh
.venv/bin/python pilot.py --url http://127.0.0.1:8797 review --gemini
.venv/bin/python pilot.py --url http://127.0.0.1:8797 benchmark
```

The TypeScript server runs the shared Python policy in a subprocess and stores its tasks in memory. Use the Python server with SQLite to resume tasks across restarts. To run it in a separate terminal, start `pilot.py serve` and point the client at `http://127.0.0.1:8796`.
