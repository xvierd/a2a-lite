"""
Tests for the Battleship A2A Lite example.

Covers:
- Pure game logic (game.py): placement, hit/miss/sunk, game_over, already_shot.
- Strategies (strategy.py): hunter probes adjacent cells after a hit.
- Skills through AgentTestClient: new_game / receive_shot / status / report_shot_result.
- ArenaEngine with in-process stubs: a full match ends with a winner.

Run from the repo root with the package venv:
    packages/python/.venv/bin/python -m pytest examples/python/11_battleship_lite -q
"""

import asyncio
import random
import runpy
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).parent))

from a2a_lite import Agent, AgentTestClient, AsyncAgentTestClient  # noqa: E402
from agent import BattleshipAgent  # noqa: E402
from arena import ArenaEngine, ArenaManager, build_spectator_app, run_arena  # noqa: E402
from game import FLEET, Board  # noqa: E402
from gemini_strategy import GeminiStrategy  # noqa: E402
from strategy import HunterStrategy, RandomStrategy  # noqa: E402


@pytest.mark.parametrize("strategy", ["hunter", "random", "gemini"])
def test_standalone_listener(strategy, monkeypatch, capsys):
    monkeypatch.setenv("BATTLESHIP_PORT", "9050")
    monkeypatch.setenv("BATTLESHIP_STRATEGY", strategy)
    monkeypatch.setattr(GeminiStrategy, "from_env", classmethod(lambda cls, rng: cls(rng, "test")))
    with patch("uvicorn.run") as serve:
        runpy.run_path(str(Path(__file__).with_name("agent.py")), run_name="__main__")
    assert serve.call_args.kwargs["host"] == "127.0.0.1"
    assert serve.call_args.kwargs["port"] == 9050
    assert "http://127.0.0.1:9050/.well-known/agent-card.json" in capsys.readouterr().out


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["hunter", "gemini"])
async def test_spectator_listener(strategy, monkeypatch, capsys):
    @asynccontextmanager
    async def runtime(port):
        yield SimpleNamespace(url=f"http://127.0.0.1:{port}")

    async def start(agent, *, port):
        return runtime(port)

    monkeypatch.setattr(Agent, "start", start)
    monkeypatch.setattr("arena.make_a2a_caller", AsyncMock(return_value=(AsyncMock(), {})))
    monkeypatch.setattr(GeminiStrategy, "from_env", classmethod(lambda cls, rng: cls(rng, "test")))
    monkeypatch.setenv("ARENA_PORT", "9051")
    monkeypatch.setenv("ARENA_STRATEGY_A", strategy)
    monkeypatch.setenv("ARENA_STRATEGY_B", "random")
    with patch("uvicorn.Server.serve", autospec=True) as serve:
        await run_arena()
    config = serve.call_args.args[0].config
    assert (config.host, config.port) == ("127.0.0.1", 9051)
    assert "http://127.0.0.1:9051/?mode=arena" in capsys.readouterr().out


# ----------------------------------------------------------------------
# game.py — logic
# ----------------------------------------------------------------------
def test_random_fleet_is_valid_and_complete():
    """Random placement: full fleet, in bounds, no overlaps."""
    for seed in range(10):
        board = Board(random.Random(seed))
        assert sorted(s.name for s in board.ships) == sorted(name for name, _ in FLEET)
        occupied = set()
        for ship, (name, length) in zip(board.ships, FLEET):
            assert ship.name == name
            assert len(ship.cells) == length
            for r, c in ship.cells:
                assert 0 <= r < 10 and 0 <= c < 10
                assert (r, c) not in occupied
                occupied.add((r, c))
        assert len(occupied) == sum(length for _, length in FLEET)


def test_miss_hit_sunk_and_game_over():
    board = Board(place_random=False)
    board.add_ship("destroyer", [(0, 0), (0, 1)])
    board.add_ship("submarine", [(2, 2), (3, 2), (4, 2)])

    miss = board.receive_shot(5, 5)
    assert miss["result"] == "miss" and miss["ship"] is None
    assert not miss["game_over"]

    hit = board.receive_shot(0, 0)
    assert hit["result"] == "hit" and hit["ship"] == "destroyer"
    assert hit["cells"] is None

    sunk = board.receive_shot(0, 1)
    assert sunk["result"] == "sunk" and sunk["ship"] == "destroyer"
    assert sunk["cells"] == [[0, 0], [0, 1]]
    assert board.ships_remaining == 1
    assert not board.game_over

    for cell in [(2, 2), (3, 2)]:
        assert board.receive_shot(*cell)["result"] == "hit"
    final = board.receive_shot(4, 2)
    assert final["result"] == "sunk"
    assert final["game_over"] is True
    assert board.game_over


