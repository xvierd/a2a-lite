# A2A SDK upgrade and audit follow-ups

## Current interoperability review · 2026-11-20

The [SDK audit and proposed change plan](2026-11-20-auditoria-a2a.md) records the reproduced client defects, stable and unreleased upstream changes, Google ADK checks, missing regression coverage and acceptance criteria for five proposed changes. The October entries below are the delivery history.

Implementation and qualification checklist

- [x] Exercise official client factories and published transports in both directions.
- [x] Repair discovery, tenant handling, JSON-RPC validation and client streaming in both packages.
- [x] Qualify the Python SDK minimum and 1.3.1 and retain the stable TypeScript SDK.
- [x] Exercise paginated tasks, structured events, resubscription and explicit plain-text routing for multiskill agents.
- [x] Run Google ADK, the applicable TCK profiles and PostgreSQL recovery and wire these checks into CI.

The local qualification exercised all 16 Python and TypeScript interoperability cases, 24 Google ADK consumer cases and 46 upstream TCK cases across the fixtures. PostgreSQL crash and restore passed for both implementations. See the [migration guide](../MIGRATION.md) and [conformance profile](../tests/qualification/README.md).

- [x] Publish Python and npm 1.3.0 from the qualified commit, verify the public artifacts and test clean registry installations. [Release evidence](../tests/evidence/2026-11-20-1.3.0/README.md)

## October 2026 delivery history

Scope: finish the findings from the 2026-10-17 SDK maintenance review, verify the result, and prepare the GitHub/release handoff. Future roadmap features outside these findings are separate work.

- [x] Verify latest stable SDKs and protocol; upgrade Python and TypeScript.
- [x] Secure push configuration and delivery in both languages (authentication, task ownership, configuration IDs and callback URLs).
- [x] Select compatible discovery interfaces and propagate authenticated TypeScript principals into SDK operations.
- [x] Close Python gRPC resources and align REST error media types.
- [x] Update migration documentation and audit results.
- [x] Run package suites, builds, lint/format/type checks and an independent review.
- [x] Commit focused changes, push a branch, and verify GitHub CI.

## Verified locally

- Python: 643 passed, one Docker opt-in skip; 91.33% coverage. Full CI lint/format, example compilation and 1.1.0 wheel/sdist builds passed. Independent focused review: 73 tests passed.
- TypeScript: 339 passed across 21 suites; 84.83% line coverage. Typecheck, build, format, lint and persistence example passed (16 existing lint warnings). Package 1.1.0 import/app smoke passed.
- Release workflows: YAML parsed and every shell step passed `bash -n`.
- Cross-language smoke: authenticated calls and SSE streams passed in both Python↔TypeScript directions; unauthenticated calls returned 401 and discovery selected JSON-RPC when listed after HTTP+JSON. Temporary servers and files only.

## GitHub delivery constraint

The HTTPS credential can push package code but GitHub rejects workflow changes because it lacks the `workflow` scope. The configured SSH agent (1Password) failed to sign. The prepared workflow changes remain preserved in local branch `codex/a2a-sdk-upgrade-and-hardening` at `5021344`; branch `codex/a2a-runtime-upgrade` delivers the package changes and documentation with the existing CI definitions. Enabling the GitHub permission or authorizing SSH is required to deliver the workflow improvements.

## Remote verification

