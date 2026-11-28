"""
Battleship Arena - agent vs agent over the real A2A protocol.

Launches two BattleshipAgent instances on their own ports and
a spectator server that serves the web UI plus two plain-JSON endpoints
(/arena/state, /arena/new) — the only non-A2A endpoints, allowed for
spectating. All game moves are real A2A SendMessage calls made with the
a2a-lite client (AgentNetwork).

Turn flow (all A2A):
    arena -> next_shot(attacker)
    arena -> receive_shot(defender, row, col)
    arena -> report_shot_result(attacker, row, col, result, ship)

ArenaEngine is decoupled from the transport: it takes an async `call`
callable, so production uses real A2A calls and tests use in-process stubs.

Ports (configurable via env):
    ARENA_PORT        spectator server   (default 8793)
    ARENA_PORT_A      internal agent A   (default 8791)
    ARENA_PORT_B      internal agent B   (default 8792)
"""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path
from time import perf_counter
from typing import Any
from uuid import uuid4

import uvicorn
from agent import BattleshipAgent
from game import SIZE

# async (player_name, skill, params) -> result dict
ArenaCaller = Callable[[str, str, dict], Awaitable[Any]]

ROWS = "ABCDEFGHIJ"
MAX_TURNS = 2 * SIZE * SIZE
TRACE_LIMIT = 2 + 3 * MAX_TURNS
logger = logging.getLogger(__name__)


def cell_label(row: int, col: int) -> str:
    return f"{ROWS[row]}{col + 1}"


class ArenaEngine:
    """Plays a full Battleship match through a caller, tracking spectator state.

    The caller performs `skill` on `player` and returns the result dict.
    In production it is a real A2A call; in tests it can be a stub.
    """

    def __init__(
        self,
        call: ArenaCaller,
        players: tuple[str, str] = ("A", "B"),
        max_turns: int = MAX_TURNS,
        delay: float = 0.0,
        agents: dict[str, dict[str, str]] | None = None,
    ):
        self.call = call
        self.players = players
        self.max_turns = min(max_turns, MAX_TURNS)
        self.delay = delay
        self.agents = agents or {}
        self.state: dict[str, Any] = {}
        self._reset_state()

    # ------------------------------------------------------------------
    # Spectator state
    # ------------------------------------------------------------------
    def _reset_state(self) -> None:
        self.state = {
            "match_id": uuid4().hex,
            "status": "starting",
            "turn": 0,
            "max_turns": self.max_turns,
            "winner": None,
            "players": list(self.players),
            "agents": self.agents,
            "scores": {name: {"hits": 0, "sunk": 0} for name in self.players},
            "boards": {
                name: [["", "", "", "", "", "", "", "", "", ""] for _ in range(SIZE)]
                for name in self.players
            },
            "log": [],
            "trace": [],
        }

    def _log(self, message: str) -> None:
        self.state["log"].append(message)
        # Keep the log bounded for the spectator UI.
        if len(self.state["log"]) > 500:
            self.state["log"] = self.state["log"][-500:]

    def snapshot(self) -> dict[str, Any]:
        return self.state

    async def _call_agent(self, player: str, skill: str, params: dict) -> Any:
        trace = self.state["trace"]
        entry = {
            "id": trace[-1]["id"] + 1 if trace else 1,
            "turn": 0 if skill == "new_game" else self.state["turn"] + 1,
            "player": player,
            "skill": skill,
            "params": params,
            "status": "pending",
        }
        trace.append(entry)
        if len(trace) > TRACE_LIMIT:
            del trace[0]

        started = perf_counter()
        try:
            result = await self.call(player, skill, params)
        except asyncio.CancelledError:
            entry["status"] = "canceled"
            raise
        except Exception as exc:
            entry.update(status="error", error=type(exc).__name__)
            self.state["status"] = "failed"
            self._log(f"{skill} failed for {player}.")
            raise
        else:
            rejected = isinstance(result, dict) and (result.get("ok") is False or "error" in result)
            entry.update(status="rejected" if rejected else "ok", result=result)
            return result
        finally:
            entry["duration_ms"] = round((perf_counter() - started) * 1000)

    # ------------------------------------------------------------------
    # Game loop
    # ------------------------------------------------------------------
    async def play(self) -> dict[str, Any]:
        """Play one full match and return the final spectator state."""
        self._reset_state()
        for name in self.players:
            await self._call_agent(name, "new_game", {})
        self._log(f"New battle — {self.players[0]} vs {self.players[1]}")
        self.state["status"] = "running"

        attacker, defender = self.players
        retries = 0
        while self.state["turn"] < self.max_turns and not self.state["winner"]:
            shot = await self._call_agent(attacker, "next_shot", {})
            row, col = shot["row"], shot["col"]
            result = await self._call_agent(defender, "receive_shot", {"row": row, "col": col})

            if result.get("already_shot"):
                # Should not happen with a sane strategy; do not burn a turn.
                retries += 1
                if retries > 50:
                    self._log("Battle stopped after too many repeated shots.")
                    self.state["status"] = "finished"
                    return self.state
                continue
            retries = 0

            await self._call_agent(
                attacker,
                "report_shot_result",
                {
                    "row": row,
                    "col": col,
                    "result": result["result"],
                    "ship": result.get("ship") or "",
                },
            )

            outcome = result["result"]
            self.state["boards"][defender][row][col] = outcome
            score = self.state["scores"][attacker]
            if outcome in ("hit", "sunk"):
                score["hits"] += 1
            label = cell_label(row, col)
            shooter = attacker
            if shot.get("source") == "gemini":
                shooter += " (Gemini)"
            elif shot.get("source") == "hunter":
                shooter += " (Hunter fallback)"
            if outcome == "miss":
                self._log(f"{shooter}: {label} — Miss 🌊")
            elif outcome == "hit":
                self._log(f"{shooter}: {label} — Hit 💥")
            else:
                score["sunk"] += 1
                self._log(f"{shooter}: {label} — Sank {result.get('ship')} ☠️")

            self.state["turn"] += 1
            if result.get("game_over"):
                self.state["winner"] = attacker
                self._log(f"🏆 {attacker} wins in {self.state['turn']} turns.")
                break

            attacker, defender = defender, attacker
            if self.delay:
                await asyncio.sleep(self.delay)

        if not self.state["winner"]:
            self._log("Turn limit reached. Draw.")
        self.state["status"] = "finished"
        return self.state


