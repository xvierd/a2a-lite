"""Release evidence and the policy shared by both benchmark paths."""

import json
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator

HERE = Path(__file__).resolve().parent
CheckName = Literal["ci", "interop", "package"]
CHECKS: tuple[CheckName, ...] = ("ci", "interop", "package")
Commit = Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
Tag = Annotated[str, Field(pattern=r"^(python|npm)/v\d+\.\d+\.\d+([-+][0-9A-Za-z.+-]+)?$", max_length=96)]
Decision = Literal["ready", "blocked", "needs_evidence"]
EVIDENCE_MISMATCH = "The evidence must match the tag and commit for this task."
LEGACY_DECISIONS: dict[str, Decision] = {
    "listo": "ready",
    "bloqueado": "blocked",
    "falta evidencia": "needs_evidence",
}


class Check(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commit: Commit
    status: Literal["passed", "failed", "pending"]
    source: HttpUrl


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag: Tag
    commit: Commit
    checks: dict[CheckName, Check] = Field(default_factory=dict)


class Finding(BaseModel):
    check: CheckName
    status: Literal["passed", "failed", "pending", "missing", "wrong_commit"]
    source: HttpUrl | None = None
    reported_commit: Commit | None = None


class Report(BaseModel):
    tag: Tag
    commit: Commit
    decision: Decision
    findings: list[Finding]

    @field_validator("decision", mode="before")
    @classmethod
    def read_legacy_decision(cls, value: object) -> object:
        """Read the original decision values in previously stored tasks."""
        return LEGACY_DECISIONS.get(value, value) if isinstance(value, str) else value


def evaluate(evidence: Evidence) -> Report:
    findings = []
    for name in CHECKS:
        check = evidence.checks.get(name)
        if check is None:
            findings.append(Finding(check=name, status="missing"))
        elif check.commit != evidence.commit:
            findings.append(
                Finding(check=name, status="wrong_commit", source=check.source, reported_commit=check.commit)
            )
        else:
            findings.append(Finding(check=name, status=check.status, source=check.source))

    statuses = {finding.status for finding in findings}
    if "failed" in statuses:
        decision = "blocked"
    elif statuses == {"passed"}:
        decision = "ready"
    else:
        decision = "needs_evidence"
    return Report(tag=evidence.tag, commit=evidence.commit, decision=decision, findings=findings)


def review_update(evidence: Evidence, saved: Evidence | None) -> tuple[Evidence, Report, str | None]:
    if saved is not None:
        if (saved.tag, saved.commit) != (evidence.tag, evidence.commit):
            return saved, evaluate(saved), EVIDENCE_MISMATCH
        evidence = saved.model_copy(update={"checks": saved.checks | evidence.checks})
    return evidence, evaluate(evidence), None


class Case(BaseModel):
    expected: Decision
    evidence: Evidence


def load_cases() -> dict[str, Case]:
    fixture = json.loads((HERE / "cases.json").read_text(encoding="utf-8"))
    cases = {name: Case.model_validate(case) for name, case in fixture["recorded"].items()}
    commit = "1" * 40
    for name, case in fixture["synthetic"].items():
        checks = {}
        for check, status in case["checks"].items():
            checks[check] = Check(
                commit="2" * 40 if status.startswith("old_") else commit,
                status=status.removeprefix("old_"),
                source=f"https://example.test/release-reviewer/{name}/{check}",
            )
        cases[name] = Case(
            expected=case["expected"],
            evidence=Evidence(tag=case.get("tag", "python/v0.0.0-pilot"), commit=commit, checks=checks),
        )
    return cases


if __name__ == "__main__":
    # The TypeScript verifier runs the same policy through stdin.
    import sys

    request = json.load(sys.stdin)
    submitted = Evidence.model_validate(request["evidence"])
    previous = Evidence.model_validate(request["saved"]) if request.get("saved") is not None else None
    snapshot, report, detail = review_update(submitted, previous)
    print(
        json.dumps(
            {"evidence": snapshot.model_dump(mode="json"), "report": report.model_dump(mode="json"), "detail": detail}
        )
    )
