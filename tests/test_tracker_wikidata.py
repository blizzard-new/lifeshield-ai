"""Unit tests for Wikidata client (mocked requests)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.agents.tracker.wikidata_client import search_entity


def _mock_search_response(qid: str, label: str, description: str) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = {
        "search": [
            {
                "id": qid,
                "label": label,
                "description": description,
                "aliases": [],
            }
        ]
    }
    return mock


def _mock_entity_response(qid: str) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = {
        "entities": {
            qid: {
                "claims": {
                    "P856": [
                        {
                            "mainsnak": {
                                "datavalue": {
                                    "type": "string",
                                    "value": "https://www.tsmc.com",
                                }
                            }
                        }
                    ]
                }
            }
        }
    }
    return mock


def test_search_entity_found():
    with patch("requests.get") as mock_get:
        mock_get.side_effect = [
            _mock_search_response("Q713418", "台積電", "半導體公司"),
            _mock_entity_response("Q713418"),
        ]
        result = search_entity("台積電", lang="zh")
    assert result["found"] is True
    assert result["qid"] == "Q713418"
    assert result["label"] == "台積電"
    assert result["description"] == "半導體公司"
    assert result["claims"].get("official_website") == "https://www.tsmc.com"


def test_search_entity_empty():
    result = search_entity("", lang="zh")
    assert result["found"] is False


def test_search_entity_no_results():
    with patch("requests.get") as mock_get:
        mock_get.return_value = MagicMock(status_code=200, **{"json.return_value": {"search": []}})
        result = search_entity("不存在xyz", lang="zh")
    assert result["found"] is False


def test_search_entity_request_exception():
    with patch("requests.get", side_effect=Exception("network error")):
        result = search_entity("台積電", lang="zh")
    assert result["found"] is False


def test_search_entity_source_field():
    with patch("requests.get") as mock_get:
        mock_get.side_effect = [
            _mock_search_response("Q1", "TestCo", "test company"),
            _mock_entity_response("Q1"),
        ]
        result = search_entity("TestCo", lang="en")
    assert result["source"] == "wikidata"
