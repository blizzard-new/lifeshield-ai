"""
Family Contact API Router
=========================
管理家人聯絡人的端點（Android App + Web 共用）。

端點：
  POST /family/contacts                              — 新增家人聯絡人
  GET  /family/contacts?elder_user_id={id}           — 查詢某長輩的家人清單
  DELETE /family/contacts/{contact_id}               — 刪除聯絡人（TODO）

高風險通知邏輯（預留）：
  is_primary=True 的聯絡人會在高風險分析後優先收到通知。
  目前通知為 stub，詳見 app/services/notification.py。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import FamilyContact, User
from app.schemas.user import (
    FamilyContactCreateRequest,
    FamilyContactListResponse,
    FamilyContactResponse,
)

router = APIRouter(prefix="/family", tags=["family"])


@router.post(
    "/contacts",
    response_model=FamilyContactResponse,
    status_code=201,
    summary="新增家人聯絡人",
    description="""
為長輩使用者新增一位家人聯絡人。

- `elder_user_id` 須為已存在的 user_id（user_mode 建議為 `elder`）
- `is_primary=true` 代表主要聯絡人，高風險時優先通知
- 同一長輩可新增多位家人
""",
)
def create_family_contact(
    payload: FamilyContactCreateRequest,
    db: Session = Depends(get_db),
) -> FamilyContactResponse:
    # 確認 elder user 存在
    elder = db.get(User, payload.elder_user_id)
    if not elder:
        raise HTTPException(
            status_code=404,
            detail={
                "success": False,
                "error": "elder_user_not_found",
                "detail": f"找不到 elder_user_id={payload.elder_user_id!r}，請先呼叫 /users/register 建立使用者",
            },
        )

    contact = FamilyContact(
        elder_user_id=payload.elder_user_id,
        family_name=payload.family_name,
        relationship_label=payload.relationship_label,
        contact_phone=payload.contact_phone,
        contact_email=payload.contact_email,
        is_primary=payload.is_primary,
    )
    db.add(contact)
    db.commit()
    db.refresh(contact)
    return FamilyContactResponse.model_validate(contact)


@router.get(
    "/contacts",
    response_model=FamilyContactListResponse,
    summary="查詢家人清單",
    description="""
查詢某位長輩的所有家人聯絡人清單。

- `elder_user_id`（query param）為必填
- 前端可依 `is_primary` 排列顯示順序
- `total` 欄位可用於顯示「已加入 N 位家人」
""",
)
def list_family_contacts(
    elder_user_id: str = Query(..., description="長輩的 user_id"),
    db: Session = Depends(get_db),
) -> FamilyContactListResponse:
    # 確認 user 存在
    elder = db.get(User, elder_user_id)
    if not elder:
        raise HTTPException(
            status_code=404,
            detail={
                "success": False,
                "error": "elder_user_not_found",
                "detail": f"找不到 user_id={elder_user_id!r}",
            },
        )

    contacts = (
        db.query(FamilyContact)
        .filter(FamilyContact.elder_user_id == elder_user_id)
        .order_by(FamilyContact.is_primary.desc(), FamilyContact.created_at)
        .all()
    )
    return FamilyContactListResponse(
        success=True,
        elder_user_id=elder_user_id,
        contacts=[FamilyContactResponse.model_validate(c) for c in contacts],
        total=len(contacts),
    )


# TODO: DELETE /family/contacts/{contact_id}
# @router.delete("/contacts/{contact_id}", ...)
# def delete_family_contact(contact_id: str, db: Session = Depends(get_db)):
#     ...
