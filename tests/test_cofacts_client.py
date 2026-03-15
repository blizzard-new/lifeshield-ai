from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import requests

from app.agents.verifier.cofacts_client import CofactsClient
from app.agents.verifier.schemas import DecisionLogEntry


def _write_fallback(path: Path) -> None:
    path.write_text(
        json.dumps(
            [
                {
                    "title": "詐騙投資群組",
                    "summary": "要求先匯款並保證獲利，多為詐騙手法。",
                    "url": "https://cofacts.tw/article/demo",
                    "tags": ["詐騙", "投資"],
                }
            ],
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )


def test_cofacts_key_missing_fallback(tmp_path: Path) -> None:
    fallback = tmp_path / "cofacts_fallback.json"
    _write_fallback(fallback)

    decision_log: list[DecisionLogEntry] = []
    client = CofactsClient(app_secret="", fallback_data_path=fallback)
    items = client.search("先匯款 保證獲利", k=3, decision_log=decision_log)

    assert items
    assert items[0].source == "cofacts_hf_fallback_stub"
    assert any(row.event == "cofacts_key_missing_fallback" for row in decision_log)


def test_cofacts_graphql_success() -> None:
    response = MagicMock()
    response.status_code = 200
    response.content = b'{"ok":true}'
    response.json.return_value = {
        "data": {
            "ListArticles": {
                "edges": [
                    {
                        "node": {
                            "id": "abc123",
                            "text": "請點擊連結輸入驗證碼",
                            "articleReplies": [
                                {
                                    "reply": {
                                        "id": "r1",
                                        "type": "RUMOR",
                                        "text": "這是詐騙，勿提供 OTP",
                                        "reference": "165 反詐騙專線提醒",
                                        "hyperlinks": [
                                            {"url": "https://165.npa.gov.tw", "title": "165 反詐騙"}
                                        ],
                                    }
                                }
                            ],
                        }
                    }
                ]
            }
        }
    }
    post_mock = MagicMock(return_value=response)
    session = SimpleNamespace(post=post_mock)

    client = CofactsClient(app_secret="secret-token", session=session)
    items = client.search("點連結 驗證碼", k=3, decision_log=[])

    assert items
    assert items[0].source == "cofacts"
    assert "165.npa.gov.tw" in items[0].url
    kwargs = post_mock.call_args.kwargs
    assert kwargs["headers"]["x-app-secret"] == "secret-token"


def test_cofacts_graphql_error_then_fallback(tmp_path: Path) -> None:
    fallback = tmp_path / "cofacts_fallback.json"
    _write_fallback(fallback)

    post_mock = MagicMock(side_effect=requests.RequestException("timeout"))
    session = SimpleNamespace(post=post_mock)
    decision_log: list[DecisionLogEntry] = []

    client = CofactsClient(app_secret="secret-token", fallback_data_path=fallback, session=session, max_retries=0)
    items = client.search("先匯款 保證獲利", decision_log=decision_log)

    assert items
    assert items[0].source == "cofacts_hf_fallback_stub"
    assert any(row.event == "cofacts_graphql_failed" for row in decision_log)
    assert any(row.event == "cofacts_graphql_nohit_fallback" for row in decision_log)