def test_already_shot_returns_clear_error():
    board = Board(random.Random(0))
    first = board.receive_shot(3, 3)
    assert first["ok"] is True
    second = board.receive_shot(3, 3)
    assert second["already_shot"] is True
    assert second["ok"] is False
    # The duplicate shot must not be counted twice.
    assert second["shots_received"] == 1


def test_shot_out_of_bounds_raises():
    board = Board(place_random=False)
    with pytest.raises(ValueError):
        board.receive_shot(10, 0)


# ----------------------------------------------------------------------
# strategy.py — hunter behavior (seeded for determinism)
# ----------------------------------------------------------------------
def test_random_strategy_never_repeats():
    rng = random.Random(42)
    strat = RandomStrategy(rng)
    seen = set()
    for _ in range(100):
        shot = strat.next_shot()
        assert shot not in seen
        seen.add(shot)
        strat.record_result(*shot, "miss")
    assert len(seen) == 100


def test_hunter_probes_adjacent_after_hit():
    rng = random.Random(7)
    strat = HunterStrategy(rng)
    # Hunt until a deterministic "hit" at (5, 5).
    first = strat.next_shot()
    strat.record_result(*first, "miss")
    strat.record_result(5, 5, "hit")

    expected = {(4, 5), (6, 5), (5, 4), (5, 6)}
    for _ in range(4):
        shot = strat.next_shot()
        assert shot in expected, f"expected adjacent target, got {shot}"
        expected.discard(shot)
        strat.record_result(*shot, "miss")


def test_hunter_clears_targets_after_sunk():
    rng = random.Random(11)
    strat = HunterStrategy(rng)
    strat.record_result(5, 5, "hit")
    strat.record_result(5, 6, "sunk", ship="destroyer")
    # After a sink, the queue was cleared: next shot is a fresh hunt cell,
    # not necessarily adjacent to the sunk ship.
    for _ in range(20):
        shot = strat.next_shot()
        assert shot not in strat.shots
        strat.record_result(*shot, "miss")


# ----------------------------------------------------------------------
# Skills via AgentTestClient (real A2A JSON-RPC pipeline, in-process)
# ----------------------------------------------------------------------
@pytest.fixture
def client():
    return AgentTestClient(BattleshipAgent(name="TestBot", strategy="hunter", seed=123).agent)


def test_new_game_skill(client):
    result = client.call("new_game")
    assert result.data == {"ok": True, "ships": 5}


def test_receive_shot_and_status_are_coherent(client):
    client.call("new_game")
    results = [client.call("receive_shot", row=0, col=c).data for c in range(4)]
    for res in results:
        assert res["result"] in ("miss", "hit", "sunk")
    assert results[-1]["shots_received"] == 4

    dup = client.call("receive_shot", row=0, col=0).data
    assert dup["already_shot"] is True

    status = client.call("status").data
    assert status["shots_received"] == 4
    assert status["ships_remaining"] == 5
    assert status["strategy"] == "hunter"


def test_next_shot_and_report_shot_result(client):
    client.call("new_game")
    shot = client.call("next_shot").data
    assert 0 <= shot["row"] < 10 and 0 <= shot["col"] < 10

    ok = client.call("report_shot_result", row=shot["row"], col=shot["col"], result="hit", ship="carrier").data
    assert ok == {"ok": True}

    # After a hit, the hunter must target a neighbor of that hit.
    nxt = client.call("next_shot").data
    dr = abs(nxt["row"] - shot["row"])
    dc = abs(nxt["col"] - shot["col"])
    assert dr + dc == 1

    status = client.call("status").data
    assert status["my_shots"] == 1


def test_full_game_via_skills(client):
    """Shooting every cell sinks the whole fleet and reports game_over."""
    client.call("new_game")
    game_over = False
    for r in range(10):
        for c in range(10):
            res = client.call("receive_shot", row=r, col=c).data
            if res["result"] == "sunk":
                assert res["ship"] in [name for name, _ in FLEET]
                assert len(res["cells"]) > 0
            game_over = res["game_over"]
    assert game_over is True
    status = client.call("status").data
    assert status["ships_remaining"] == 0
    assert status["shots_received"] == 100


def test_agent_card_lists_skills(client):
    card = client.get_agent_card()
    skill_ids = {s["id"] for s in card["skills"]}
    assert {"new_game", "receive_shot", "next_shot", "report_shot_result", "status"} <= skill_ids
    assert card["supportedInterfaces"][0]["protocolVersion"] == "1.0"


