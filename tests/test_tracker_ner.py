"""Unit tests for tracker NER module."""
from __future__ import annotations

import pytest

from app.agents.tracker.ner import extract_entities


def test_extract_entities_empty():
    result = extract_entities("")
    assert result == []


def test_extract_url_entity():
    text = "請至 https://example-scam.com 查看詳情"
    entities = extract_entities(text)
    urls = [e for e in entities if e.type == "URL"]
    assert len(urls) >= 1
    assert "example-scam.com" in urls[0].text


def test_extract_email_entity():
    text = "聯絡我們：support@fake-bank.com"
    entities = extract_entities(text)
    emails = [e for e in entities if e.type == "EMAIL"]
    assert len(emails) >= 1
    assert "support@fake-bank.com" in emails[0].text


def test_extract_phone_entity():
    text = "客服電話：0912-345-678"
    entities = extract_entities(text)
    phones = [e for e in entities if e.type == "PHONE"]
    assert len(phones) >= 1


def test_extract_money_entity():
    text = "投資金額 NT$50,000 可獲得高額報酬"
    entities = extract_entities(text)
    money = [e for e in entities if e.type == "MONEY"]
    assert len(money) >= 1


def test_entity_fields():
    text = "mail: user@test.com"
    entities = extract_entities(text)
    for e in entities:
        assert isinstance(e.type, str)
        assert isinstance(e.text, str)
        assert isinstance(e.normalized, str)
        assert 0.0 <= e.confidence <= 1.0


def test_company_entity_regex():
    text = "台灣某某有限公司 要求您轉帳"
    entities = extract_entities(text)
    companies = [e for e in entities if e.type in {"ORG", "COMPANY"}]
    # regex should catch 有限公司 pattern
    assert any("有限公司" in e.text for e in companies)
