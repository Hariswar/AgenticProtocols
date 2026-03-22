from __future__ import annotations

import re
from dataclasses import asdict

from .a2a import A2ABus
from .models import Draft, ReflectionArtifact, ReviewFinding, ReviewReport
from .ollama_client import OllamaClient


class ReviewerAgent:
    def __init__(self, bus: A2ABus) -> None:
        self.name = "Reviewer"
        self.bus = bus

    def review(self, scope: str, diff_text: str, changed_files: list[str], file_samples: dict[str, str]) -> ReviewReport:
        findings: list[ReviewFinding] = []
        lines = diff_text.splitlines()
        for line in lines:
            if line.startswith("+") and not line.startswith("+++"):
                if "TODO" in line or "FIXME" in line:
                    findings.append(
                        ReviewFinding(
                            file_path="(diff)",
                            summary="Leftover TODO/FIXME in added code",
                            evidence=line[:220],
                            severity="medium",
                        )
                    )
                if re.search(r"password|secret|api[_-]?key", line, re.IGNORECASE):
                    findings.append(
                        ReviewFinding(
                            file_path="(diff)",
                            summary="Possible secret exposure in added code",
                            evidence=line[:220],
                            severity="high",
                        )
                    )

        category = self._categorize(diff_text)
        risk = self._risk(changed_files, diff_text, findings)
        decision = self._decision(risk, findings)
        justification = self._justification(decision, risk, findings, changed_files)
        excerpt = "\n".join(lines[:160])

        report = ReviewReport(
            scope=scope,
            category=category,
            risk=risk,
            decision=decision,
            justification=justification,
            findings=findings,
            changed_files=changed_files,
            diff_excerpt=excerpt,
        )

        self.bus.send(self.name, "Planner", "review_report", report.to_dict())
        return report

    def _categorize(self, diff_text: str) -> str:
        lowered = diff_text.lower()
        if any(k in lowered for k in ["fix", "bug", "hotfix", "regression"]):
            return "bugfix"
        if any(k in lowered for k in ["refactor", "cleanup", "rename"]):
            return "refactor"
        if any(k in lowered for k in ["feat", "feature", "add ", "implement"]):
            return "feature"
        return "chore"

    def _risk(self, changed_files: list[str], diff_text: str, findings: list[ReviewFinding]) -> str:
        high_markers = ["auth", "security", "payment", "migration", "delete", "drop table"]
        lowered = diff_text.lower()
        if any(f.severity == "high" for f in findings) or any(k in lowered for k in high_markers):
            return "high"
        if len(changed_files) >= 8 or len(diff_text.splitlines()) >= 450:
            return "medium"
        if findings:
            return "medium"
        return "low"

    def _decision(self, risk: str, findings: list[ReviewFinding]) -> str:
        if findings:
            return "Create Issue"
        if risk == "high":
            return "Create PR"
        if risk == "medium":
            return "Create PR"
        return "No action required"

    def _justification(self, decision: str, risk: str, findings: list[ReviewFinding], changed_files: list[str]) -> str:
        if decision == "Create Issue":
            return (
                f"Detected {len(findings)} concrete review findings in diff evidence. "
                f"Risk={risk}. Changed files={len(changed_files)}."
            )
        if decision == "Create PR":
            return (
                f"Change carries risk={risk} with {len(changed_files)} changed files and should be "
                "tracked as an explicit implementation proposal."
            )
        return "No concrete defects found and risk is low based on current diff evidence."


class PlannerAgent:
    def __init__(self, bus: A2ABus) -> None:
        self.name = "Planner"
        self.bus = bus

    def plan_from_review(self, report: ReviewReport) -> dict:
        plan = {
            "action": report.decision,
            "reason": report.justification,
            "category": report.category,
            "risk": report.risk,
        }
        self.bus.send(self.name, "Writer", "plan", plan)
        return plan

    def plan_from_instruction(self, kind: str, instruction: str) -> dict:
        plan = {
            "action": f"Draft {kind.upper()}",
            "reason": f"Explicit instruction provided: {instruction}",
            "category": "instruction-driven",
            "risk": "medium",
        }
        self.bus.send(self.name, "Writer", "plan", plan)
        return plan


