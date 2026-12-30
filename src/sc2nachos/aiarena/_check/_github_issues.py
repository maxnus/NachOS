import json
import re
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True, slots=True)
class GitHubIssues:
    """The issues of one GitHub `repository`, `owner/name`, through GitHub's REST API at `api_url`, with a `token`
    that may write them. A request GitHub refuses raises `urllib.error.HTTPError`, and one that does not reach it
    `urllib.error.URLError`."""

    repository: str
    token: str = field(repr=False)
    api_url: str = "https://api.github.com"

    def ensure_label(self, name: str, *, color: str, description: str) -> None:
        """Create the label `name` unless the repository has it already."""
        try:
            self._request("POST", "/labels", {"name": name, "color": color, "description": description})
        except urllib.error.HTTPError as error:
            # GitHub answers 422 for a label the repository has.
            if error.code != 422:
                raise

    def with_label(self, label: str) -> list[dict[str, Any]]:
        """Every issue with `label`, open or closed, but pull requests, as GitHub lists them."""
        issues: list[dict[str, Any]] = []
        query = urllib.parse.urlencode({"labels": label, "state": "all", "per_page": 100})
        url: str | None = f"{self._repository_url}/issues?{query}"
        while url is not None:
            page, link = self._request_url("GET", url, None)
            issues += [issue for issue in page if "pull_request" not in issue]
            # The `Link` header GitHub sends with a page of a listing names the next page.
            next_page = re.search(r'<(?P<url>[^>]+)>;\s*rel="next"', link or "")
            # The token goes with every request, so only to GitHub's API.
            url = next_page.group("url") if next_page and next_page.group("url").startswith(self.api_url) else None
        return issues

    def create(self, *, title: str, body: str, labels: list[str]) -> int:
        """Open an issue, and return its number."""
        return int(self._request("POST", "/issues", {"title": title, "body": body, "labels": labels})["number"])

    def update(self, number: int, fields: dict[str, Any]) -> None:
        """Change the `fields` of issue `number`, such as its `body` or its `state`."""
        self._request("PATCH", f"/issues/{number}", fields)

    def comment(self, number: int, body: str) -> None:
        """Comment on issue `number`."""
        self._request("POST", f"/issues/{number}/comments", {"body": body})

    @property
    def _repository_url(self) -> str:
        return f"{self.api_url}/repos/{self.repository}"

    def _request(self, method: str, path: str, payload: dict[str, Any] | None) -> Any:
        """What GitHub answers `method` on `path` of the repository, with `payload` as JSON."""
        answer, _ = self._request_url(method, self._repository_url + path, payload)
        return answer

    def _request_url(self, method: str, url: str, payload: dict[str, Any] | None) -> tuple[Any, str | None]:
        """What GitHub answers `method` on `url`, with `payload` as JSON, and the answer's `Link` header."""
        data = None if payload is None else json.dumps(payload).encode()
        request = urllib.request.Request(url, data=data, method=method)
        request.add_header("Authorization", f"Bearer {self.token}")
        request.add_header("Accept", "application/vnd.github+json")
        request.add_header("X-GitHub-Api-Version", "2022-11-28")
        if data is not None:
            request.add_header("Content-Type", "application/json")
        with urllib.request.urlopen(request, timeout=30) as response:
            text = response.read().decode()
            return (json.loads(text) if text else None), response.headers.get("Link")
