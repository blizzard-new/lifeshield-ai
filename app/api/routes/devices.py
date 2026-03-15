"""
Device Token Router
====================
管理 FCM 裝置推播 token。

端點：
  POST /devices/register    — 註冊或更新 FCM token
  POST /devices/deactivate  — 停用 FCM token（App 登出或使用者關閉推播時呼叫）
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import DeviceToken, User
from app.schemas.blessing import (
    DeviceDeactivateRequest,
    DeviceDeactivateResponse,
    DeviceRegisterRequest,
    DeviceRegisterResponse,
)

router = APIRouter(prefix="/devices", tags=["devices"])


@router.post(
    "/register",
    response_model=DeviceRegisterResponse,
    status_code=200,
    summary="註冊 FCM 推播 Token",
    description="""
Android App 啟動時呼叫，將 FCM registration token 儲存至後端，以便每日安心祝福推播。

- 同一 token 重複註冊時更新 `user_id` 並將 `is_active` 重設為 `True`（冪等）
- `user_id` 選填；未登入裝置亦可接收每日祝福（`daily_blessing_enabled` 預設開啟）
- `platform` 請傳 `android` / `ios` / `web`

**何時呼叫**
- App 啟動並取得 FirebaseMessaging.token 後立即呼叫
- FCM token refresh（`onTokenRefresh` callback）時重新呼叫
""",
)
def register_device(
    payload: DeviceRegisterRequest,
    db: Session = Depends(get_db),
) -> DeviceRegisterResponse:
    # 確認 user_id 存在（若有傳入）
    if payload.user_id:
        user = db.get(User, payload.user_id)
        if not user:
            raise HTTPException(
                status_code=404,
                detail={
                    "success": False,
                    "error": "user_not_found",
                    "detail": f"找不到 user_id={payload.user_id!r}，請先呼叫 /users/register",
                },
            )

    existing = db.query(DeviceToken).filter(
        DeviceToken.fcm_token == payload.fcm_token
    ).first()

    if existing:
        # 更新既有記錄（token 重新啟用 / user 綁定更新）
        existing.user_id = payload.user_id
        existing.platform = payload.platform
        existing.is_active = True
        db.commit()
        return DeviceRegisterResponse(
            success=True,
            device_id=existing.id,
            created=False,
        )

    # 新建
    device = DeviceToken(
        user_id=payload.user_id,
        fcm_token=payload.fcm_token,
        platform=payload.platform,
        is_active=True,
    )
    db.add(device)
    db.commit()
    db.refresh(device)
    return DeviceRegisterResponse(
        success=True,
        device_id=device.id,
        created=True,
    )


@router.post(
    "/deactivate",
    response_model=DeviceDeactivateResponse,
    summary="停用 FCM 推播 Token",
    description="""
使用者登出或關閉推播通知時呼叫。將對應的 FCM token 標記為 `inactive`，後續排程不再發送。

操作為冪等：找不到 token 時回傳 `deactivated=false`，不報錯。
""",
)
def deactivate_device(
    payload: DeviceDeactivateRequest,
    db: Session = Depends(get_db),
) -> DeviceDeactivateResponse:
    device = db.query(DeviceToken).filter(
        DeviceToken.fcm_token == payload.fcm_token
    ).first()

    if not device:
        return DeviceDeactivateResponse(success=True, deactivated=False)

    device.is_active = False
    db.commit()
    return DeviceDeactivateResponse(success=True, deactivated=True)