- [PR #5](https://github.com/xvierd/a2a-lite/pull/5) was merged on 2026-10-17 at `4d9e655`. [Main CI](https://github.com/xvierd/a2a-lite/actions/runs/39066109738) passed in the five Python and Node environments.
- [CI](https://github.com/xvierd/a2a-lite/actions/runs/39064570880) passed on source commit `ff3b38f`: Python 3.10/3.11/3.12 and Node 20/22.
- [Python dry run](https://github.com/xvierd/a2a-lite/actions/runs/39064641530) and [npm dry run](https://github.com/xvierd/a2a-lite/actions/runs/39064643732) passed; publication was skipped.
- The authorized 1.1.0 [Python publication](https://github.com/xvierd/a2a-lite/actions/runs/39066410666) and [npm publication](https://github.com/xvierd/a2a-lite/actions/runs/39066412902) succeeded from that merge commit. Clean registry installations, CLI and HTTP quickstarts passed; PyPI wheel/sdist hashes match the published build artifacts and npm provenance is available.

## Learning to production: 1.2.0 implementation

Approved on 2026-10-17. See [ROADMAP.md](../ROADMAP.md#learning-to-production-improvement-plan--2026-10-17) for the original acceptance criteria and [OPERATIONS.md](../OPERATIONS.md) for supported behavior and limits.

- [x] Add progressive examples, real protocol task IDs, scoped identities and rotating client credentials in both languages.
- [x] Add managed lifecycle, bounded admission/output/history, graceful shutdown and health diagnostics.
- [x] Implement durable state, ownership, schema setup, encrypted callback configuration, rotation and retention.
- [x] Implement atomic callback handoff, bounded retry/replay and stable delivery IDs for receiver deduplication.
- [x] Implement and exercise two-replica subscription/cancellation, stale-writer fencing and explicit crash reconciliation; document language-specific checkpoint contracts.
- [x] Add cross-language interoperability, official SDK, PostgreSQL crash/restore, package contracts and local load runners.
- [x] Write migration and operator guides; compile and run the progressive examples.
- [x] Record final integrated qualification on frozen source: all four language pairs, two official-SDK profiles, both PostgreSQL failure/restore profiles and 8,000 local load requests passed. See [evidence](../tests/evidence/2026-10-17-1.2.0/README.md).
- [x] Publish 1.2.0 Python/npm from validated merge `7ef5ccc` and verify clean registry installations, PyPI artifact hashes and npm signatures/provenance.
- [ ] Activate expanded CI/release workflows when GitHub workflow permission is available.
- [ ] Qualify an agreed production workload and hardware profile against latency, availability, RPO and RTO targets; include long-duration SSE/callback-outage and network-failure campaigns.
- [ ] Validate the learning sequence with a person unfamiliar with the project.

### Package evidence before integrated release gates

- Python: 685 tests pass without the PostgreSQL opt-in (14 skipped), 89.32% coverage; 28 SQLite/PostgreSQL persistence/recovery cases pass. Lint, format, wheel/sdist and clean installation pass.
- TypeScript: 451 pass without PostgreSQL (17 skipped); default coverage 81.67% statements, 72.29% branches, 81.38% functions and 83.08% lines. With PostgreSQL, 468 pass. Typecheck/build/format pass; lint has zero errors and 16 existing warnings. Clean package Message/Task/SSE/credential-rotation checks pass.
- Independent reviews fixed stale-producer cancellation, cross-replica terminal-stream races, deadline/output limits, paused-task continuation and revoked-subscription replay.

Coordination adapters are opt-in references, not a certification. Arbitrary interrupted functions do not resume automatically, cancellation remains cooperative, and external effects need application idempotency. Workflow drafts are reviewable files, not active checks.

## 1.2.0 remote delivery

- [PR #6](https://github.com/xvierd/a2a-lite/pull/6) merged on 2026-10-17 at `7ef5ccc73d3cf1b75773d40579c7c78001ff73c3`.
- [PR CI](https://github.com/xvierd/a2a-lite/actions/runs/39070418470) and [merge CI](https://github.com/xvierd/a2a-lite/actions/runs/39070566956) passed in five Python and Node environments covering Python 3.10/3.11/3.12 and Node 20/22.
- [Python dry run](https://github.com/xvierd/a2a-lite/actions/runs/39070451741) and [npm dry run](https://github.com/xvierd/a2a-lite/actions/runs/39070453562) passed without publication.
- [Python publication](https://github.com/xvierd/a2a-lite/actions/runs/39070676912) and [npm publication](https://github.com/xvierd/a2a-lite/actions/runs/39070678731) succeeded from that exact merge. Clean installations from both public registries passed CLI/import and authenticated Message/Task/stream checks. Python also passed durable restart and credential rotation; npm passed rotated task ownership and rejected anonymous calls. [Python release evidence](../tests/evidence/2026-10-17-1.2.0/python-release.json) confirms exact wheel/sdist hashes against the workflow artifact; [npm release evidence](../tests/evidence/2026-10-17-1.2.0/npm-release.json) confirms tarball integrity, signatures and provenance for the merge commit.
- At the time, the credential lacked GitHub `workflow` scope and the workflow drafts remained inactive.

## Post-release documentation alignment

- [x] Align the Spanish README, assistant reference and language/example guides with 1.2.0 behavior and the actual publication status.
- [x] Check changed snippets, local links and release instructions; keep this documentation correction separate from package publication.

Validation: local links across all 62 tracked Markdown files; Python constructor signatures and affected snippets, including sync/async test clients and stable authentication; 23 TypeScript snippets under strict type checking plus the executable learning path. `git diff --check` passes. This pass changes Markdown only; PyPI/npm remain 1.2.0.


## 1.2.1 README patch release

Approved on 2026-10-18 for Python and npm. The release kept the same runtime behavior and dependency requirements.

- [x] Bump package metadata to 1.2.1, include corrected READMEs and verify distribution contents plus clean local installation.
- [x] Merge the release commit after CI and dispatch each active publication workflow exactly once.
- [x] Verify public registry versions, README contents, artifact integrity and clean registry installations; record the release evidence.

[PR #9](https://github.com/xvierd/a2a-lite/pull/9) merged as `1e1131b9dee4f16b6993b40d55ed0612f3af17d9`; PR/main CI passed in the five Python and Node environments. Both registries now expose 1.2.1 with the corrected READMEs. Fresh registry installations, Python artifact/CI hashes and npm signatures/provenance passed. See the [1.2.1 release evidence](../tests/evidence/2026-10-18-1.2.1/README.md).
