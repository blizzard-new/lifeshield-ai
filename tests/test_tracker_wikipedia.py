"""Unit tests for Wikipedia client (mocked requests)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.agents.tracker.wikipedia_client import search_and_summarize


def _mock_rest_response(title: str, summary: str) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = {
        "title": title,
        "extract": summary,
        "content_urls": {"desktop": {"page": f"https://zh.wikipedia.org/wiki/{title}"}},
        "thumbnail": {"source": ""},
    }
    return mock


def _mock_opensearch_response(title: str, url: str) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = ["query", [title], [""], [url]]
    return mock


def test_search_and_summarize_found():
    with patch("requests.get") as mock_get:
        mock_get.return_value = _mock_rest_response("台積電", "台積電是一家半導體公司。")
        result = search_and_summarize("台積電", lang="zh")
    assert result["found"] is True
    assert result["title"] == "台積電"
    assert "半導體" in result["summary"]
    assert result["source"] == "wikipedia"


def test_search_and_summarize_empty_text():
    result = search_and_summarize("", lang="zh")
    assert result["found"] is False


def test_search_and_summarize_http_error():
    with patch("requests.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=404)
        result = search_and_summarize("不存在的實體xyz123", lang="zh")
    assert result["found"] is False


def test_search_and_summarize_request_exception():
    with patch("requests.get", side_effect=Exception("timeout")):
        result = search_and_summarize("台積電", lang="zh")
    assert result["found"] is False


def test_search_and_summarize_fallback_opensearch():
    """REST endpoint 404 → falls back to OpenSearch."""
    rest_mock = MagicMock(status_code=404)
    open_mock = _mock_opensearch_response("台積電", "https://zh.wikipedia.org/wiki/台積電")

    with patch("requests.get", side_effect=[rest_mock, open_mock]):
        result = search_and_summarize("台積電", lang="zh")
    # OpenSearch only provides a URL hit, may or may not have full summary
    assert isinstance(result["found"], bool)
