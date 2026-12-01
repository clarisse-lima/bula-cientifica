"""HTTP access for every data source.

All source clients receive a `Fetcher` instead of calling httpx directly. That gives us:
- one place for timeouts, retries and caching;
- tests that run offline, by passing a fake fetcher that returns recorded responses.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Protocol


class FetchError(RuntimeError):
    """A source could not be reached or returned an error after all retries."""


class Fetcher(Protocol):
    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any: ...

    def post_json(self, url: str, body: dict[str, Any]) -> Any: ...

    def get_text(self, url: str) -> str | None: ...


class HttpFetcher:
    """Real fetcher: httpx + disk cache + retries with exponential backoff.

    The cache matters because pages are compiled in batch: re-running the pipeline
    for 20 drugs should not hit every API again, and public APIs ask for polite use.
    """

    RETRY_STATUS = {429, 500, 502, 503, 504}

    def __init__(
        self,
        cache_dir: str | Path = ".cache/http",
        timeout: float = 30.0,
        max_attempts: int = 3,
        user_agent: str = "bula-cientifica/0.1 (portfolio project)",
    ) -> None:
        import httpx  # imported here so tests can run without httpx installed

        self._client = httpx.Client(
            timeout=timeout,
            headers={"User-Agent": user_agent, "Accept": "application/json"},
            follow_redirects=True,
        )
        self._httpx = httpx
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.max_attempts = max_attempts

    def get_json(self, url: str, params: dict[str, Any] | None = None) -> Any:
        return self._request("GET", url, params=params)

    def post_json(self, url: str, body: dict[str, Any]) -> Any:
        return self._request("POST", url, body=body)

    def get_text(self, url: str) -> str | None:
        """Plain-text files (e.g. 3D structure files), with the same cache and retries."""
        return self._request("GET", url, as_text=True)

    def _cache_path(self, method: str, url: str, params: Any, body: Any, as_text: bool = False) -> Path:
        key = json.dumps([method, url, params, body] + (["text"] if as_text else []), sort_keys=True, default=str)
        return self.cache_dir / (hashlib.sha256(key.encode()).hexdigest() + ".json")

    def _request(self, method: str, url: str, params: Any = None, body: Any = None, as_text: bool = False) -> Any:
        path = self._cache_path(method, url, params, body, as_text)
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))

        last_error: Exception | None = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                response = self._client.request(method, url, params=params, json=body)
                if response.status_code == 404:
                    data = None  # "not found" is an answer, not a failure; cache it too
                elif response.status_code in self.RETRY_STATUS:
                    raise FetchError(f"{response.status_code} from {url}")
                else:
                    response.raise_for_status()
                    data = response.text if as_text else response.json()
                path.write_text(json.dumps(data), encoding="utf-8")
                return data
            except self._httpx.HTTPStatusError as error:
                # Other 4xx (bad query, etc.) will not fix themselves: fail now, don't retry.
                raise FetchError(f"{method} {url}: {error}") from error
            except (self._httpx.HTTPError, FetchError, ValueError) as error:
                last_error = error
                if attempt < self.max_attempts:
                    time.sleep(2 ** (attempt - 1))  # 1 s, 2 s, ...
        raise FetchError(f"{method} {url} failed after {self.max_attempts} attempts: {last_error}")
