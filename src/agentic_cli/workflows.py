from __future__ import annotations

import json
import subprocess
from pathlib import Path

from .a2a import A2ABus
from .agents import GatekeeperAgent, PlannerAgent, ReviewerAgent, WriterAgent
from .config import Settings
from .github_client import GitHubClient
from .mcp_tooling import MCPTooling
from .models import Draft, ReviewReport
from .ollama_client import OllamaClient
from .storage import ArtifactStore


class AgentRuntime:
    def __init__(self, repo_root: Path, settings: Settings) -> None:
        self.repo_root = repo_root
        self.settings = settings
        self.bus = A2ABus()
        self.tools = MCPTooling(repo_root)
        self.store = ArtifactStore(repo_root)

        self.reviewer = ReviewerAgent(self.bus)
        self.planner = PlannerAgent(self.bus)
        self.writer = WriterAgent(self.bus, OllamaClient(settings.ollama_base_url, settings.ollama_model))
        self.gatekeeper = GatekeeperAgent(self.bus)

    def review(self, base: str | None, commit_range: str | None) -> dict:
        scope = f"base={base}" if base else (f"range={commit_range}" if commit_range else "working-tree")
        diff = self.tools.call_tool("git_diff", base=base, commit_range=commit_range)
        changed = self.tools.call_tool("git_changed_files", base=base, commit_range=commit_range)

        file_samples = {p: self.tools.call_tool("read_file", path=p, max_lines=120) for p in changed[:8]}
        report = self.reviewer.review(scope=scope, diff_text=diff, changed_files=changed, file_samples=file_samples)
        plan = self.planner.plan_from_review(report)

        payload = {
            "review": report.to_dict(),
            "plan": plan,
            "a2a_transcript": self.bus.export(),
        }
        self.store.save_last_review(payload)
        return payload

    def draft(self, kind: str, instruction: str | None, from_review: bool) -> tuple[Draft, dict]:
        if from_review:
            previous = self.store.load_last_review()
            if not previous:
                raise RuntimeError("No previous review found. Run `agent review` first.")
            report = self._review_from_dict(previous["review"])
            draft = self.writer.draft_from_review(kind=kind, report=report)
        else:
            if not instruction:
                raise RuntimeError("Instruction is required unless --from-review is used.")
            self.planner.plan_from_instruction(kind=kind, instruction=instruction)
            draft = self.writer.draft_from_instruction(kind=kind, instruction=instruction)

        reflection = self.gatekeeper.reflect(draft)
        reflection_payload = reflection.to_dict()
        self.store.save_reflection(name="latest_draft_reflection", data=reflection_payload)

        draft_payload = {
            "draft": draft.to_dict(),
            "reflection": reflection_payload,
            "a2a_transcript": self.bus.export(),
            "status": "pending_approval",
        }
        self.store.save_pending_draft(draft_payload)
        return draft, reflection_payload

    def approve(self, yes: bool) -> dict:
        pending = self.store.load_pending_draft()
        if not pending:
            raise RuntimeError("No pending draft found. Use `agent draft` first.")

        if not yes:
            self.store.clear_pending_draft()
            return {"status": "rejected", "message": "Draft rejected. No changes made."}

        draft = pending["draft"]
        if pending["reflection"]["verdict"] != "PASS":
            raise RuntimeError("Cannot create GitHub item while reflection verdict is FAIL.")

        gh = self._github_client()
        if draft["kind"] == "issue":
            created = gh.create_issue(title=draft["title"], body=draft["body"])
        else:
            head = self._current_branch()
            created = gh.create_pr(title=draft["title"], body=draft["body"], head=head, base="main")

        self.store.clear_pending_draft()
        return {
            "status": "created",
            "url": created.get("html_url"),
            "number": created.get("number"),
            "kind": draft["kind"],
        }

    def improve(self, kind: str, number: int) -> dict:
        gh = self._github_client()
        if kind == "issue":
            item = gh.get_issue(number)
        else:
            item = gh.get_pr(number)

        title = item.get("title", "")
        body = item.get("body", "") or ""
        critique, improved = self.writer.critique_existing(kind=kind, current_title=title, current_body=body)

        draft = Draft(kind=kind, title=title, body=improved, risk="medium")
        reflection = self.gatekeeper.reflect(draft)
        reflection_payload = reflection.to_dict()
        self.store.save_reflection(name=f"improve_{kind}_{number}", data=reflection_payload)

        return {
            "kind": kind,
            "number": number,
            "critique": critique,
            "improved": improved,
            "reflection": reflection_payload,
        }

    def _github_client(self) -> GitHubClient:
        if not self.settings.github_repository:
            raise RuntimeError("GITHUB_REPOSITORY is required for GitHub actions (format: owner/repo).")
        return GitHubClient(token=self.settings.github_token, repository=self.settings.github_repository)

    def _current_branch(self) -> str:
        proc = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=self.repo_root,
            text=True,
            capture_output=True,
            check=False,
        )
        branch = proc.stdout.strip()
        if not branch:
            raise RuntimeError("Could not resolve current git branch.")
        return branch

    def _review_from_dict(self, d: dict) -> ReviewReport:
        from .models import ReviewFinding

        return ReviewReport(
            scope=d["scope"],
            category=d["category"],
            risk=d["risk"],
            decision=d["decision"],
            justification=d["justification"],
            findings=[ReviewFinding(**f) for f in d.get("findings", [])],
            changed_files=d.get("changed_files", []),
            diff_excerpt=d.get("diff_excerpt", ""),
        )


def print_json(data: dict) -> None:
    print(json.dumps(data, indent=2))
