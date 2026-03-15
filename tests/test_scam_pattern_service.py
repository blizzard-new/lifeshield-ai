from __future__ import annotations

from app.services.scam_pattern_service import match_marketplace_scam_patterns


def test_match_marketplace_scam_patterns_multiple_hits() -> None:
    text = (
        "Cannot use platform payment. Add me on Telegram. "
        "Buyer will arrange courier pickup. Please fill this form "
        "and send your bank account plus OTP."
    )

    result = match_marketplace_scam_patterns(text=text)
    matched_ids = {item["id"] for item in result["matched_patterns"]}

    assert result["risk_type"] == "shopping_scam"
    assert result["score"] > 0.0
    assert "cannot_use_platform_payment" in matched_ids
    assert "move_off_platform" in matched_ids
    assert "buyer_arranges_courier_driver_pickup" in matched_ids
    assert "asks_seller_fill_form" in matched_ids
    assert "asks_sensitive_info" in matched_ids


def test_match_marketplace_scam_patterns_detects_form_url() -> None:
    result = match_marketplace_scam_patterns(
        text="Please verify your order details.",
        url="https://forms.gle/example",
    )
    matched_ids = {item["id"] for item in result["matched_patterns"]}

    assert "asks_seller_fill_form" in matched_ids
    assert result["score"] > 0.0


def test_match_marketplace_scam_patterns_detects_repetitive_private_comment() -> None:
    result = match_marketplace_scam_patterns(text="\u79c1\u6211 \u79c1\u6211 \u79c1\u6211")
    matched_ids = {item["id"] for item in result["matched_patterns"]}

    assert "repetitive_private_me_comment" in matched_ids
    assert result["score"] > 0.0


def test_match_marketplace_scam_patterns_no_hits() -> None:
    result = match_marketplace_scam_patterns(text="Can we meet in person at the station tomorrow?")

    assert result["risk_type"] == "shopping_scam"
    assert result["score"] == 0.0
    assert result["matched_patterns"] == []
