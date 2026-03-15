"""
User API Router
===============
管理使用者帳號的端點（Android App + Web 共用）。

端點：
  POST  /users/register       — 建立新使用者（選擇 user_mode）
  GET   /users/{user_id}      — 取得使用者資料
  PATCH /users/{user_id}      — 更新 user_mode 或其他資料

驗證（TODO）：
  目前無 JWT / OAuth 驗證。user_id 由前端直接傳入。
  正式上線前請加入：
    1. JWT token（使用 python-jose 或 authlib）
    2. 從 token 取得 user_id，不讓前端自行指定
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import User
from app.schemas.user import UserRegisterRequest, UserResponse, UserUpdateRequest

router = APIRouter(prefix="/users", tags=["users"])


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=201,
    summary="使用者註冊",
    description="""
建立新使用者帳號，並選擇使用模式。

**user_mode**
- `elder` — 長輩關懷模式（被保護者，可被家人監看高風險通知）
- `young` — 個人防詐模式（一般使用者）

**subscription_tier**
- 預設為 `free`，前端可依 `can_use_family_feature` 欄位決定是否顯示升級入口

回傳的 `user_id` 請前端儲存，後續呼叫 /analyze/text 等 API 時帶入。
""",
)
def register_user(
    payload: UserRegisterRequest,
    db: Session = Depends(get_db),
) -> UserResponse:
    user = User(
        user_mode=payload.user_mode,
        subscription_tier="free",
        display_name=payload.display_name,
        contact_phone=payload.contact_phone,
        contact_email=payload.contact_email,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return UserResponse.from_orm_with_flags(user)


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="取得使用者資料",
    description="以 user_id 查詢使用者帳號資料，包含 user_mode 與 subscription_tier。",
)
def get_user(
    user_id: str,
    db: Session = Depends(get_db),
) -> UserResponse:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=404,
            detail={"success": False, "error": "user_not_found", "detail": f"找不到 user_id={user_id!r}"},
        )
    return UserResponse.from_orm_with_flags(user)


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    summary="更新使用者資料",
    description="更新 user_mode 或顯示名稱、聯絡資料。只傳入想更新的欄位即可（PATCH 語意）。",
)
def update_user(
    user_id: str,
    payload: UserUpdateRequest,
    db: Session = Depends(get_db),
) -> UserResponse:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(
            status_code=404,
            detail={"success": False, "error": "user_not_found", "detail": f"找不到 user_id={user_id!r}"},
        )
    update_data = payload.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(user, field, value)
    db.commit()
    db.refresh(user)
    return UserResponse.from_orm_with_flags(user)
