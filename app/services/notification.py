"""
Guardian Notification Service（Stub）
======================================
高風險分析結果的家人通知服務。

目前狀態：Stub（只記錄 log，不發送真實通知）

TODO 實作清單：
  1. FCM Push Notification（Android）
     - 需要 firebase-admin 套件
     - 需要在 User 資料表新增 fcm_token 欄位
     - 實作 _send_fcm(token, title, body) → bool

  2. LINE Bot 通知
     - 使用現有 LINE_CHANNEL_ACCESS_TOKEN
     - 需要在 FamilyContact 新增 line_user_id 欄位
     - 實作 _send_line_message(line_user_id, text) → bool

  3. SMS 通知（備選）
     - 整合 Twilio 或 MITAKE
     - 實作 _send_sms(phone, text) → bool

呼叫位置：
  app/api/routes/mobile.py — analyze_text(), analyze_image()
"""
from __future__ import annotations

from app.core.structured_logger import log_event


def notify_guardians_if_needed(
    user_id: str | None,
    risk_level: str,
    label: str,
    summary: str,
    db=None,
) -> bool:
    """
    當風險等級為 high 時，預計通知使用者的家人聯絡人。

    Returns:
        True  — 高風險，已進入通知流程（目前為 stub，實際未發送）
        False — 非高風險，不需通知

    注意：
        目前僅記錄 log event，不發送真實推播。
        正式版請依上方 TODO 清單實作對應通道。
    """
    if risk_level != "high":
        return False

    # ── Stub：記錄通知意圖 ──────────────────────────────────────────────────
    log_event(
        "guardian_notification_planned",
        user_id=user_id or "anonymous",
        risk_level=risk_level,
        label=label,
        summary=summary[:100],   # 避免 log 過長
        status="stub_not_sent",
        note="TODO: implement real push/LINE/SMS notification",
    )

    # ── TODO：查詢 FamilyContact 並發送通知 ─────────────────────────────────
    # if db and user_id:
    #     contacts = db.query(FamilyContact).filter(
    #         FamilyContact.elder_user_id == user_id
    #     ).all()
    #     for contact in contacts:
    #         if contact.contact_phone:
    #             _send_sms(contact.contact_phone, f"[LifeShield] {summary}")
    #         if contact.fcm_token:  # TODO: 新增 fcm_token 欄位
    #             _send_fcm(contact.fcm_token, "高風險警告", summary)

    return True  # True = 通知已規劃（stub）
