# External consumer and conformance qualification

Run these commands from the repository root after installing the [interop fixture dependencies](../interop/README.md#setup). All servers use ephemeral loopback ports. Fixture Python defaults to `packages/python/.venv/bin/python`. Set `A2ALITE_TEST_PYTHON` to use another interpreter. Prepare the independent consumer environments before running the checks.

## PR and periodic TCK jobs

Use the TCK's own Python 3.15 environment and lockfile. The wrapper verifies the Git revision and requires a clean TCK checkout.

```sh
TCK_DIR="$(mktemp -d)"
git clone https://github.com/a2aproject/a2a-tck.git "$TCK_DIR"
git -C "$TCK_DIR" checkout --detach 5e6f37c2d38eb3d7684686243c34d365c83df49b
uv sync --project "$TCK_DIR" --python 3.15 --locked --no-dev
```

The PR job runs six upstream MUST tests against each of the two public cards.

```sh
"$TCK_DIR/.venv/bin/python" -m pytest -q tests/qualification/test_tck.py -k cards \
  --tck-checkout="$TCK_DIR" --junitxml=reports/tck-cards.xml
```

The periodic job checks the public cards and authenticated operations on the four supported server and binding combinations.

```sh
"$TCK_DIR/.venv/bin/python" -m pytest -q tests/qualification/test_tck.py \
  --tck-checkout="$TCK_DIR" --junitxml=reports/tck-periodic.xml --tck-results=reports/tck-details
```

The periodic profile includes 46 upstream test executions.

| Scope | Server fixtures | Upstream tests per fixture |
| --- | --- | --- |
| Agent card | Python, TypeScript | 6 covering public discovery, required fields, schema and interface declarations. The wrapper also checks the expected bindings and protocol version. |
| JSON-RPC | Python, TypeScript | 10 covering envelope/schema, JSON and SSE media types, SSE event envelopes and results, camelCase, enum serialization and missing-task Get/Cancel/Subscribe errors. |
| HTTP+JSON | Python, TypeScript | 7 covering unary response schema, success status, SSE media type, camelCase, enum serialization and missing-task Get/Cancel status codes. |

The operation profiles use the configured multiskill text route for the TCK's plain-text messages. An isolated pytest plugin supplies the disposable API key on requests to the fixture's loopback origin. Cards are retrieved anonymously. The TCK test IDs are listed in [test_tck.py](test_tck.py). The wrapper checks the upstream exit status, JUnit test count and every selected test outcome. An upstream skip, including a transport failure reported as a skip, fails the profile. Use `--tck-results=reports/tck-details` on either job to retain the upstream test names, individual outcomes and logs.

The pinned TCK also defines scenarios keyed by message ID prefixes, including task completion, input-required continuation, artifact generation, history and push delivery. These fixtures dispatch by skill or configured text entry. Those scripted scenarios, optional gRPC service, extended cards, and SHOULD/MAY requirements are outside these profiles. The non-selected SHOULD card check concerns custom binding identifiers.

## Google ADK on pull requests and periodic runs

Use a separate Python 3.13 environment so that installing the consumer does not change the Lite server dependencies.

```sh
for version in 2.15.0 2.16.1; do
  ADK_ENV="$(mktemp -d)/adk"
  uv venv --python 3.13 "$ADK_ENV"
  uv pip install --python "$ADK_ENV/bin/python" "google-adk[a2a]==$version" 'a2a-sdk[http-server]==1.4.1' 'pytest==9.0.2'
  A2ALITE_ADK_VERSION="$version" "$ADK_ENV/bin/python" -m pytest -q tests/qualification/test_adk.py \
    --junitxml="reports/google-adk-$version.xml" || exit 1
done
```

ADK discovers each agent and runs in memory without a model or API account. Each version runs 30 cases, including 26 against the two Lite servers and four against a controlled peer. Each checks the live ADK events and the reloaded session.

- Both values of `use_legacy` exercise a unary Message and the ordered stream `one`, `two`, `three` through JSON-RPC. A failed skill must produce a failed Task and the ADK error code `A2A_TASK_FAILED` in both unary and streaming calls.
- With no configured text route, Python and TypeScript return a Message containing a structured `SkillNotFoundError` diagnostic. Each diagnostic must identify the available skills. With `A2ALITE_INTEROP_TEXT_ENTRY=1`, each server echoes the same free text and still dispatches an explicitly named skill.
- Each Lite server returns its assigned task ID as one complete artifact. Both modes must surface and persist the result exactly once.
- A separate HTTP peer splits an artifact across two updates, with and without `lastChunk` on the second update. Both versions preserve the complete artifact in task metadata. ADK 2.15.0 also saves the combined text. ADK 2.16.1 saves only the marked final fragment as text and saves no text without the marker. [ADK change](https://github.com/google/adk-python/releases/tag/v2.15.1)

The ADK JUnit report records the client versions, Lite Git revision, and observed `A2A-Extensions` request header for each unary greeting. The audited version pair sent no such header in either mode against both Lite fixtures. These mode tests exercise ADK configuration and session behavior. Extension negotiation with a peer that advertises the Google extension requires separate coverage.
