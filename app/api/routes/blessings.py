"""
Daily Blessings Router
=======================
每日安心祝福內容查詢。

端點：
  GET /daily-blessings/today — 取得今日祝福（DB 無資料時回傳內建預設）
"""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.db.database import get_db
from app.db.models import DailyBlessing
from app.schemas.blessing import DailyBlessingResponse
from app.services.blessing_scheduler import _DEFAULT_BLESSINGS, _get_default_blessing_for_today

router = APIRouter(prefix="/daily-blessings", tags=["daily-blessings"])


@router.get(
    "/today",
    response_model=DailyBlessingResponse,
    summary="取得今日每日安心祝福",
    description="""
回傳今日的每日安心祝福內容。

- 若後台已建立今日的 `DailyBlessing` 記錄，回傳該內容
- 若無記錄，回傳內建預設祝福（`is_default=true`）
- Android App 點擊通知後可呼叫此端點取得完整祝福內容，並以 `target_page=blessing` 跳轉至祝福頁

**App 使用流程**
1. 收到 FCM data payload（`type=daily_blessing`, `blessing_id=xxx`）
2. 呼叫 `GET /daily-blessings/today` 取得完整內容
3. 顯示祝福頁面
""",
)
def get_today_blessing(
    db: Session = Depends(get_db),
) -> DailyBlessingResponse:
    today = date.today()

    blessing = db.query(DailyBlessing).filter(
        DailyBlessing.blessing_date == today
    ).first()

    if blessing:
        return DailyBlessingResponse(
            success=True,
            blessing_id=blessing.id,
            blessing_date=blessing.blessing_date,
            title=blessing.title,
            body=blessing.body,
            image_url=blessing.image_url,
            blessing_type=blessing.blessing_type,
            is_default=False,
        )

    # 內建預設祝福
    default_title, default_body = _get_default_blessing_for_today()
    return DailyBlessingResponse(
        success=True,
        blessing_id=f"default-{today.isoformat()}",
        blessing_date=today,
        title=default_title,
        body=default_body,
        image_url=None,
        blessing_type="morning",
        is_default=True,
    )
