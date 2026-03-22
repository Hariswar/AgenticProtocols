from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class ArtifactStore:
    def __init__(self, repo_root: Path) -> None:
        self.root = repo_root / ".agentic"
        self.reflections = self.root / "reflections"
        self.root.mkdir(parents=True, exist_ok=True)
        self.reflections.mkdir(parents=True, exist_ok=True)

    @property
    def last_review_path(self) -> Path:
        return self.root / "last_review.json"

    @property
    def pending_draft_path(self) -> Path:
        return self.root / "pending_draft.json"

    def write_json(self, path: Path, data: dict[str, Any]) -> None:
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")

    def read_json(self, path: Path) -> dict[str, Any] | None:
        if not path.exists():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def save_last_review(self, data: dict[str, Any]) -> None:
        self.write_json(self.last_review_path, data)

    def load_last_review(self) -> dict[str, Any] | None:
        return self.read_json(self.last_review_path)

    def save_pending_draft(self, data: dict[str, Any]) -> None:
        self.write_json(self.pending_draft_path, data)

    def load_pending_draft(self) -> dict[str, Any] | None:
        return self.read_json(self.pending_draft_path)

    def clear_pending_draft(self) -> None:
        if self.pending_draft_path.exists():
            self.pending_draft_path.unlink()

    def save_reflection(self, name: str, data: dict[str, Any]) -> Path:
        target = self.reflections / f"{name}.json"
        self.write_json(target, data)
        return target
