"""Unit tests for web search provider (mocked)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.agents.tracker.web_search import _domain, _search_bing, _search_duckduckgo, _search_serpapi


def _fake_serpapi_resp(results: list[dict]) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = {"organic_results": results}
    return mock


def _fake_bing_resp(results: list[dict]) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = {"webPages": {"value": results}}
    return mock


def test_domain_extraction():
    assert _domain("https://www.example.com/path") == "example.com"
    assert _domain("https://sub.domain.org") == "sub.domain.org"
    assert _domain("invalid") == ""


def test_search_serpapi_success():
    items = [
        {"link": "https://cofacts.tw/1", "title": "詐騙資訊", "snippet": "已驗證為詐騙"},
    ]
    with patch("requests.get", return_value=_fake_serpapi_resp(items)):
        results = _search_serpapi("test scam", k=5, api_key="fake-key")
    assert len(results) == 1
    assert results[0]["url"] == "https://cofacts.tw/1"
    assert results[0]["domain"] == "cofacts.tw"


def test_search_serpapi_http_error():
    with patch("requests.get", return_value=MagicMock(status_code=403)):
        results = _search_serpapi("test", k=5, api_key="key")
    assert results == []


def test_search_bing_success():
    items = [
        {"url": "https://npa.gov.tw/alert", "name": "警政署防詐", "snippet": "請勿轉帳"},
    ]
    with patch("requests.get", return_value=_fake_bing_resp(items)):
        results = _search_bing("scam query", k=5, api_key="fake-bing-key")
    assert len(results) == 1
    assert results[0]["domain"] == "npa.gov.tw"


def test_search_bing_http_error():
    with patch("requests.get", return_value=MagicMock(status_code=401)):
        results = _search_bing("test", k=5, api_key="key")
    assert results == []


def test_search_duckduckgo_import_error():
    """Falls back gracefully when beautifulsoup4 not installed."""
    with patch.dict("sys.modules", {"bs4": None}):
        results = _search_duckduckgo("test", k=5)
    assert results == []


def test_search_duckduckgo_request_exception():
    with patch("requests.get", side_effect=Exception("timeout")):
        results = _search_duckduckgo("test query", k=5)
    assert results == []
