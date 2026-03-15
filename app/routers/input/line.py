import base64
import hashlib
import hmac
import json
import logging
import re
from typing import Any

import requests
from fastapi import APIRouter, Request

from app.core.config import get_settings
from app.models.schemas import AnalyzeRequest, AnalyzeResult
from app.services.analyze_flow import analyze_payload
from app.services.ocr_pipeline import extract_text_from_image_bytes

router = APIRouter(prefix="/line", tags=["input-line"])
LOGGER = logging.getLogger(__name__)

LINE_REPLY_API = "https://api.line.me/v2/bot/message/reply"
LINE_CONTENT_API_TMPL = "https://api-data.line.me/v2/bot/message/{message_id}/content"
OCR_LOW_QUALITY_REPLY = "我看不到足夠清晰的文字，請改傳原圖或先裁切對話區再上傳。"
GENERIC_REPLY = "LifeShield AI 已收到訊息，請稍後再試。"

RISK_LABEL_ZH: dict[str, str] = {
    "fake_news": "假訊息",
    "scam": "詐騙",
    "phishing": "釣魚",
    "job": "求職詐騙",
    "investment": "投資詐騙",
    "social": "社交工程",
}

RISK_LEVEL_ZH: dict[str, str] = {
    "low": "低",
    "medium": "中",
    "high": "高",
}


def _verify_line_signature(channel_secret: str, raw_body: bytes, signature: str | None) -> bool:
    if not channel_secret or not signature:
        return False
    digest = hmac.new(channel_secret.encode("utf-8"), raw_body, hashlib.sha256).digest()
    expected = base64.b64encode(digest).decode("utf-8")
    return hmac.compare_digest(expected, signature.strip())


def _clip_text(text: str, max_chars: int) -> str:
    if max_chars <= 0:
        return text
    if len(text) <= max_chars:
        return text
    if max_chars <= 3:
        return text[:max_chars]
    return text[: max_chars - 3] + "..."


def _short_summary(text: str, max_chars: int = 120) -> str:
    compact = re.sub(r"\s+", " ", text).strip()
    if len(compact) <= max_chars:
        return compact
    return compact[: max_chars - 3] + "..."


def _extract_first_url(text: str) -> str | None:
    if not text:
        return None
    match = re.search(r"https?://[^\s]+|www\.[^\s]+", text, flags=re.IGNORECASE)
    if not match:
        return None
    raw = match.group(0).strip(".,;:()[]{}<>\"'")
    if not raw:
        return None
    if raw.lower().startswith("www."):
        return f"https://{raw}"
    return raw


def _mask_sensitive(text: str) -> str:
    masked = text or ""
    masked = re.sub(r"(?:\+?886[-\s]?)?0?9\d{2}[-\s]?\d{3}[-\s]?\d{3}", "[PHONE]", masked)
    masked = re.sub(r"\b\d{10,16}\b", "[ACCOUNT]", masked)
    masked = re.sub(
        r"(?:line[\s_-]*id)\s*[:：]?\s*[a-zA-Z0-9._-]{3,}",
        "line id: [LINE_ID]",
        masked,
        flags=re.IGNORECASE,
    )
    masked = re.sub(r"(?<!\w)@[a-zA-Z0-9._-]{4,}(?!\w)", "@[LINE_ID]", masked)
    return masked


def _collect_reasons(report: AnalyzeResult) -> list[str]:
    merged: list[str] = []
    for item in report.evidence:
        candidate = item.strip()
        if candidate and candidate not in merged:
            merged.append(candidate)
        if len(merged) >= 4:
            break

    defaults = [
        "訊息中出現高風險語句與常見詐騙模式。",
        "請先驗證來源真實性，再決定是否回覆或轉傳。",
    ]
    for item in defaults:
        if len(merged) >= 2:
            break
        if item not in merged:
            merged.append(item)
    return merged[:4]


def _collect_actions(report: AnalyzeResult) -> list[str]:
    defaults = [
        "先停止互動，不要匯款或提供帳號密碼。",
        "保留對話、網址與轉帳紀錄作為證據。",
        "可撥打 165 反詐騙專線進一步查證。",
    ]

    output: list[str] = []
    for item in report.actions:
        candidate = item.strip()
        if candidate and candidate not in output:
            output.append(candidate)
        if len(output) >= 3:
            break

    for item in defaults:
        if len(output) >= 3:
            break
        if item not in output:
            output.append(item)
    return output[:3]


def _build_risk_report_text(report: AnalyzeResult, max_chars: int) -> str:
    label_zh = RISK_LABEL_ZH.get(report.risk_label, report.risk_label)
    level_zh = RISK_LEVEL_ZH.get(report.risk_level, report.risk_level)
    confidence_score = int(round(max(0.0, min(1.0, report.confidence)) * 100))
    reasons = _collect_reasons(report)
    actions = _collect_actions(report)

    lines = [
        f"風險等級：{level_zh}｜類別：{label_zh}｜信心值：{confidence_score}/100（數值越高代表越像該類別詐騙）",
    ]

    if reasons:
        lines.append("")
        lines.append("判斷依據：")
        for idx, reason in enumerate(reasons, start=1):
            lines.append(f"{idx}. {reason}")

    if actions:
        lines.append("")
        lines.append("建議：")
        for idx, action in enumerate(actions, start=1):
            lines.append(f"{idx}. {action}")

    if report.event_id:
        lines.append("")
        lines.append(f"Ref: {report.event_id[:8]}")

    return _clip_text("\n".join(lines), max_chars=max_chars)


