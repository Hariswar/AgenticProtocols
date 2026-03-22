from __future__ import annotations

from dataclasses import dataclass

import requests


@dataclass
class GitHubClient:
    token: str | None
    repository: str

    @property
    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    @property
    def _base(self) -> str:
        return f"https://api.github.com/repos/{self.repository}"

    def _require_token(self) -> None:
        if not self.token:
            raise RuntimeError("GITHUB_TOKEN is required for create operations. Set it before running approve --yes.")

    def _raise_if_http_error(self, response: requests.Response) -> None:
        try:
            response.raise_for_status()
        except requests.HTTPError as exc:
            detail = ""
            try:
                payload = response.json()
                detail = payload.get("message", "")
            except Exception:
                detail = response.text.strip()
            if detail:
                raise RuntimeError(f"GitHub API error: {detail}") from exc
            raise

    def get_issue(self, number: int) -> dict:
        r = requests.get(f"{self._base}/issues/{number}", headers=self._headers, timeout=30)
        self._raise_if_http_error(r)
        return r.json()

    def get_pr(self, number: int) -> dict:
        r = requests.get(f"{self._base}/pulls/{number}", headers=self._headers, timeout=30)
        self._raise_if_http_error(r)
        return r.json()

    def create_issue(self, title: str, body: str) -> dict:
        self._require_token()
        r = requests.post(
            f"{self._base}/issues",
            headers=self._headers,
            json={"title": title, "body": body},
            timeout=30,
        )
        self._raise_if_http_error(r)
        return r.json()

    def create_pr(self, title: str, body: str, head: str, base: str) -> dict:
        self._require_token()
        r = requests.post(
            f"{self._base}/pulls",
            headers=self._headers,
            json={"title": title, "body": body, "head": head, "base": base},
            timeout=30,
        )
        self._raise_if_http_error(r)
        return r.json()