class WriterAgent:
    def __init__(self, bus: A2ABus, ollama: OllamaClient) -> None:
        self.name = "Writer"
        self.bus = bus
        self.ollama = ollama

    def draft_from_review(self, kind: str, report: ReviewReport) -> Draft:
        prompt = (
            f"Create a concise, structured GitHub {kind} draft using this review report. "
            "Use factual evidence only.\n"
            f"Report:\n{report.to_dict()}"
        )
        generated = self.ollama.chat(
            system="You draft GitHub issues and PRs in markdown with clear sections.",
            user=prompt,
        )
        if kind == "issue":
            body = self._ensure_required_sections(kind, generated or self._issue_body(report))
            draft = Draft(
                kind="issue",
                title=f"[{report.risk.upper()}] Follow-up from review: {report.category}",
                body=body,
                risk=report.risk,
            )
        else:
            body = self._ensure_required_sections(kind, generated or self._pr_body(report))
            draft = Draft(
                kind="pr",
                title=f"{report.category.capitalize()} changes from review",
                body=body,
                risk=report.risk,
            )
        self.bus.send(self.name, "Gatekeeper", "draft", draft.to_dict())
        return draft

    def draft_from_instruction(self, kind: str, instruction: str) -> Draft:
        prompt = (
            f"Draft a GitHub {kind} title and markdown body from this instruction:\n"
            f"{instruction}\n"
            "Ensure explicit sections and practical acceptance/testing details."
        )
        generated = self.ollama.chat(
            system="You are a senior engineering writer. Avoid unsupported claims.",
            user=prompt,
        )

        if kind == "issue":
            title = instruction[:80]
            body = generated or (
                "## Problem description\n"
                f"{instruction}\n\n"
                "## Evidence\n"
                "- User provided explicit instruction.\n\n"
                "## Acceptance criteria\n"
                "- [ ] Clear reproducible scope\n"
                "- [ ] Validated with tests\n\n"
                "## Risk level\n"
                "- medium\n"
            )
            body = self._ensure_required_sections(kind, body)
            draft = Draft(kind="issue", title=title, body=body, risk="medium")
        else:
            title = instruction[:80]
            body = generated or (
                "## Summary\n"
                f"{instruction}\n\n"
                "## Files affected\n"
                "- To be confirmed during implementation\n\n"
                "## Behavior change\n"
                "- Clarifies and improves maintainability\n\n"
                "## Test plan\n"
                "- [ ] Unit tests updated\n"
                "- [ ] Regression checks completed\n\n"
                "## Risk level\n"
                "- medium\n"
            )
            body = self._ensure_required_sections(kind, body)
            draft = Draft(kind="pr", title=title, body=body, risk="medium")
        self.bus.send(self.name, "Gatekeeper", "draft", draft.to_dict())
        return draft

    def critique_existing(self, kind: str, current_title: str, current_body: str) -> tuple[list[str], str]:
        critique: list[str] = []
        lowered = current_body.lower()
        if "acceptance criteria" not in lowered:
            critique.append(f"{kind.upper()} lacks explicit acceptance criteria.")
        if len(current_body.strip()) < 180:
            critique.append(f"{kind.upper()} description is too short and may be unclear.")
        if "test" not in lowered:
            critique.append(f"{kind.upper()} lacks concrete test validation details.")
        if not critique:
            critique.append(f"{kind.upper()} is generally clear but can still be made more structured.")

        prompt = (
            "Rewrite this GitHub item into a structured, clearer format while preserving intent.\n"
            f"Type: {kind}\nTitle: {current_title}\nBody:\n{current_body}"
        )
        improved = self.ollama.chat(
            system="Improve clarity, enforce measurable acceptance criteria, avoid adding facts.",
            user=prompt,
        )
        if not improved:
            improved = (
                f"## Improved {kind.upper()}\n"
                f"### Title\n{current_title}\n\n"
                "### Context\n"
                "Clarified and structured for execution readiness.\n\n"
                "### Acceptance criteria\n"
                "- [ ] Scope is concrete and testable\n"
                "- [ ] Edge cases listed\n"
                "- [ ] Validation steps documented\n\n"
                "### Risk\n"
                "- medium\n"
            )
        improved = self._ensure_required_sections(kind, improved)
        return critique, improved

    def _ensure_required_sections(self, kind: str, body: str) -> str:
        text = body.strip()
        lowered = text.lower()

        if kind == "issue":
            required_sections = [
                ("problem", "## Problem description\n- TODO: describe the problem clearly.\n"),
                ("evidence", "## Evidence\n- TODO: add concrete evidence from diff/file reads.\n"),
                ("acceptance criteria", "## Acceptance criteria\n- [ ] Define measurable outcomes\n"),
                ("risk", "## Risk level\n- medium\n"),
            ]
        else:
            required_sections = [
                ("summary", "## Summary\n- TODO: summarize proposed change.\n"),
                ("files", "## Files affected\n- TODO: list impacted files/modules.\n"),
                ("behavior", "## Behavior change\n- TODO: explain expected behavior changes.\n"),
                ("test plan", "## Test plan\n- [ ] Define unit/integration checks\n"),
                ("risk", "## Risk level\n- medium\n"),
            ]

        missing_blocks: list[str] = []
        for token, block in required_sections:
            if token not in lowered:
                missing_blocks.append(block)

        if not missing_blocks:
            return text
        return f"{text}\n\n" + "\n".join(missing_blocks)

    def _issue_body(self, report: ReviewReport) -> str:
        evidence_lines = [f"- {f.evidence}" for f in report.findings] or ["- Diff reviewed via MCP tooling."]
        return (
            "## Problem description\n"
            f"Review detected follow-up work for {report.category} changes.\n\n"
            "## Evidence\n"
            f"{"\n".join(evidence_lines)}\n\n"
            "## Acceptance criteria\n"
            "- [ ] Findings are resolved\n"
            "- [ ] Automated tests updated\n"
            "- [ ] Regression risk reviewed\n\n"
            "## Risk level\n"
            f"- {report.risk}\n"
        )

    def _pr_body(self, report: ReviewReport) -> str:
        files = "\n".join([f"- {p}" for p in report.changed_files[:20]]) or "- (none)"
        return (
            "## Summary\n"
            f"Proposed follow-up for {report.category} changes observed in code review.\n\n"
            "## Files affected\n"
            f"{files}\n\n"
            "## Behavior change\n"
            "- Documents and addresses risk identified during review\n\n"
            "## Test plan\n"
            "- [ ] Unit/integration tests for touched areas\n"
            "- [ ] Manual sanity check for impacted flows\n\n"
            "## Risk level\n"
            f"- {report.risk}\n"
        )


class GatekeeperAgent:
    def __init__(self, bus: A2ABus) -> None:
        self.name = "Gatekeeper"
        self.bus = bus

    def reflect(self, draft: Draft) -> ReflectionArtifact:
        checks: list[str] = []
        body = draft.body.lower()

        if draft.kind == "issue":
            required = ["problem", "evidence", "acceptance criteria", "risk"]
        else:
            required = ["summary", "files", "behavior", "test plan", "risk"]

        for token in required:
            if token not in body:
                checks.append(f"Missing required section keyword: {token}")

        if "todo" in body and "evidence" not in body:
            checks.append("Potential unsupported TODO claims without evidence section.")

        verdict = "PASS" if not checks else "FAIL"
        artifact = ReflectionArtifact(verdict=verdict, checks=checks or ["All required checks passed."])
        self.bus.send(self.name, "Human", "reflection", asdict(artifact))
        return artifact
