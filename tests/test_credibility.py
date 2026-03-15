"""Unit tests for source credibility scorer."""
from __future__ import annotations

import pytest

from app.agents.tracker.credibility import score_source


def test_trusted_domain_wikipedia():
    score, reasons = score_source("wikipedia.org", "https://en.wikipedia.org/wiki/Test", "", None)
    assert score >= 80
    assert any("trusted_domain" in r for r in reasons)
    assert "https" in reasons


def test_trusted_gov_domain():
    score, reasons = score_source("npa.gov.tw", "https://165.npa.gov.tw/alert", "", None)
    assert score >= 70
    assert any("trusted" in r for r in reasons)


def test_trusted_tld_edu():
    score, reasons = score_source("example.edu.tw", "https://example.edu.tw/page", "", None)
    assert score >= 65
    assert any("trusted_tld" in r for r in reasons)


def test_url_shortener_penalty():
    score, reasons = score_source("bit.ly", "https://bit.ly/abc123", "", None)
    assert score < 50
    assert "url_shortener" in reasons


def test_suspicious_tld_penalty():
    score, reasons = score_source("scam.xyz", "http://scam.xyz/invest", "", None)
    assert score < 50
    assert any("suspicious_tld" in r for r in reasons)
    assert "no_https" in reasons


def test_ip_address_host():
    score, reasons = score_source("192.168.1.1", "http://192.168.1.1/login", "", None)
    assert score < 40
    assert "ip_address_host" in reasons


def test_https_bonus():
    score_https, _ = score_source("unknown.com", "https://unknown.com/page", "", None)
    score_http, _  = score_source("unknown.com", "http://unknown.com/page", "", None)
    assert score_https > score_http


def test_content_farm_keywords():
    snippet = "震驚！不轉不行的秘密曝光"
    score, reasons = score_source("content-farm.com", "http://content-farm.com/news", snippet, None)
    assert any("content_farm_keywords" in r for r in reasons)


def test_multi_source_consistent_bonus():
    signals = {"wiki_hit": 1, "wikidata_hit": 1}
    score_with, _    = score_source("reuters.com", "https://reuters.com/article", "", signals)
    score_without, _ = score_source("reuters.com", "https://reuters.com/article", "", None)
    assert score_with > score_without


def test_score_clamped_0_to_100():
    # Trigger many negative signals at once
    snippet = "震驚！不轉不行！內幕！"
    score, _ = score_source("192.168.0.1", "http://192.168.0.1/top", snippet, None)
    assert 0.0 <= score <= 100.0


def test_www_prefix_stripped():
    score_www, reasons_www = score_source("www.wikipedia.org", "https://www.wikipedia.org/wiki/X", "", None)
    assert any("trusted_domain" in r for r in reasons_www)
