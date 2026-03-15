"""
SQLAlchemy ORM Models
=====================
三張核心資料表：

  users           — 使用者帳號（支援 user_mode + subscription_tier）
  family_contacts — 家人聯絡人（長輩 → 家人的關聯）
  analysis_logs   — 分析紀錄（每次呼叫 /analyze/* 時寫入）

Migration 策略（TODO）：
  目前以 create_all() 建表（適合 SQLite 開發期）。
  正式部署前請引入 Alembic：
    pip install alembic
    alembic init alembic
    alembic revision --autogenerate -m "init"
    alembic upgrade head
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import Boolean, Column, Date, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import relationship

from app.db.database import Base


def _uuid() -> str:
    return str(uuid.uuid4())


def _now() -> datetime:
    return datetime.now(timezone.utc)


# ─────────────────────────────────────────────────────────────────────────────
# User
# ─────────────────────────────────────────────────────────────────────────────

class User(Base):
    """
    使用者帳號。

    user_mode:
      elder — 長輩關懷模式（被保護者）
      young — 個人防詐模式（一般使用者）

    subscription_tier:
      free    — 免費（預設）
      premium — 付費個人版（預留）
      family  — 家庭方案（預留）
    """
    __tablename__ = "users"

    id                      = Column(String(36),  primary_key=True, default=_uuid)
    user_mode               = Column(String(20),  nullable=False, default="young")   # elder / young
    subscription_tier       = Column(String(20),  nullable=False, default="free")    # free / premium / family
    display_name            = Column(String(100), nullable=True)
    contact_phone           = Column(String(30),  nullable=True)
    contact_email           = Column(String(200), nullable=True)
    daily_blessing_enabled  = Column(Boolean,     nullable=False, default=True, server_default="1")
    created_at              = Column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at              = Column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)

    # 關聯
    family_contacts = relationship(
        "FamilyContact",
        back_populates="elder_user",
        cascade="all, delete-orphan",
        lazy="select",
    )
    analysis_logs = relationship(
        "AnalysisLog",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="select",
    )
    device_tokens = relationship(
        "DeviceToken",
        back_populates="user",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<User id={self.id!r} mode={self.user_mode!r} tier={self.subscription_tier!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# FamilyContact
# ─────────────────────────────────────────────────────────────────────────────

class FamilyContact(Base):
    """
    家人聯絡人。

    每一筆記錄代表：某位長輩（elder_user_id）關聯的一位家人。
    is_primary=True 代表主要聯絡人（高風險時優先通知）。

    通知邏輯（TODO）：
      目前 guardian_notified 欄位只記錄是否「預計通知」（stub）。
      正式版本需實作 FCM / LINE Bot / SMS 發送。
    """
    __tablename__ = "family_contacts"

    id                 = Column(String(36),  primary_key=True, default=_uuid)
    elder_user_id      = Column(String(36),  ForeignKey("users.id"), nullable=False)
    family_name        = Column(String(100), nullable=False)
    relationship_label = Column(String(50),  nullable=True)   # son / daughter / spouse / friend / other
    contact_phone      = Column(String(30),  nullable=True)
    contact_email      = Column(String(200), nullable=True)
    is_primary         = Column(Boolean,     nullable=False, default=False)
    created_at         = Column(DateTime(timezone=True), nullable=False, default=_now)

    # ORM 關聯（注意：不可用 "relationship" 作為欄位名稱，會與 SQLAlchemy 的 relationship() 衝突）
    elder_user = relationship("User", back_populates="family_contacts")

    def __repr__(self) -> str:
        return (
            f"<FamilyContact id={self.id!r} elder={self.elder_user_id!r}"
            f" name={self.family_name!r} primary={self.is_primary}>"
        )


# ─────────────────────────────────────────────────────────────────────────────
# AnalysisLog
# ─────────────────────────────────────────────────────────────────────────────

class AnalysisLog(Base):
    """
    分析紀錄。

    每次呼叫 /analyze/text 或 /analyze/image 時寫入一筆。
    user_id 可為 NULL（未登入使用者）。

    PII 考量（TODO）：
      input_text 可能含有敏感個資，正式上線前應評估是否僅儲存 hash 或截斷版本。
      可參考現有的 app/utils/pii_redact.py。
    """
    __tablename__ = "analysis_logs"

    id                       = Column(String(36),  primary_key=True, default=_uuid)
    user_id                  = Column(String(36),  ForeignKey("users.id"), nullable=True)
    analysis_type            = Column(String(20),  nullable=False, default="text")  # text / image / audio
    input_text               = Column(Text,        nullable=True)   # TODO: PII review
    risk_level               = Column(String(10),  nullable=False, default="low")   # low / medium / high
    label                    = Column(String(30),  nullable=False, default="social")
    score                    = Column(Float,       nullable=False, default=0.0)
    reason_json              = Column(Text,        nullable=True)   # JSON array string
    advice                   = Column(Text,        nullable=True)
    guardian_notified        = Column(Boolean,     nullable=False, default=False)
    created_at               = Column(DateTime(timezone=True), nullable=False, default=_now)

    # 關聯
    user = relationship("User", back_populates="analysis_logs")

    # ── helpers ──────────────────────────────────────────────────────────────

    def set_reason(self, reason: list[str]) -> None:
        """將 reason list 序列化後存入 reason_json。"""
        self.reason_json = json.dumps(reason, ensure_ascii=False)

    def get_reason(self) -> list[str]:
        """從 reason_json 反序列化 reason list。"""
        if not self.reason_json:
            return []
        try:
            return json.loads(self.reason_json)
        except Exception:
            return []

    def __repr__(self) -> str:
        return (
            f"<AnalysisLog id={self.id!r} type={self.analysis_type!r}"
            f" level={self.risk_level!r} score={self.score}>"
        )


# ─────────────────────────────────────────────────────────────────────────────
# DeviceToken
# ─────────────────────────────────────────────────────────────────────────────

class DeviceToken(Base):
    """
    FCM 裝置推播 Token。

    platform: android / ios / web
    is_active: False 代表 token 已失效（FCM 回傳 invalid token 後自動標記）。
    一個使用者可有多筆 token（多裝置），但同一 fcm_token 只存一筆。
    """
    __tablename__ = "device_tokens"

    id         = Column(String(36),  primary_key=True, default=_uuid)
    user_id    = Column(String(36),  ForeignKey("users.id"), nullable=True)
    fcm_token  = Column(Text,        nullable=False, unique=True)
    platform   = Column(String(20),  nullable=False, default="android")  # android / ios / web
    is_active  = Column(Boolean,     nullable=False, default=True)
    created_at = Column(DateTime(timezone=True), nullable=False, default=_now)
    updated_at = Column(DateTime(timezone=True), nullable=False, default=_now, onupdate=_now)

    user = relationship("User", back_populates="device_tokens")

    def __repr__(self) -> str:
        return f"<DeviceToken id={self.id!r} platform={self.platform!r} active={self.is_active}>"


# ─────────────────────────────────────────────────────────────────────────────
# DailyBlessing
# ─────────────────────────────────────────────────────────────────────────────

class DailyBlessing(Base):
    """
    每日安心祝福內容。

    每天一筆（blessing_date unique）。
    若當天無記錄，scheduler 與 GET /daily-blessings/today 會使用內建預設祝福。
    """
    __tablename__ = "daily_blessings"

    id            = Column(String(36), primary_key=True, default=_uuid)
    blessing_date = Column(Date,       nullable=False, unique=True)
    title         = Column(String(200), nullable=False)
    body          = Column(Text,        nullable=False)
    image_url     = Column(String(500), nullable=True)
    blessing_type = Column(String(30),  nullable=False, default="morning")  # morning / general
    created_at    = Column(DateTime(timezone=True), nullable=False, default=_now)

    notification_logs = relationship(
        "NotificationLog",
        back_populates="blessing",
        cascade="all, delete-orphan",
        lazy="select",
    )

    def __repr__(self) -> str:
        return f"<DailyBlessing date={self.blessing_date} title={self.title!r}>"


# ─────────────────────────────────────────────────────────────────────────────
# NotificationLog
# ─────────────────────────────────────────────────────────────────────────────

class NotificationLog(Base):
    """
    FCM 推播發送紀錄。

    status:
      sent          — 成功送達 FCM
      failed        — FCM 回傳一般錯誤
      invalid_token — FCM 回傳 token 無效（已自動將 device_token.is_active=False）
    """
    __tablename__ = "notification_logs"

    id              = Column(String(36), primary_key=True, default=_uuid)
    blessing_id     = Column(String(36), ForeignKey("daily_blessings.id"), nullable=False)
    device_token_id = Column(String(36), ForeignKey("device_tokens.id"), nullable=True)
    user_id         = Column(String(36), nullable=True)
    status          = Column(String(30), nullable=False, default="sent")   # sent / failed / invalid_token
    fcm_message_id  = Column(String(200), nullable=True)
    error_message   = Column(Text,        nullable=True)
    sent_at         = Column(DateTime(timezone=True), nullable=False, default=_now)

    blessing = relationship("DailyBlessing", back_populates="notification_logs")

    def __repr__(self) -> str:
        return f"<NotificationLog blessing={self.blessing_id!r} status={self.status!r}>"
