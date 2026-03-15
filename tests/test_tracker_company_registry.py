"""Unit tests for Taiwan company registry lookup (mocked)."""
from __future__ import annotations

from unittest.mock import MagicMock, patch

from app.agents.tracker.company_registry_tw import lookup_company


def _mock_gcis_response(rows: list[dict]) -> MagicMock:
    mock = MagicMock()
    mock.status_code = 200
    mock.json.return_value = rows
    return mock


def test_lookup_empty_name():
    result = lookup_company("")
    assert result == []


def test_lookup_stub_mode():
    with patch("app.agents.tracker.company_registry_tw.get_settings") as mock_cfg:
        settings = MagicMock()
        settings.resolved_moea_mode = "stub"
        mock_cfg.return_value = settings
        result = lookup_company("台積電")
    assert result == []


def test_lookup_by_name_success():
    rows = [
        {
            "Company_Name": "測試有限公司",
            "Business_Accounting_NO": "12345678",
            "Company_Status_Desc": "核准設立",
            "Responsible_Name": "王小明",
            "Company_Location": "台北市",
        }
    ]
    with patch("app.agents.tracker.company_registry_tw.get_settings") as mock_cfg, \
         patch("requests.get", return_value=_mock_gcis_response(rows)):
        settings = MagicMock()
        settings.resolved_moea_mode = "live"
        mock_cfg.return_value = settings
        result = lookup_company("測試有限公司")

    assert len(result) == 1
    assert result[0].name == "測試有限公司"
    assert result[0].tax_id == "12345678"
    assert result[0].status == "核准設立"
    assert result[0].representative == "王小明"
    assert result[0].address == "台北市"


def test_lookup_by_tax_id():
    rows = [
        {
            "Business_Name": "某某行號",
            "Business_Accounting_NO": "87654321",
            "Business_Status_Desc": "核准設立",
        }
    ]
    with patch("app.agents.tracker.company_registry_tw.get_settings") as mock_cfg, \
         patch("requests.get", return_value=_mock_gcis_response(rows)):
        settings = MagicMock()
        settings.resolved_moea_mode = "live"
        mock_cfg.return_value = settings
        result = lookup_company("87654321")

    assert len(result) == 1
    assert result[0].tax_id == "87654321"


def test_lookup_http_error():
    with patch("app.agents.tracker.company_registry_tw.get_settings") as mock_cfg, \
         patch("requests.get", return_value=MagicMock(status_code=500)):
        settings = MagicMock()
        settings.resolved_moea_mode = "live"
        mock_cfg.return_value = settings
        result = lookup_company("測試公司")

    assert result == []


def test_lookup_dedup():
    """Duplicate company names from multiple ORG entities should be deduped."""
    rows = [
        {"Company_Name": "重複公司", "Business_Accounting_NO": "11111111"},
        {"Company_Name": "重複公司", "Business_Accounting_NO": "11111111"},
    ]
    with patch("app.agents.tracker.company_registry_tw.get_settings") as mock_cfg, \
         patch("requests.get", return_value=_mock_gcis_response(rows)):
        settings = MagicMock()
        settings.resolved_moea_mode = "live"
        mock_cfg.return_value = settings
        result = lookup_company("重複公司")

    names = [r.name for r in result]
    assert len(names) == len(set(names))