# ----------------------------------------------------------------------
# Production wiring: two real agents + AgentNetwork caller
# ----------------------------------------------------------------------
async def make_a2a_caller(endpoints: dict[str, str]) -> tuple[ArenaCaller, dict[str, dict[str, str]]]:
    """Discover both cards and send real A2A requests to their advertised interfaces."""
    from a2a_lite import AgentNetwork

    network = AgentNetwork(endpoints)
    agents = {}
    for player in endpoints:
        card = await network.discover(player)
        agents[player] = {
            "endpoint": card.url,
            "card_url": f"{card.discovery_url.rstrip('/')}/.well-known/agent-card.json",
        }

    async def call(player: str, skill: str, params: dict) -> Any:
        return await network.call(player, skill, **params)

    return call, agents


class ArenaManager:
    """Owns the current game task so /arena/new can start a fresh match."""

    def __init__(self, engine: ArenaEngine):
        self.engine = engine
        self._task: asyncio.Task | None = None
        self._lock = asyncio.Lock()

    async def start_game(self) -> None:
        async with self._lock:
            await self._cancel_current()
            self._task = asyncio.create_task(self.engine.play())

    async def stop_game(self) -> None:
        async with self._lock:
            await self._cancel_current()

    async def _cancel_current(self) -> None:
        task, self._task = self._task, None
        if task is not None:
            task.cancel()
            (result,) = await asyncio.gather(task, return_exceptions=True)
            if isinstance(result, Exception):
                logger.error("Battle interrupted (%s).", type(result).__name__)


def build_spectator_app(manager: ArenaManager, static_dir: Path):
    """Starlette app: UI on GET / plus the two plain-JSON arena endpoints."""
    from starlette.applications import Starlette
    from starlette.responses import FileResponse, JSONResponse
    from starlette.routing import Route

    index = static_dir / "index.html"

    async def serve_index(request):
        return FileResponse(index)

    async def arena_state(request):
        return JSONResponse(manager.engine.snapshot())

    async def arena_new(request):
        await manager.start_game()
        return JSONResponse({"ok": True})

    @asynccontextmanager
    async def lifespan(app):
        await manager.start_game()
        try:
            yield
        finally:
            await manager.stop_game()

    return Starlette(
        routes=[
            Route("/", serve_index, methods=["GET"]),
            Route("/arena/state", arena_state, methods=["GET"]),
            Route("/arena/new", arena_new, methods=["POST"]),
        ],
        lifespan=lifespan,
    )


async def run_arena() -> None:
    static_dir = Path(__file__).parent / "static"

    port_a = int(os.environ.get("ARENA_PORT_A", "8791"))
    port_b = int(os.environ.get("ARENA_PORT_B", "8792"))
    port_arena = int(os.environ.get("ARENA_PORT", "8793"))

    strategy_a = os.environ.get("ARENA_STRATEGY_A", "hunter")
    strategy_b = os.environ.get("ARENA_STRATEGY_B", "random")
    name_a = os.environ.get("ARENA_NAME_A", f"Captain {strategy_a.title()}")
    name_b = os.environ.get("ARENA_NAME_B", f"Admiral {strategy_b.title()}")
    max_turns = int(os.environ.get("ARENA_MAX_TURNS", str(MAX_TURNS)))
    if max_turns < 1 or name_a == name_b:
        raise ValueError("The arena requires a positive turn limit and distinct player names.")

    player_a = BattleshipAgent(name_a, strategy_a)
    player_b = BattleshipAgent(name_b, strategy_b)
    async with AsyncExitStack() as stack:
        runtime_a = await stack.enter_async_context(await player_a.agent.start(port=port_a))
        runtime_b = await stack.enter_async_context(await player_b.agent.start(port=port_b))
        print(f"{name_a} ({strategy_a}): {runtime_a.url}", flush=True)
        print(f"{name_b} ({strategy_b}): {runtime_b.url}", flush=True)
        print(f"Spectator URL: http://localhost:{port_arena}/?mode=arena", flush=True)

        caller, agents = await make_a2a_caller({name_a: runtime_a.url, name_b: runtime_b.url})
        engine = ArenaEngine(caller, players=(name_a, name_b), max_turns=max_turns, delay=0.4, agents=agents)
        app = build_spectator_app(ArenaManager(engine), static_dir)
        host = "127.0.0.1" if "gemini" in (strategy_a, strategy_b) else "0.0.0.0"
        server = uvicorn.Server(uvicorn.Config(app, host=host, port=port_arena, log_level="info"))
        await server.serve()


def main() -> None:
    try:
        asyncio.run(run_arena())
    except (RuntimeError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
