from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime, UTC
from typing import Any


@dataclass
class ReviewFinding:
    file_path: str
    summary: str
    evidence: str
    severity: str


@dataclass
class ReviewReport:
    scope: str
    category: str
    risk: str
    decision: str
    justification: str
    findings: list[ReviewFinding]
    changed_files: list[str]
    diff_excerpt: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "scope": self.scope,
            "category": self.category,
            "risk": self.risk,
            "decision": self.decision,
            "justification": self.justification,
            "findings": [asdict(f) for f in self.findings],
            "changed_files": self.changed_files,
            "diff_excerpt": self.diff_excerpt,
            "created_at": datetime.now(UTC).isoformat(),
        }


@dataclass
class Draft:
    kind: str
    title: str
    body: str
    risk: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "title": self.title,
            "body": self.body,
            "risk": self.risk,
            "created_at": datetime.now(UTC).isoformat(),
        }


@dataclass
class ReflectionArtifact:
    verdict: str
    checks: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "checks": self.checks,
            "created_at": datetime.now(UTC).isoformat(),
        }