@pytest.mark.asyncio
async def test_gemini_reuses_pending_move_and_sees_only_reported_outcomes(monkeypatch):
    views = []

    async def choose_cell(strategy, view):
        views.append(view)
        await asyncio.sleep(0)
        if len(views) == 2:
            return views[0]["candidates"][0]
        if len(views) == 3:
            raise TimeoutError
        return view["candidates"][0]

    monkeypatch.setattr(GeminiStrategy, "from_env", classmethod(lambda cls, rng: cls(rng, "test-key")))
    monkeypatch.setattr(GeminiStrategy, "_ask_gemini", choose_cell)
    agent = BattleshipAgent(strategy="gemini", seed=7)
    async with AsyncAgentTestClient(agent.agent) as client:
        await client.call("new_game")
        moves = await asyncio.gather(client.call("next_shot"), client.call("next_shot"))
        initial = moves[0].data
        assert moves[1].data == initial and initial["source"] == "gemini"
        assert initial["decision"]["model"] == "gemini-3.5-flash-lite"
        first_row, first_col = initial["row"], initial["col"]
        empty = {"board": ["." * 10] * 10, "ship_lengths": [5, 4, 3, 3, 2]}
        assert views == [{**empty, "candidates": views[0]["candidates"]}]
        assert (first_row, first_col) == views[0]["candidates"][0]
        assert initial["decision"]["candidates"] == [list(cell) for cell in views[0]["candidates"]]

        for _ in range(2):
            await client.call("report_shot_result", row=first_row, col=first_col, result="hit", ship="destroyer")
        assert (await client.call("status")).data["my_shots"] == 1
        next_move = (await client.call("next_shot")).data
        assert next_move["source"] == "hunter"
        assert next_move["decision"]["fallback_reason"] == "outside_candidates"
        row, col = next_move["row"], next_move["col"]
        assert abs(row - first_row) + abs(col - first_col) == 1
        assert views[-1]["board"][first_row][first_col] == "X"

        await client.call("report_shot_result", row=row, col=col, result="sunk", ship="destroyer")
        fallback = (await client.call("next_shot")).data
        assert fallback["source"] == "hunter"
        assert (fallback["row"], fallback["col"]) not in {(first_row, first_col), (row, col)}
        assert views[-1]["board"][first_row][first_col] == views[-1]["board"][row][col] == "#"
        assert views[-1]["ship_lengths"] == [5, 4, 3, 3]

        await client.call("new_game")
        reset = (await client.call("next_shot")).data
        assert reset["source"] == "gemini"
        assert views[-1] == {**empty, "candidates": views[-1]["candidates"]}


def test_gemini_ranks_openings_and_only_extends_a_compatible_ship():
    openings = [
        GeminiStrategy(random.Random(seed), "test-key")._visible_board()["candidates"][0]
        for seed in range(8)
    ]
    assert len(set(openings)) > 1
    assert all(0 < row < 9 and 0 < col < 9 for row, col in openings)

    strategy = GeminiStrategy(random.Random(0), "test-key")
    strategy.record_result(4, 3, "miss")
    strategy.record_result(4, 4, "hit", "cruiser")
    strategy.record_result(4, 5, "hit", "cruiser")
    assert strategy._visible_board()["candidates"] == [(4, 6)]


@pytest.mark.asyncio
async def test_gemini_rejects_untried_cell_outside_the_shortlist(monkeypatch):
    async def choose_corner(strategy, view):
        assert (0, 0) not in view["candidates"]
        return 0, 0

    monkeypatch.setattr(GeminiStrategy, "_ask_gemini", choose_corner)
    strategy = GeminiStrategy(random.Random(0), "test-key")
    assert (await strategy.plan_shot())["source"] == "hunter"


# ----------------------------------------------------------------------
# ArenaEngine with in-process stubs (no HTTP)
# ----------------------------------------------------------------------
class StubPlayer:
    """In-process stand-in for a remote BattleshipAgent (same contract)."""

    def __init__(self, seed: int):
        self.rng = random.Random(seed)
        self.board = Board(self.rng)
        self.strategy = HunterStrategy(self.rng)

    async def __call__(self, skill, params):
        if skill == "new_game":
            self.board = Board(self.rng)
            self.strategy = HunterStrategy(self.rng)
            return {"ok": True, "ships": 5}
        if skill == "next_shot":
            r, c = self.strategy.next_shot()
            return {"row": r, "col": c}
        if skill == "receive_shot":
            return self.board.receive_shot(params["row"], params["col"])
        if skill == "report_shot_result":
            self.strategy.record_result(
                params["row"], params["col"], params["result"], params.get("ship") or None
            )
            return {"ok": True}
        raise ValueError(f"unknown skill {skill}")


