"""Choose a legal Battleship move with a Gemini-backed ADK agent."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import random
from collections import Counter
from functools import lru_cache
from importlib.util import find_spec
from pathlib import Path

from game import FLEET, SIZE
from pydantic import BaseModel, Field
from strategy import HunterStrategy

APP = "battleship"
DEFAULT_MODEL = "gemini-3.5-flash-lite"
LOCAL_ENV = Path(__file__).resolve().with_name(".env")
REVIEWER_ENV = LOCAL_ENV.parent.parent / "13_release_reviewer" / ".env"
SHIP_LENGTHS = dict(FLEET)
MARKS = {"miss": "o", "hit": "X", "sunk": "#"}
Cell = tuple[int, int]
INSTRUCTION = (
    "You are playing Battleship. Choose a [row, column] pair from candidates. "
    "Rows and columns are numbered 0 through 9. The board has ten rows of text. "
    "A dot marks an untried square, o marks a miss, X marks a hit, and # marks a sunk ship. "
    "The list prioritizes squares compatible with known hits and the lengths of the remaining ships. "
    "Follow up on unresolved hits to finish a ship. Return only row and col from the list."
)
logger = logging.getLogger(__name__)


@lru_cache
def ship_placements(length: int) -> tuple[frozenset[Cell], ...]:
    """All straight placements of a ship of this length on an empty board."""
    placements = []
    for lane in range(SIZE):
        for start in range(SIZE - length + 1):
            indexes = range(start, start + length)
            placements.append(frozenset((lane, index) for index in indexes))
            placements.append(frozenset((index, lane) for index in indexes))
    return tuple(placements)


class Coordinate(BaseModel):
    row: int = Field(strict=True, ge=0, le=SIZE - 1)
    col: int = Field(strict=True, ge=0, le=SIZE - 1)


class GeminiStrategy(HunterStrategy):
    name = "gemini"

    def __init__(self, rng: random.Random, key: str, model: str = DEFAULT_MODEL):
        super().__init__(rng)
        self._key = key
        self._model = model
        self._results: dict[Cell, tuple[str, str | None]] = {}
        self._pending: dict | None = None

    @classmethod
    def from_env(cls, rng: random.Random) -> GeminiStrategy:
        try:
            from dotenv import dotenv_values

            has_adk = find_spec("google.adk") is not None
        except ImportError:
            has_adk = False
        if not has_adk:
            raise RuntimeError("Install the dependencies in requirements-gemini.txt to use the Gemini strategy.")

        key = os.getenv("GEMINI_API_KEY", "").strip()
        for path in (LOCAL_ENV, REVIEWER_ENV):
            if not key:
                key = (dotenv_values(path, interpolate=False).get("GEMINI_API_KEY") or "").strip()
        if not key:
            raise RuntimeError(f"Set GEMINI_API_KEY in {LOCAL_ENV} or {REVIEWER_ENV}.")

        model = os.getenv("BATTLESHIP_GEMINI_MODEL") or os.getenv("GEMINI_MODEL") or DEFAULT_MODEL
        return cls(rng, key, model)

    def record_result(self, row: int, col: int, result: str, ship: str | None = None) -> None:
        super().record_result(row, col, result, ship)
        if self._pending is not None and (row, col) == (self._pending["row"], self._pending["col"]):
            self._pending = None
        if 0 <= row < SIZE and 0 <= col < SIZE and result in MARKS:
            self._results[row, col] = (result, ship if ship in SHIP_LENGTHS else None)

    def _visible_board(self) -> dict:
        sunk = {ship for result, ship in self._results.values() if result == "sunk" and ship}
        board = [["."] * SIZE for _ in range(SIZE)]
        for (row, col), (result, ship) in self._results.items():
            board[row][col] = "#" if result == "hit" and ship in sunk else MARKS[result]
        return {
            "board": ["".join(row) for row in board],
            "ship_lengths": [length for ship, length in FLEET if ship not in sunk],
            "candidates": self._ranked_candidates(sunk),
        }

    def _ranked_candidates(self, sunk: set[str]) -> list[Cell]:
        untried = {(row, col) for row in range(SIZE) for col in range(SIZE)} - self.shots
        anonymous_hits = {cell for cell, outcome in self._results.items() if outcome == ("hit", None)}
        targeting: Counter[Cell] = Counter()
        hunting: Counter[Cell] = Counter()
        for ship, length in FLEET:
            if ship in sunk:
                continue
            hits = {cell for cell, outcome in self._results.items() if outcome == ("hit", ship)}
            available = untried | hits | anonymous_hits
            for placement in ship_placements(length):
                if hits <= placement <= available:
                    counts = targeting if hits or placement & anonymous_hits else hunting
                    counts.update(placement & untried)

        scores = targeting or hunting
        candidates = list(scores or untried)
        self._rng.shuffle(candidates)
        candidates.sort(key=scores.__getitem__, reverse=True)
        return candidates[:6]

    async def plan_shot(self) -> dict:
        if self._pending is None:
            view = self._visible_board()
            candidates = view["candidates"]
            if not candidates:
                raise RuntimeError("No cells left to shoot")
            cell = None
            decision = {"model": self._model, "candidates": candidates}
            try:
                cell = await self._ask_gemini(view)
            except Exception as exc:
                decision["fallback_reason"] = type(exc).__name__
                logger.warning("Gemini failed to return a move (%s).", type(exc).__name__)

            if cell not in candidates:
                row, col = self.next_shot()
                source = "hunter"
                decision.setdefault("fallback_reason", "outside_candidates")
                if cell is not None:
                    decision["proposal"] = cell
            else:
                row, col = cell
                source = "gemini"
            self._pending = {"row": row, "col": col, "source": source, "decision": decision}

        return self._pending.copy()

    async def _ask_gemini(self, board: dict) -> Cell:
        from google import genai
        from google.adk.agents import LlmAgent
        from google.adk.models import Gemini
        from google.adk.runners import InMemoryRunner
        from google.genai import types

        options = types.HttpOptions(timeout=15_000, retry_options=types.HttpRetryOptions(attempts=1))
        with genai.Client(enterprise=False, api_key=self._key, http_options=options) as client:
            async with client.aio:
                agent = LlmAgent(
                    name="battleship_player",
                    model=Gemini(model=self._model, client=client),
                    instruction=INSTRUCTION,
                    output_schema=Coordinate,
                    generate_content_config=types.GenerateContentConfig(temperature=0, max_output_tokens=512),
                )
                runner = InMemoryRunner(agent=agent, app_name=APP)
                try:
                    session = await runner.session_service.create_session(app_name=APP, user_id="local")
                    message = types.Content(role="user", parts=[types.Part(text=json.dumps(board))])
                    text = ""
                    async with asyncio.timeout(18):
                        async for event in runner.run_async(
                            user_id="local", session_id=session.id, new_message=message
                        ):
                            if event.error_code or event.error_message:
                                raise RuntimeError("ADK did not complete the move")
                            if event.is_final_response() and event.content:
                                text = "".join(
                                    part.text or "" for part in event.content.parts or [] if not part.thought
                                )
                    coordinate = Coordinate.model_validate_json(text)
                    return coordinate.row, coordinate.col
                finally:
                    await runner.close()