def _build_image_analysis_reply(ocr_text: str, report: AnalyzeResult, max_chars: int) -> str:
    summary = _short_summary(ocr_text, max_chars=120)
    report_text = _build_risk_report_text(report, max_chars=max_chars)
    body = f"OCR 摘要：\n{summary}\n\n{report_text}"
    return _clip_text(body, max_chars=max_chars)


def _download_line_image_content(access_token: str, message_id: str) -> bytes | None:
    if not access_token or not message_id:
        return None
    url = LINE_CONTENT_API_TMPL.format(message_id=message_id)
    headers = {"Authorization": f"Bearer {access_token}"}
    try:
        response = requests.get(url, headers=headers, timeout=20)
    except requests.RequestException:
        return None

    if response.status_code >= 400:
        return None
    return response.content


def _extract_message_events(payload: dict[str, Any]) -> list[dict[str, str]]:
    raw_events = payload.get("events")
    if not isinstance(raw_events, list):
        return []

    output: list[dict[str, str]] = []
    for event in raw_events:
        if not isinstance(event, dict) or event.get("type") != "message":
            continue

        reply_token = str(event.get("replyToken") or "").strip()
        message = event.get("message")
        if not reply_token or not isinstance(message, dict):
            continue

        message_type = str(message.get("type") or "").strip()
        if message_type == "text":
            text = str(message.get("text") or "").strip()
            if text:
                output.append({"kind": "text", "text": text, "reply_token": reply_token})
            continue

        if message_type == "image":
            message_id = str(message.get("id") or "").strip()
            if message_id:
                output.append({"kind": "image", "message_id": message_id, "reply_token": reply_token})

    return output


def _reply_to_line(access_token: str, reply_token: str, text: str) -> bool:
    body = {"replyToken": reply_token, "messages": [{"type": "text", "text": text}]}
    headers = {"Authorization": f"Bearer {access_token}", "Content-Type": "application/json"}
    try:
        response = requests.post(LINE_REPLY_API, headers=headers, json=body, timeout=15)
    except requests.RequestException:
        return False
    return response.status_code < 400


@router.post("/webhook")
async def line_webhook(request: Request) -> dict[str, int | bool]:
    settings = get_settings()
    channel_secret = settings.resolved_line_channel_secret
    access_token = settings.resolved_line_channel_access_token
    max_chars = min(settings.resolved_max_reply_text_chars, 900)

    if not channel_secret or not access_token:
        return {"ok": True, "processed_events": 0, "replied_events": 0}

    raw_body = await request.body()
    signature = request.headers.get("X-Line-Signature")
    if not _verify_line_signature(channel_secret, raw_body, signature):
        return {"ok": True, "processed_events": 0, "replied_events": 0}

    try:
        payload = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        return {"ok": True, "processed_events": 0, "replied_events": 0}

    events = _extract_message_events(payload)
    replied_events = 0

    for event in events:
        reply_text = GENERIC_REPLY

        if event["kind"] == "text":
            source_text = event.get("text", "")
            LOGGER.info("[LINE] text message preview=%s", _mask_sensitive(_short_summary(source_text, max_chars=120)))
            try:
                detected_url = _extract_first_url(source_text)
                report = analyze_payload(AnalyzeRequest(text=source_text, url=detected_url, source="text"))
                reply_text = _build_risk_report_text(report, max_chars=max_chars)
            except Exception:
                pass

        if event["kind"] == "image":
            try:
                message_id = event.get("message_id", "")
                image_bytes = _download_line_image_content(access_token, message_id) or b""
                ocr_result = extract_text_from_image_bytes(image_bytes)
                ocr_text = str(ocr_result.get("text", ""))
                ocr_debug = ocr_result.get("debug", {})
                LOGGER.info("[LINE] image OCR preview=%s", _mask_sensitive(_short_summary(ocr_text, max_chars=120)))
                low_quality = bool(ocr_result.get("low_quality", True))
                if low_quality:
                    reply_text = OCR_LOW_QUALITY_REPLY
                else:
                    try:
                        detected_url = _extract_first_url(ocr_text)
                        report = analyze_payload(AnalyzeRequest(text=ocr_text, url=detected_url, source="image"))
                        reply_text = _build_image_analysis_reply(ocr_text, report, max_chars=max_chars)
                    except Exception:
                        pass
            except Exception:
                reply_text = GENERIC_REPLY

        sent = _reply_to_line(access_token, event["reply_token"], _clip_text(reply_text, max_chars=max_chars))
        if sent:
            replied_events += 1

    return {"ok": True, "processed_events": len(events), "replied_events": replied_events}
