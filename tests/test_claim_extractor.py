from __future__ import annotations

from app.agents.verifier.claim_extractor import extract_claims


def test_extract_claims_empty() -> None:
    assert extract_claims("") == []


def test_extract_claims_split_and_types() -> None:
    text = "請點連結完成身份驗證。先匯款 5000 元就能啟用帳戶。"
    claims = extract_claims(text)
    assert len(claims) >= 2
    types = {claim.type for claim in claims}
    assert "link_click_request" in types
    assert "transfer_request" in types


def test_extract_claims_entities() -> None:
    text = "Line ID @safe777，請提供 OTP 999999，並轉帳到 123-456-789。"
    claims = extract_claims(text)
    assert claims
    merged_entities = [entity for claim in claims for entity in claim.entities]
    lowered = [entity.lower() for entity in merged_entities]
    assert any("otp" in item or "驗證碼" in item for item in lowered)
    assert any("@safe777" in item for item in lowered)
    assert any("123-456-789" in item for item in merged_entities)
