# Battleship with A2A Lite

Play against an A2A agent or watch two agents compete in the arena. Every move uses A2A 1.0 over JSON-RPC with the `SendMessage` method and the `A2A-Version: 1.0` header.

## Files

| File | Purpose |
|------|---------|
| `game.py` | 10×10 board, five-ship fleet, hit, miss, and sunk outcomes |
| `strategy.py` | Hunter and random strategies |
| `gemini_strategy.py` | Gemini player using Google ADK |
| `agent.py` | A2A player and browser UI at `GET /` |
| `arena.py` | Two agents and a spectator view, with moves sent through `AgentNetwork` |
| `static/index.html` | Human player and arena views |
| `test_battleship.py` | Game logic, skills via `AgentTestClient`, and arena stubs |

### Agent skills

- `new_game()` places a new fleet.
- `receive_shot(row, col)` applies a shot to the agent's board.
- `next_shot()` selects a target cell.
- `report_shot_result(row, col, result, ship?)` updates the targeting strategy.
- `status()` returns the remaining ships and shot counts.

## Installation

Run one of these commands from the repository root.

```bash
# Install from the local checkout.
pip install -e packages/python

# Install the example's published dependencies instead.
pip install -r examples/python/11_battleship_lite/requirements.txt
```

## Human vs agent

```bash
cd examples/python/11_battleship_lite
python agent.py
```

Open the [game](http://localhost:8790/) or the [agent card](http://localhost:8790/.well-known/agent-card.json).

| Environment variable | Default | Description |
|----------------------|---------|-------------|
| `BATTLESHIP_NAME` | `Captain A2A` or `Captain Gemini` | Agent name |
| `BATTLESHIP_STRATEGY` | `hunter` | `hunter`, `random`, or `gemini` |
| `BATTLESHIP_PORT` | `8790` | HTTP port |

## Play against Gemini

Gemini chooses a target through Google ADK. It sees the results of its previous shots, the lengths of the ships still afloat, and up to six candidate cells ranked by the number of possible ship placements through each cell. Tied candidates are shuffled. Hunter takes over if Gemini returns a cell outside the list or the request fails.

From this directory, you can reuse the virtual environment and `.env` from the [release reviewer pilot](../13_release_reviewer/README.md).

```sh
BATTLESHIP_STRATEGY=gemini ../13_release_reviewer/.venv/bin/python agent.py
```

Open the [game](http://127.0.0.1:8790/).

For a standalone install, create a Python 3.13 environment and install the dependencies. Set `GEMINI_API_KEY` in this directory's `.env` or export it in your shell.

```sh
uv venv --python 3.13
uv pip install --python .venv/bin/python -r requirements-gemini.txt
BATTLESHIP_STRATEGY=gemini .venv/bin/python agent.py
```

An exported key takes precedence over the `.env` files. The default model is `gemini-3.5-flash-lite`. Set `BATTLESHIP_GEMINI_MODEL` to choose another. [Gemini models](https://aistudio.google.com/docs/models)

## Agent vs agent arena

```bash
cd examples/python/11_battleship_lite
python arena.py
```

Open the [arena](http://localhost:8793/?mode=arena). The referee makes three A2A calls each turn.

1. Call `next_shot` on the attacker.
2. Call `receive_shot` on the defender.
3. Call `report_shot_result` on the attacker.

| Environment variable | Default | Description |
|----------------------|---------|-------------|
| `ARENA_PORT` | `8793` | Spectator UI and state endpoints |
| `ARENA_PORT_A` | `8791` | First agent's port |
| `ARENA_PORT_B` | `8792` | Second agent's port |
| `ARENA_NAME_A` | `Captain Hunter` | First agent's name |
| `ARENA_NAME_B` | `Admiral Random` | Second agent's name |
| `ARENA_STRATEGY_A` | `hunter` | First agent's strategy |
| `ARENA_STRATEGY_B` | `random` | Second agent's strategy |
| `ARENA_MAX_TURNS` | `200` | Up to 100 shots per player. Lower the cap for a shorter trial. |

The **A2A trace** shows each agent call, including the skill, parameters, response, and duration. The **Agent Card** links open the documents the referee uses to discover the JSON-RPC endpoints. The referee calls those endpoints with `AgentNetwork`. The browser reads the trace at `GET /arena/state` and starts a new match with `POST /arena/new`.

### Gemini vs Hunter

```sh
ARENA_STRATEGY_A=gemini ARENA_STRATEGY_B=hunter \
  ../13_release_reviewer/.venv/bin/python arena.py
```

The match ends when a fleet loses its last ship. Each player can fire once per board cell, so Gemini can receive up to 100 calls in a match. The scoreboard shows each agent's hits and ships sunk. Each board shows the shots that player received. [Open the arena](http://127.0.0.1:8793/?mode=arena)

Expand Gemini's `next_shot` response to see the model, candidate cells, and shot source. When Hunter takes over, the response includes the reason.

## Tests

Run from the repository root.

```bash
packages/python/.venv/bin/python -m pytest examples/python/11_battleship_lite -q
```

The arena hosts its UI and agent card with a small ASGI wrapper. `ArenaEngine` accepts an async call function, so tests can supply stub agents while the arena uses A2A over HTTP.
