from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import requests

from app.agents.verifier.npa165_client import NPA165Client
from app.agents.verifier.schemas import DecisionLogEntry


_CSV_TEXT = """序號,標題,發布日期,內容
1,假投資詐騙,2024/01/01 10:00,加入群組後要求先匯款並保證獲利
2,假冒客服詐騙,2024/01/02 09:30,要求提供 OTP 驗證碼並點擊連結
3,解除分期詐騙,2024/01/03 11:20,要求操作 ATM 並轉帳到指定帳戶
"""


def test_fetch_latest_dataset_from_cache(tmp_path: Path) -> None:
    cache = tmp_path / "165.csv"
    cache.write_text(_CSV_TEXT, encoding="utf-8")

    client = NPA165Client(cache_path=cache, retriever_mode="keyword")
    rows = client.fetch_latest_dataset()

    assert len(rows) == 3
    assert rows[0]["title"] == "假投資詐騙"


def test_fetch_latest_dataset_download(tmp_path: Path) -> None:
    cache = tmp_path / "165.csv"
    response = MagicMock()
    response.content = _CSV_TEXT.encode("utf-8")
    response.raise_for_status.return_value = None
    session = SimpleNamespace(get=MagicMock(return_value=response))

    client = NPA165Client(cache_path=cache, session=session)
    rows = client.fetch_latest_dataset(force_refresh=True)

    assert len(rows) == 3
    assert cache.exists()
    assert session.get.called


def test_search_returns_evidence(tmp_path: Path) -> None:
    cache = tmp_path / "165.csv"
    cache.write_text(_CSV_TEXT, encoding="utf-8")

    decision_log: list[DecisionLogEntry] = []
    client = NPA165Client(cache_path=cache, retriever_mode="keyword")
    client.fetch_latest_dataset(decision_log=decision_log)
    items = client.search("先匯款 保證獲利", k=2, decision_log=decision_log)

    assert items
    assert items[0].source == "npa165"
    assert 0.0 <= items[0].relevance_score <= 1.0
    assert any(entry.event == "npa165_search_complete" for entry in decision_log)


def test_download_failure_uses_cache_if_exists(tmp_path: Path) -> None:
    cache = tmp_path / "165.csv"
    cache.write_text(_CSV_TEXT, encoding="utf-8")
    session = SimpleNamespace(get=MagicMock(side_effect=requests.RequestException("network")))

    client = NPA165Client(cache_path=cache, session=session)
    rows = client.fetch_latest_dataset(force_refresh=True)

    assert len(rows) == 3
