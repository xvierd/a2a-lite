# A2A Lite 1.4.0 local verification

13 December 2026 · macOS arm64 · local changes on top of `90510268b37620cfce8558f98cb456f03a90d08b`.

The [example report in Spanish](EJEMPLOS.md) lists each script and the limits of its checks. The [migration guide](../../../MIGRATION.md) covers observable changes and the trigger update for existing Python databases. These results apply to the local build. The updated GitHub Actions workflows have only been checked locally. No release was published.

## Package tests

| Runtime | Official SDK | Passed | Skipped | PostgreSQL | Coverage |
| --- | --- | ---: | ---: | --- | --- |
| Python 3.10 | 1.2.2 | 805 | 18 | Off | 91.44% |
| Python 3.11 | 1.3.1 | 805 | 18 | Off | 91.49% |
| Python 3.12 | 1.4.1 | 822 | 1 | On | 92.00% |
| Python 3.13 | 1.4.1 | 805 | 18 | Off | 91.40% |
| Node 20.19.6 | 1.3.0 | 552 | 18 | Off | — |
| Node 22.19.0 | 1.3.0 | 570 | 0 | On | 92.67% |
| Node 24.19.0 | 1.3.0 | 552 | 18 | Off | — |

Python coverage includes branches. Node coverage counts lines. The Python Docker CLI test was skipped on every interpreter because the daemon was offline. The runs without PostgreSQL skipped another 17 Python tests or 18 TypeScript tests. PostgreSQL 16.2 ran locally in an isolated temporary cluster.

The final runs include checks for paused and failed generators, resumption, history, single result delivery, native multipart messages, mounted agents, real local MCP sessions and cancellation during callback DNS resolution. Python 3.10 had lost cancellation when a nested DNS lookup finished at the same time. The regression now passes. Test servers leave process signal handlers alone to isolate SSE shutdown across runs.

## Integration results

| Evidence | Observed result |
| --- | --- |
| [Interoperability](interop.json) | 16 of 16 client/server/binding combinations. Lite clients used JSON-RPC. The official clients also exercised HTTP+JSON. |
| [Selected TCK cases](consumers.json) | 46 of 46 checks across six profiles at revision `5e6f37c`, covering public cards and authenticated operations. Only a subset of the upstream suite was run. |
| [Google ADK](consumers.json) | 30 of 30 cases for each of 2.15.0 and 2.16.1 with SDK 1.4.1, including saved sessions and controlled artifact streams. |
| [Development JS SDK](consumers.json) | The client at `c120cae` passed both transport probes. Lite type checking also passed against its built declarations. The package still targets SDK 1.3.0 and advertises A2A 1.0. |
| [Recovery](durable.json) | Both runtimes passed cross-replica reads, process termination, restart, backup/restore, owner isolation, continuation, remote subscription and cancellation. The local runner invoked PostgreSQL tools directly in place of Docker. |
| [Local load](load.json) | 1,600 requests across four workloads per language, concurrency eight, zero errors. One in-memory server per run, no external model, database or TLS. These figures do not predict production capacity. |

## Examples and distributions

All 46 numbered scripts in the two packages ran. Of these, 37 completed the full exercise. Seven used local model responses and two omitted public HTTPS delivery. No live model calls or public callbacks were made. The additional standalone projects are listed separately in [EJEMPLOS.md](EJEMPLOS.md).

[Package evidence](packages.json) includes SHA-256 checksums and dependency scan results. The Python wheel and source archive each installed into an empty environment. The npm archive passed ESM and CommonJS checks on each Node version in the table without the optional MCP peer. Both CLI entry points worked and the generated TypeScript starter accepted an HTTP request. The Spanish and English quick starts were copied from the guides and run against the installed packages. Both Python and TypeScript returned the expected greetings.

The Python in-process test client may emit a Starlette deprecation warning about HTTPX. The greeting and assertions passed. On Node 20.11.1 an older CommonJS loader could not load an upstream ESM dependency. For CommonJS, use a Node version tested above.

Ruff, ESLint, formatting checks, TypeScript builds and both NodeNext and Bundler example type checks passed. The npm and Python dependency audits reported no known advisories in their checked sets. The Python audit excluded the editable project itself.

## Repeat the checks

Use the [interoperability setup](../../interop/README.md), [consumer and TCK instructions](../../qualification/README.md), and [upstream JS runner](../../upstream-js/README.md). The [CI workflow](../../../.github/workflows/ci.yml) describes the package commands and matrix. Service-specific tests require the corresponding local services.
