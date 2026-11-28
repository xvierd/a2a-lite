"""Run a local release review, resume a task, or compare direct and A2A calls."""

import argparse
import asyncio
import json
import math
import os
from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from time import perf_counter

import httpx
from a2a_lite import RemoteAgentError
from dotenv import dotenv_values
from google.adk.runners import InMemoryRunner
from policy import HERE, Evidence, Report, evaluate, load_cases
from pydantic import ValidationError
from review_client import PilotError, ReviewPeer, connect_peer, gemini_runner, narrate
from server import PORT, api_token, build_verifier, local_key

DEFAULT_CASE = "release-1.3.0"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
DEFAULT_STATE = HERE / "build" / "state"


def print_json(result: dict) -> None:
    print(json.dumps(result, ensure_ascii=False, indent=2))


def load_key() -> str:
    key = os.environ.get("GEMINI_API_KEY") or dotenv_values(HERE / ".env", interpolate=False).get("GEMINI_API_KEY")
    if not key or not key.strip():
        raise PilotError(f"Set GEMINI_API_KEY in {HERE / '.env'} to use --gemini.")
    return key.strip()


def load_evidence(args: argparse.Namespace) -> Evidence:
    if args.evidence:
        return Evidence.model_validate_json(args.evidence.read_text(encoding="utf-8"))
    return load_cases()[args.case].evidence


@asynccontextmanager
async def open_peer(args: argparse.Namespace) -> AsyncIterator[ReviewPeer]:
    key = local_key(args.state_dir)
    async with AsyncExitStack() as stack:
        url = args.url
        if url is None:
            verifier = await build_verifier(args.state_dir, key)
            runtime = await verifier.start()
            stack.push_async_callback(runtime.stop)
            url = runtime.url
        yield await stack.enter_async_context(connect_peer(url, api_token(key)))


def p95(values: list[float]) -> float:
    return round(sorted(values)[math.ceil(0.95 * len(values)) - 1], 2)


def benchmark_stats(rows: list[dict], rates: tuple[float, float] | None) -> dict:
    stats = {
        "correct": sum(row["correct"] for row in rows),
        "verification_p95_ms": p95([row["verification_ms"] for row in rows]),
        "total_p95_ms": p95([row["total_ms"] for row in rows]),
    }
    if "gemini" in rows[0]:
        responses = [row["gemini"] for row in rows]
        stats["gemini_agreement"] = sum(item["agrees_with_report"] for item in responses)
        if all(item["input_tokens"] is not None and item["output_tokens"] is not None for item in responses):
            input_tokens = sum(item["input_tokens"] for item in responses)
            output_tokens = sum(item["output_tokens"] for item in responses)
            stats.update(input_tokens=input_tokens, output_tokens=output_tokens)
            if rates is not None:
                total = (input_tokens * rates[0] + output_tokens * rates[1]) / 1_000_000
                stats["estimated_usd_per_review"] = round(total / len(rows), 8)
    return stats


async def summary_for(runner: InMemoryRunner, report: Report) -> dict:
    summary = await narrate(runner, report)
    return {**asdict(summary), "agrees_with_report": summary.decision == report.decision}


async def benchmark(peer: ReviewPeer, runner: InMemoryRunner | None, args: argparse.Namespace) -> int:
    cases = load_cases()
    await peer.review(cases[DEFAULT_CASE].evidence)  # Exclude discovery from the steady-state timings.
    paths = {"direct": [], "a2a": []}
    mismatches = []
    for index, (name, case) in enumerate(cases.items()):
        reports = {}
        order = ("direct", "a2a") if index % 2 == 0 else ("a2a", "direct")
        for path in order:
            start = perf_counter()
            report = evaluate(case.evidence) if path == "direct" else (await peer.review(case.evidence)).report
            row = {"case": name, "correct": report.decision == case.expected}
            row["verification_ms"] = (perf_counter() - start) * 1000
            if runner:
                row["gemini"] = await summary_for(runner, report)
            row["total_ms"] = (perf_counter() - start) * 1000
            reports[path] = report
            paths[path].append(row)
        if reports["direct"] != reports["a2a"] or reports["direct"].decision != case.expected:
            mismatches.append(name)

    rates = (args.input_usd, args.output_usd) if args.input_usd is not None else None
    stats = {path: benchmark_stats(rows, rates) for path, rows in paths.items()}
    print_json({"cases": len(cases), "model": args.model if runner else None, "mismatches": mismatches, **stats})
    return int(bool(mismatches))