@pytest.mark.asyncio
async def test_arena_engine_full_match_with_stubs():
    players = {"A": StubPlayer(seed=1), "B": StubPlayer(seed=2)}

    async def call(player, skill, params):
        return await players[player](skill, params)

    engine = ArenaEngine(call, players=("A", "B"))
    state = await engine.play()

    assert state["status"] == "finished"
    assert state["winner"] in ("A", "B")
    assert state["turn"] < 200
    assert state["log"], "the spectator log must contain moves"

    loser = "B" if state["winner"] == "A" else "A"
    loser_board = state["boards"][loser]
    hits = sum(cell in ("hit", "sunk") for row in loser_board for cell in row)
    assert hits == sum(length for _, length in FLEET)
    assert state["scores"][state["winner"]] == {"hits": hits, "sunk": len(FLEET)}


@pytest.mark.asyncio
async def test_arena_can_win_on_the_last_cell_of_a_board():
    boards = {name: Board(place_random=False) for name in ("A", "B")}
    for board in boards.values():
        board.add_ship("destroyer", [(9, 8), (9, 9)])
    shots = {"A": 0, "B": 0}

    async def call(player, skill, params):
        if skill == "next_shot":
            row, col = divmod(shots[player], 10)
            return {"row": row, "col": col}
        if skill == "receive_shot":
            return boards[player].receive_shot(params["row"], params["col"])
        if skill == "report_shot_result":
            shots[player] += 1
        return {"ok": True}

    state = await ArenaEngine(call, max_turns=500).play()

    assert state["max_turns"] == 200
    assert shots == {"A": 100, "B": 99}
    assert state["turn"] == 199 and state["winner"] == "A"
    assert state["scores"] == {"A": {"hits": 2, "sunk": 1}, "B": {"hits": 1, "sunk": 0}}
    assert len(state["trace"]) == 2 + 3 * state["turn"]


@pytest.mark.asyncio
async def test_spectator_starts_and_restarts_matches():
    players = {"A": StubPlayer(seed=1), "B": StubPlayer(seed=2)}
    second_start = asyncio.Event()
    resets = 0

    async def call(player, skill, params):
        nonlocal resets
        if player == "A" and skill == "new_game":
            resets += 1
            if resets == 2:
                second_start.set()
        return await players[player](skill, params)

    engine = ArenaEngine(call, max_turns=2)
    manager = ArenaManager(engine)
    app = build_spectator_app(manager, Path(__file__).with_name("static"))
    async with (
        app.router.lifespan_context(app),
        httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://arena") as client,
    ):
        assert (await client.get("/")).status_code == 200
        initial = (await client.get("/arena/state")).json()
        assert initial["turn"] == initial["max_turns"] == 2
        trace = initial["trace"]
        assert [(entry["turn"], entry["player"], entry["skill"]) for entry in trace[:5]] == [
            (0, "A", "new_game"),
            (0, "B", "new_game"),
            (1, "A", "next_shot"),
            (1, "B", "receive_shot"),
            (1, "A", "report_shot_result"),
        ]
        assert trace[3]["params"] == trace[2]["result"]
        assert trace[4]["params"]["result"] == trace[3]["result"]["result"]
        assert all(entry["status"] == "ok" and entry["duration_ms"] >= 0 for entry in trace)
        assert (await client.post("/arena/new")).json() == {"ok": True}
        await asyncio.wait_for(second_start.wait(), timeout=2)
        restarted = (await client.get("/arena/state")).json()
        assert restarted["turn"] == 2
        assert restarted["match_id"] != initial["match_id"]
        assert restarted["trace"][0]["id"] == 1


@pytest.mark.asyncio
async def test_arena_traces_pending_call_and_failure():
    called = asyncio.Event()
    fail = asyncio.Event()

    async def call(player, skill, params):
        if skill == "next_shot":
            called.set()
            await fail.wait()
            raise TimeoutError("provider diagnostic")
        return {"ok": True}

    engine = ArenaEngine(call)
    match = asyncio.create_task(engine.play())
    try:
        await asyncio.wait_for(called.wait(), timeout=2)
        pending = engine.snapshot()["trace"][-1]
        assert pending["skill"] == "next_shot" and pending["status"] == "pending"
        fail.set()
        with pytest.raises(TimeoutError):
            await match
        assert engine.snapshot()["status"] == "failed"
        assert pending["status"] == "error" and pending["error"] == "TimeoutError"
        assert pending["duration_ms"] >= 0
    finally:
        if not match.done():
            match.cancel()
            await asyncio.gather(match, return_exceptions=True)
