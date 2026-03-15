"""
Blessing & Device Token Pydantic Schemas
=========================================
供 /devices/* 與 /daily-blessings/* 端點使用。
"""
from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field


# ─────────────────────────────────────────────────────────────────────────────
# Device Token
# ─────────────────────────────────────────────────────────────────────────────

Platform = Literal["android", "ios", "web"]


class DeviceRegisterRequest(BaseModel):
    """POST /devices/register 請求。"""
    fcm_token: str = Field(
        ...,
        min_length=10,
        description="Android/iOS/Web FCM registration token",
    )
    user_id: str | None = Field(
        None,
        description="（選填）已登入使用者的 user_id。未登入裝置可不傳，仍會收到每日祝福。",
    )
    platform: Platform = Field(
        "android",
        description="裝置平台：android / ios / web",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "fcm_token": "fCm_ToKeN_ExAmPlE_123456789",
                "user_id": "optional-uuid",
                "platform": "android",
            }
        }
    }


class DeviceRegisterResponse(BaseModel):
    """POST /devices/register 回應。"""
    success: bool = True
    device_id: str = Field(..., description="系統內部的 device_tokens.id（UUID）")
    created: bool = Field(..., description="True=新建；False=已存在（token 重新啟用）")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "device_id": "uuid-of-device-token",
                "created": True,
            }
        }
    }


class DeviceDeactivateRequest(BaseModel):
    """POST /devices/deactivate 請求。"""
    fcm_token: str = Field(..., min_length=10, description="要停用的 FCM token")

    model_config = {
        "json_schema_extra": {
            "example": {"fcm_token": "fCm_ToKeN_ExAmPlE_123456789"}
        }
    }


class DeviceDeactivateResponse(BaseModel):
    """POST /devices/deactivate 回應。"""
    success: bool = True
    deactivated: bool = Field(
        ...,
        description="True=成功停用；False=找不到該 token（視為成功，冪等）",
    )

    model_config = {
        "json_schema_extra": {
            "example": {"success": True, "deactivated": True}
        }
    }


# ─────────────────────────────────────────────────────────────────────────────
# Daily Blessing
# ─────────────────────────────────────────────────────────────────────────────

class DailyBlessingResponse(BaseModel):
    """GET /daily-blessings/today 回應。"""
    success: bool = True
    blessing_id: str = Field(..., description="祝福 ID（可用於 App 跳轉至祝福頁）")
    blessing_date: date = Field(..., description="祝福日期（YYYY-MM-DD）")
    title: str = Field(..., description="通知標題")
    body: str = Field(..., description="祝福內容")
    image_url: str | None = Field(None, description="祝福圖片 URL（選填）")
    blessing_type: str = Field("morning", description="祝福類型：morning / general")
    is_default: bool = Field(
        False,
        description="True=本日無 DB 記錄，使用內建預設祝福",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "blessing_id": "uuid-or-default-2024-03-15",
                "blessing_date": "2024-03-15",
                "title": "早安，平安是福 ☀️",
                "body": "今天也是美好的一天，願您身體健康、平安如意。",
                "image_url": None,
                "blessing_type": "morning",
                "is_default": False,
            }
        }
    }
