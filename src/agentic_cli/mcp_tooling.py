from __future__ import annotations

import subprocess
from pathlib import Path


class MCPTooling:
    """MCP-style tool gateway: all local tool calls pass through this interface."""

    def __init__(self, repo_root: Path) -> None:
        self.repo_root = repo_root

    def call_tool(self, name: str, **kwargs):
        dispatch = {
            "git_diff": self.git_diff,
            "git_changed_files": self.git_changed_files,
            "read_file": self.read_file,
        }
        if name not in dispatch:
            raise ValueError(f"Unknown MCP tool: {name}")
        return dispatch[name](**kwargs)

    def _run(self, args: list[str]) -> str:
        proc = subprocess.run(
            args,
            cwd=self.repo_root,
            text=True,
            capture_output=True,
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(proc.stderr.strip() or f"Command failed: {' '.join(args)}")
        return proc.stdout

    def _git_ref_exists(self, ref: str) -> bool:
        proc = subprocess.run(
            ["git", "rev-parse", "--verify", "--quiet", ref],
            cwd=self.repo_root,
            text=True,
            capture_output=True,
            check=False,
        )
        return proc.returncode == 0

    def _validate_base(self, base: str) -> None:
        local_branch_ref = f"refs/heads/{base}"
        remote_branch_ref = f"refs/remotes/origin/{base}"
        if self._git_ref_exists(base) or self._git_ref_exists(local_branch_ref) or self._git_ref_exists(remote_branch_ref):
            return
        raise RuntimeError(
            f"Base branch '{base}' was not found locally. Fetch it first (for example: git fetch origin {base}) "
            "or use --range with explicit commits."
        )

    def _validate_commit_range(self, commit_range: str) -> None:
        delimiter = "..." if "..." in commit_range else (".." if ".." in commit_range else None)
        if not delimiter:
            # Single rev specs are valid for git diff as-is.
            return

        left, right = commit_range.split(delimiter, 1)
        left = left.strip()
        right = right.strip()

        if left and not self._git_ref_exists(left):
            raise RuntimeError(f"Left side of range '{left}' does not exist in this repository.")
        if right and not self._git_ref_exists(right):
            raise RuntimeError(f"Right side of range '{right}' does not exist in this repository.")

    def git_diff(self, base: str | None = None, commit_range: str | None = None) -> str:
        if base:
            self._validate_base(base)
            return self._run(["git", "diff", "--unified=3", f"{base}...HEAD"])
        if commit_range:
            self._validate_commit_range(commit_range)
            return self._run(["git", "diff", "--unified=3", commit_range])
        return self._run(["git", "diff", "--unified=3"])

    def git_changed_files(self, base: str | None = None, commit_range: str | None = None) -> list[str]:
        if base:
            self._validate_base(base)
            out = self._run(["git", "diff", "--name-only", f"{base}...HEAD"])
        elif commit_range:
            self._validate_commit_range(commit_range)
            out = self._run(["git", "diff", "--name-only", commit_range])
        else:
            out = self._run(["git", "diff", "--name-only"])
        return [line.strip() for line in out.splitlines() if line.strip()]

    def read_file(self, path: str, max_lines: int = 220) -> str:
        target = self.repo_root / path
        if not target.exists() or not target.is_file():
            return ""
        lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[:max_lines])
