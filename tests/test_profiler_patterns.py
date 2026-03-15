from __future__ import annotations

from app.agents.profiler_engine.pattern_matcher import match_patterns
from app.agents.profiler_engine.schemas import PatternSpec


def test_pattern_match_keyword_regex_url_feature() -> None:
    patterns = [
        PatternSpec(
            id="kw_1",
            name="keyword",
            type="keyword",
            category="investment",
            severity="high",
            weight=10.0,
            keywords=["保證獲利"],
            examples=[],
            mitigation="",
            references=[],
        ),
        PatternSpec(
            id="re_1",
            name="regex",
            type="regex",
            category="credential_theft",
            severity="high",
            weight=20.0,
            regex="otp|驗證碼",
            regex_flags="i",
            examples=[],
            mitigation="",
            references=[],
        ),
        PatternSpec(
            id="url_1",
            name="url feature",
            type="url_feature",
            category="url_risk",
            severity="medium",
            weight=8.0,
            feature_key="url.has_shortener",
            op="eq",
            value=True,
            examples=[],
            mitigation="",
            references=[],
        ),
    ]

    text = "這是投資機會，保證獲利。請提供 OTP 驗證碼。"
    hits, meta = match_patterns(patterns=patterns, text=text, url="https://bit.ly/demo")
    hit_ids = {hit.pattern_id for hit in hits}

    assert "kw_1" in hit_ids
    assert "re_1" in hit_ids
    assert "url_1" in hit_ids
    assert float(meta.get("pattern_score_total", 0.0)) > 0.0