async def run(args: argparse.Namespace) -> int:
    if args.command == "serve":
        verifier = await build_verifier(args.state_dir, local_key(args.state_dir))
        runtime = await verifier.start(port=args.port)
        try:
            print(f"A2A verifier listening at {runtime.url}", flush=True)
            await asyncio.Event().wait()
        finally:
            await runtime.stop()
        return 0

    evidence = load_evidence(args) if args.command in {"review", "resume"} else None
    async with AsyncExitStack() as stack:
        runner = None
        if getattr(args, "gemini", False):
            runner = await stack.enter_async_context(gemini_runner(load_key(), args.model))
        peer = await stack.enter_async_context(open_peer(args))
        if args.command == "benchmark":
            return await benchmark(peer, runner, args)
        if args.command == "status":
            task = await peer.status(args.task_id)
        else:
            assert evidence is not None
            if args.command == "resume":
                task = await peer.resume(args.task_id, evidence)
            else:
                task = await peer.review(evidence)
        result = {
            "task_id": task.task_id,
            "state": task.state,
            "report": task.report.model_dump(mode="json"),
            "detail": task.detail,
        }
        try:
            if runner:
                result["gemini"] = await summary_for(runner, task.report)
        finally:
            print_json(result)
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE, help="Directory for local SQLite state and its key")
    parser.add_argument("--url", help="URL of a local verifier running in another process")
    commands = parser.add_subparsers(dest="command", required=True)

    serve = commands.add_parser("serve", help="Start the A2A verifier on 127.0.0.1")
    serve.add_argument("--port", type=int, default=PORT)
    status = commands.add_parser("status", help="Look up a task by ID")
    status.add_argument("task_id")

    review = commands.add_parser("review", help="Review a release tag with ADK")
    resume = commands.add_parser("resume", help="Add evidence to an existing task")
    resume.add_argument("task_id")
    cases = tuple(load_cases())
    for command in (review, resume):
        evidence = command.add_mutually_exclusive_group(required=command is resume)
        evidence.add_argument("--case", choices=cases, default=DEFAULT_CASE, help="Built-in case")
        evidence.add_argument("--evidence", type=Path, help="JSON evidence file")

    bench = commands.add_parser("benchmark", help="Compare direct and A2A calls across the 20 cases")
    bench.add_argument("--input-usd", type=float, help="USD per million input tokens")
    bench.add_argument("--output-usd", type=float, help="USD per million output tokens")
    for command in (review, resume, bench):
        command.add_argument("--gemini", action="store_true", help="Write the summary with the Gemini API")
        command.add_argument("--model", default=os.getenv("GEMINI_MODEL", DEFAULT_MODEL))

    args = parser.parse_args()
    if args.command == "benchmark":
        rates = (args.input_usd, args.output_usd)
        if any(rate is not None for rate in rates) and (
            not args.gemini or any(rate is None or not math.isfinite(rate) or rate < 0 for rate in rates)
        ):
            parser.error("Use --gemini and provide both rates as nonnegative numbers.")
    return args


def main() -> None:
    try:
        code = asyncio.run(run(parse_args()))
    except KeyboardInterrupt:
        code = 130
    except ValidationError as exc:
        fields = [".".join(map(str, item["loc"])) for item in exc.errors(include_input=False)]
        raise SystemExit("Invalid data in " + ", ".join(fields)) from None
    except (PilotError, RemoteAgentError) as exc:
        raise SystemExit(str(exc)) from None
    except (TimeoutError, OSError, httpx.TransportError) as exc:
        raise SystemExit(f"Connection or local state error ({type(exc).__name__}).") from None
    raise SystemExit(code)


if __name__ == "__main__":
    main()
