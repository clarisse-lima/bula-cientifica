"""HttpFetcher behaviour (cache, retries, 404, 4xx) with a stand-in for httpx, so no network is needed."""

import sys
import types

import pytest

from bula.http import FetchError, HttpFetcher


class FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload

    @property
    def text(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise FakeHttpx.HTTPStatusError(f"HTTP {self.status_code}")


class FakeHttpx(types.ModuleType):
    class HTTPError(Exception):
        pass

    class HTTPStatusError(HTTPError):
        pass

    def __init__(self, responses):
        super().__init__("httpx")
        self.responses = list(responses)
        self.requests = 0
        outer = self

        class Client:
            def __init__(self, **kwargs):
                pass

            def request(self, method, url, params=None, json=None):
                outer.requests += 1
                return outer.responses.pop(0)

        self.Client = Client


@pytest.fixture
def fake_httpx(monkeypatch):
    def install(*responses):
        module = FakeHttpx(responses)
        monkeypatch.setitem(sys.modules, "httpx", module)
        monkeypatch.setattr("bula.http.time.sleep", lambda seconds: None)
        return module
    return install


def test_success_is_cached(fake_httpx, tmp_path):
    httpx = fake_httpx(FakeResponse(200, {"ok": 1}))
    fetcher = HttpFetcher(cache_dir=tmp_path)
    assert fetcher.get_json("https://x/api", {"a": 1}) == {"ok": 1}
    assert fetcher.get_json("https://x/api", {"a": 1}) == {"ok": 1}  # second call from disk
    assert httpx.requests == 1


def test_retries_server_errors_then_succeeds(fake_httpx, tmp_path):
    httpx = fake_httpx(FakeResponse(503), FakeResponse(200, [1, 2]))
    assert HttpFetcher(cache_dir=tmp_path).get_json("https://x/api") == [1, 2]
    assert httpx.requests == 2


def test_gives_up_after_max_attempts(fake_httpx, tmp_path):
    fake_httpx(FakeResponse(500), FakeResponse(500), FakeResponse(500))
    with pytest.raises(FetchError, match="after 3 attempts"):
        HttpFetcher(cache_dir=tmp_path).get_json("https://x/api")


def test_404_means_not_found_not_failure(fake_httpx, tmp_path):
    fake_httpx(FakeResponse(404))
    assert HttpFetcher(cache_dir=tmp_path).get_json("https://x/api/missing") is None


def test_client_errors_are_not_retried(fake_httpx, tmp_path):
    httpx = fake_httpx(FakeResponse(400))
    with pytest.raises(FetchError):
        HttpFetcher(cache_dir=tmp_path).get_json("https://x/api?bad")
    assert httpx.requests == 1


def test_get_text_returns_text_and_caches_it_apart_from_json(fake_httpx, tmp_path):
    httpx = fake_httpx(FakeResponse(200, "ATOM      1  N   MET A   1"), FakeResponse(200, {"json": True}))
    fetcher = HttpFetcher(cache_dir=tmp_path)
    assert fetcher.get_text("https://x/model.pdb") == "ATOM      1  N   MET A   1"
    assert fetcher.get_text("https://x/model.pdb") == "ATOM      1  N   MET A   1"  # from cache
    assert fetcher.get_json("https://x/model.pdb") == {"json": True}  # a different cache entry
    assert httpx.requests == 2
