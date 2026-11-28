"""Durable A2A Lite verifier. The server needs only local credentials."""

import hmac
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from a2a_lite import Agent, PersistenceConfig, RuntimeConfig, TaskContext
from a2a_lite.auth import APIKeyAuth
from cryptography.fernet import Fernet
from policy import Evidence, review_update

SKILL = "review_release"
PORT = 8796


def local_key(directory: Path) -> bytes:
    directory.mkdir(parents=True, mode=0o700, exist_ok=True)
    path = directory / "reviewer.key"
    if not path.exists():
        # Create a complete key before publishing it, even with concurrent clients.
        with NamedTemporaryFile(dir=directory, delete=False) as key_file:
            pending = Path(key_file.name)
            try:
                key_file.write(Fernet.generate_key())
                key_file.close()
                try:
                    os.link(pending, path)
                except FileExistsError:
                    pass
            finally:
                pending.unlink()
    return path.read_bytes()


def api_token(key: bytes) -> str:
    return hmac.digest(key, b"a2a-lite-release-reviewer", "sha256").hex()


async def build_verifier(directory: Path, key: bytes) -> Agent:
    database = directory.resolve() / "reviewer.sqlite3"
    persistence = PersistenceConfig(f"sqlite+aiosqlite:///{database}", key)
    await persistence.migrate()

    agent = Agent(
        "Release Reviewer",
        "Checks CI, interoperability and packaging evidence for a release tag and commit.",
        auth=APIKeyAuth(principals={api_token(key): "local-reviewer"}),
        runtime=RuntimeConfig(profile="durable"),
        persistence=persistence,
    )

    @agent.skill(SKILL, recoverable=True)
    async def review_release(evidence: Evidence, task: TaskContext) -> dict | None:
        """Evaluate an evidence snapshot or add checks to a paused review."""
        saved = Evidence.model_validate(task.checkpoint_data) if task.checkpoint_data is not None else None
        evidence, report, detail = review_update(evidence, saved)
        payload = report.model_dump(mode="json")
        if report.decision == "needs_evidence":
            if detail is None:
                await task.checkpoint(evidence.model_dump(mode="json"))
            await task.update("input-required", json.dumps({"report": payload, "detail": detail}, ensure_ascii=False))
            return None
        return payload

    return agent
