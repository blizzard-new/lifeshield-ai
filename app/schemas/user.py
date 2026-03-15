"""
User & Family Contact Pydantic Schemas
=======================================
供 /users/* 與 /family/contacts 端點使用。
Android App 與 Web 前端共用。
"""
from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

UserMode         = Literal["elder", "young"]
SubscriptionTier = Literal["free", "premium", "family"]


# ─────────────────────────────────────────────────────────────────────────────
# User
# ─────────────────────────────────────────────────────────────────────────────

class UserRegisterRequest(BaseModel):
    """POST /users/register 請求。"""
    user_mode: UserMode = Field("young", description="使用模式：elder（長輩）/ young（個人）")
    display_name: str | None = Field(None, max_length=100, description="顯示名稱（選填）")
    contact_phone: str | None = Field(None, max_length=30,  description="手機號碼（選填）")
    contact_email: str | None = Field(None, max_length=200, description="Email（選填）")

    model_config = {
        "json_schema_extra": {
            "example": {
                "user_mode": "elder",
                "display_name": "王阿嬤",
                "contact_phone": "0912345678",
                "contact_email": "grandma@example.com",
            }
        }
    }


class UserUpdateRequest(BaseModel):
    """PATCH /users/{user_id} 請求（所有欄位選填）。"""
    user_mode: UserMode | None = Field(None, description="更新使用模式")
    display_name: str | None = Field(None, max_length=100)
    contact_phone: str | None = Field(None, max_length=30)
    contact_email: str | None = Field(None, max_length=200)


class UserResponse(BaseModel):
    """使用者資料回應（所有端點共用）。"""
    success: bool = True
    user_id: str             = Field(..., description="系統產生的 UUID")
    user_mode: UserMode      = Field(..., description="使用模式")
    subscription_tier: SubscriptionTier = Field(..., description="訂閱方案：free / premium / family")
    display_name: str | None
    contact_phone: str | None
    contact_email: str | None
    created_at: datetime
    updated_at: datetime

    # 訂閱功能預留欄位（前端可依此決定是否顯示升級入口）
    can_use_family_feature: bool = Field(
        False,
        description="是否可使用家庭功能（subscription_tier == family 或 premium）",
    )

    model_config = {"from_attributes": True}

    @classmethod
    def from_orm_with_flags(cls, user: object) -> "UserResponse":
        tier = getattr(user, "subscription_tier", "free")
        return cls(
            success=True,
            user_id=getattr(user, "id", ""),
            user_mode=getattr(user, "user_mode", "young"),
            subscription_tier=tier,
            display_name=getattr(user, "display_name", None),
            contact_phone=getattr(user, "contact_phone", None),
            contact_email=getattr(user, "contact_email", None),
            created_at=getattr(user, "created_at"),
            updated_at=getattr(user, "updated_at"),
            can_use_family_feature=(tier in {"premium", "family"}),
        )


# ─────────────────────────────────────────────────────────────────────────────
# FamilyContact
# ─────────────────────────────────────────────────────────────────────────────

class FamilyContactCreateRequest(BaseModel):
    """POST /family/contacts 請求。"""
    elder_user_id: str  = Field(..., description="長輩的 user_id（由前端傳入，待 auth 後可改由 token 取得）")
    family_name: str    = Field(..., min_length=1, max_length=100, description="家人姓名")
    relationship_label: str | None = Field(None, max_length=50, description="與長輩的關係（子女 / 配偶 / 朋友 / 其他）")
    contact_phone: str | None = Field(None, max_length=30,  description="聯絡電話")
    contact_email: str | None = Field(None, max_length=200, description="聯絡 Email")
    is_primary: bool    = Field(False, description="是否為主要聯絡人（高風險時優先通知）")

    model_config = {
        "json_schema_extra": {
            "example": {
                "elder_user_id": "uuid-of-elder",
                "family_name": "王小明",
                "relationship_label": "子女",
                "contact_phone": "0922222222",
                "contact_email": "son@example.com",
                "is_primary": True,
            }
        }
    }


class FamilyContactResponse(BaseModel):
    """家人聯絡人回應。"""
    success: bool = True
    id: str
    elder_user_id: str
    family_name: str
    relationship_label: str | None
    contact_phone: str | None
    contact_email: str | None
    is_primary: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class FamilyContactListResponse(BaseModel):
    """GET /family/contacts 回應。"""
    success: bool = True
    elder_user_id: str
    contacts: list[FamilyContactResponse]
    total: int
