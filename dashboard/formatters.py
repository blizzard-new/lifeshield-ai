from __future__ import annotations

from typing import Any


def _clip(text: str, max_chars: int = 28) -> str:
    value = (text or "").strip()
    if len(value) <= max_chars:
        return value
    if max_chars <= 1:
        return value[:max_chars]
    return value[: max_chars - 1] + "…"


def _append_reason(reasons: list[str], text: str) -> None:
    value = _clip(text, max_chars=28)
    if value and value not in reasons:
        reasons.append(value)


def _status_by_risk_level(risk_level: str) -> str:
    normalized = (risk_level or "").strip().lower()
    if normalized == "high":
        return "high"
    if normalized == "medium":
        return "attention"
    return "safe"


def _extract_priority_reasons(result: dict[str, Any]) -> list[str]:
    reasons: list[str] = []
    signals = result.get("signals", {}) if isinstance(result.get("signals"), dict) else {}

    safe = signals.get("safe_browsing", {}) if isinstance(signals.get("safe_browsing"), dict) else {}
    if bool(safe.get("is_malicious", False)):
        _append_reason(reasons, "網址已命中惡意清單")

    heuristic = signals.get("url_heuristic", {}) if isinstance(signals.get("url_heuristic"), dict) else {}
    if bool(heuristic.get("suspect", False)):
        _append_reason(reasons, "連結特徵疑似釣魚")

    image_signal = signals.get("image_signal", {}) if isinstance(signals.get("image_signal"), dict) else {}
    if bool(image_signal.get("hit", False)):
        _append_reason(reasons, "圖片出現高風險關鍵詞")

    classifier = signals.get("classifier", {}) if isinstance(signals.get("classifier"), dict) else {}
    keywords = classifier.get("matched_keywords", []) if isinstance(classifier.get("matched_keywords"), list) else []
    if keywords:
        compact = "、".join(str(item).strip() for item in keywords[:2] if str(item).strip())
        if compact:
            _append_reason(reasons, f"內容提到：{compact}")

    domain_intel = signals.get("domain_intel", {}) if isinstance(signals.get("domain_intel"), dict) else {}
    if bool(domain_intel.get("suspect", False)):
        _append_reason(reasons, "網域看起來不太可信")

    fact = signals.get("fact_check", {}) if isinstance(signals.get("fact_check"), dict) else {}
    if bool(fact.get("has_related_claim", False)):
        _append_reason(reasons, "查核資料有相關警示")

    ner = signals.get("ner", {}) if isinstance(signals.get("ner"), dict) else {}
    entities = ner.get("entities", {}) if isinstance(ner.get("entities"), dict) else {}
    has_money = bool(entities.get("money"))
    has_phone = bool(entities.get("phone_tw"))
    if has_money or has_phone:
        _append_reason(reasons, "內容涉及金流或聯絡資訊")

    evidence = result.get("evidence", []) if isinstance(result.get("evidence"), list) else []
    for item in evidence:
        value = str(item).strip()
        if not value:
            continue
        _append_reason(reasons, value)
        if len(reasons) >= 2:
            break

    if not reasons:
        reasons.append("訊息內容有可疑風險跡象")
    return reasons[:2]


def _steps_by_label(label: str, risk_level: str) -> list[str]:
    normalized = (label or "").strip().lower()
    if normalized == "investment":
        return [
            "先不要匯款，也不要再加碼。",
            "改用官方管道查證平台合法性。",
            "保留對話與收款資訊，必要時通報 165。",
        ]
    if normalized == "phishing":
        return [
            "不要點連結、不要輸入帳密或 OTP。",
            "改用官方 App 或官網手動登入。",
            "若已輸入資料，立即改密碼並通報客服。",
        ]
    if normalized == "job":
        return [
            "先不要支付保證金或任何費用。",
            "向公司官網與勞動主管機關確認職缺。",
            "保留對話證據，避免提供證件正本。",
        ]
    if normalized in {"dating", "social"}:
        return [
            "先暫停金錢往來與個資提供。",
            "改用其他方式確認對方真實身份。",
            "若有金流要求，先諮詢家人或 165。",
        ]
    if normalized == "fake_news":
        return [
            "先不要轉傳，先查證來源。",
            "比對官方公告與可信查核平台。",
            "若內容涉及金流，先視為高風險。",
        ]
    if (risk_level or "").strip().lower() == "high":
        return [
            "先中止互動，不要轉帳。",
            "保留對話、截圖與網址證據。",
            "立即通報 165 或相關平台客服。",
        ]
    return [
        "保持警覺，先做來源查證。",
        "避免提供帳號、密碼與驗證碼。",
        "若對方催促金流，先暫停回覆。",
    ]


def format_senior_view(result: dict[str, Any]) -> dict[str, Any]:
    risk_level = str(result.get("risk_level", "low")).strip().lower()
    risk_label = str(result.get("risk_label", "other")).strip().lower()
    return {
        "big_status": _status_by_risk_level(risk_level),
        "key_reasons": _extract_priority_reasons(result),
        "next_steps": _steps_by_label(risk_label, risk_level),
    }


def build_refusal_script(result: dict[str, Any]) -> str:
    label = str(result.get("risk_label", "")).strip().lower()
    if label == "investment":
        return "我不會參與保證獲利投資，也不會先匯款，請提供官方合法文件，謝謝。"
    if label == "phishing":
        return "我不會點連結或提供 OTP，若有問題我會自行透過官方客服處理，謝謝。"
    if label == "job":
        return "我不會先支付保證金或訓練費，請走正式聘僱流程與合約，謝謝。"
    if label in {"dating", "social"}:
        return "我不方便借款或轉帳，請走正式、可驗證的官方管道聯絡，謝謝。"
    return "我不方便提供個資或金流資訊，後續請以官方管道聯絡，謝謝。"

