"""
FCM Service — Firebase Cloud Messaging 推播整合
================================================
使用 Firebase Admin SDK 發送每日安心祝福通知。

初始化方式：
  1. 從 .env 設定 FCM_SERVICE_ACCOUNT_PATH 指向 service account JSON 檔案路徑
  2. 或設定 GOOGLE_APPLICATION_CREDENTIALS 環境變數（Firebase 標準方式）

發送流程：
  - 使用 send_each_for_multicast 批次發送（最多 500 tokens/batch）
  - FCM 回傳 INVALID_ARGUMENT / UNREGISTERED 時自動標記 token 為 inactive
  - 回傳 FcmSendResult 供 scheduler 記錄 notification_logs
"""
from __future__ import annotations

import logging
import os
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

_fcm_app: Any = None  # firebase_admin.App instance


def _init_fcm_app() -> Any:
    """懶初始化 Firebase Admin App（只初始化一次）。"""
    global _fcm_app
    if _fcm_app is not None:
        return _fcm_app

    try:
        import firebase_admin  # type: ignore[import]
        from firebase_admin import credentials  # type: ignore[import]
    except ImportError as exc:
        raise RuntimeError(
            "firebase-admin 尚未安裝。請執行：pip install firebase-admin"
        ) from exc

    # 避免重複初始化（多次 import 或 reload 時）
    if firebase_admin._DEFAULT_APP_NAME in firebase_admin._apps:
        _fcm_app = firebase_admin.get_app()
        return _fcm_app

    # 優先使用 FCM_SERVICE_ACCOUNT_PATH
    from app.core.config import get_settings
    sa_path = get_settings().FCM_SERVICE_ACCOUNT_PATH.strip()

    if sa_path and os.path.isfile(sa_path):
        cred = credentials.Certificate(sa_path)
        logger.info("Initializing Firebase Admin SDK from: %s", sa_path)
    else:
        # fallback: GOOGLE_APPLICATION_CREDENTIALS 環境變數
        gac = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS", "")
        if gac and os.path.isfile(gac):
            cred = credentials.ApplicationDefault()
            logger.info("Initializing Firebase Admin SDK via GOOGLE_APPLICATION_CREDENTIALS")
        else:
            raise RuntimeError(
                "找不到 Firebase service account 金鑰。\n"
                "請在 .env 設定：FCM_SERVICE_ACCOUNT_PATH=data/firebase-service-account.json\n"
                "或設定環境變數 GOOGLE_APPLICATION_CREDENTIALS"
            )

    _fcm_app = firebase_admin.initialize_app(cred)
    return _fcm_app


# ── 結果資料類別 ──────────────────────────────────────────────────────────────

@dataclass
class TokenSendResult:
    """單一 token 的發送結果。"""
    token: str
    success: bool
    message_id: str | None = None
    error_code: str | None = None
    is_invalid_token: bool = False


@dataclass
class FcmSendResult:
    """整批發送結果彙總。"""
    total: int = 0
    success_count: int = 0
    failure_count: int = 0
    invalid_tokens: list[str] = field(default_factory=list)
    results: list[TokenSendResult] = field(default_factory=list)


# ── 無效 token 判斷 ───────────────────────────────────────────────────────────

_INVALID_TOKEN_CODES = {
    "registration-token-not-registered",
    "invalid-registration-token",
    "UNREGISTERED",
    "INVALID_ARGUMENT",
}


def _is_invalid_token_error(error: Any) -> bool:
    """判斷 FCM 錯誤是否為 token 失效。"""
    try:
        from firebase_admin.exceptions import InvalidArgumentError  # type: ignore[import]
        from firebase_admin.messaging import UnregisteredError  # type: ignore[import]
        if isinstance(error, (UnregisteredError, InvalidArgumentError)):
            return True
    except ImportError:
        pass
    code = getattr(error, "code", "") or ""
    return str(code).upper() in {c.upper() for c in _INVALID_TOKEN_CODES}


# ── 主要發送函式 ──────────────────────────────────────────────────────────────

_FCM_BATCH_SIZE = 500  # FCM multicast 上限


def send_daily_blessing(
    tokens: list[str],
    blessing_id: str,
    title: str,
    body: str,
    image_url: str | None = None,
) -> FcmSendResult:
    """
    批次發送每日安心祝福通知。

    Parameters
    ----------
    tokens      : 有效的 FCM registration tokens 清單
    blessing_id : DailyBlessing.id，放入 data payload 讓 App 跳轉
    title       : 通知標題
    body        : 通知內容
    image_url   : 通知圖片 URL（選填）

    Returns
    -------
    FcmSendResult
    """
    if not tokens:
        return FcmSendResult()

    try:
        _init_fcm_app()
        from firebase_admin import messaging  # type: ignore[import]
    except RuntimeError as exc:
        logger.error("FCM 初始化失敗，跳過推播發送：%s", exc)
        return FcmSendResult(
            total=len(tokens),
            failure_count=len(tokens),
        )

    aggregate = FcmSendResult(total=len(tokens))

    # 分批發送（每批最多 500）
    for i in range(0, len(tokens), _FCM_BATCH_SIZE):
        batch_tokens = tokens[i : i + _FCM_BATCH_SIZE]

        notification = messaging.Notification(title=title, body=body, image=image_url)
        data_payload = {
            "type": "daily_blessing",
            "blessing_id": blessing_id,
            "target_page": "blessing",
        }

        multicast_msg = messaging.MulticastMessage(
            tokens=batch_tokens,
            notification=notification,
            data=data_payload,
            android=messaging.AndroidConfig(priority="normal"),
        )

        try:
            batch_response = messaging.send_each_for_multicast(multicast_msg)
        except Exception as exc:
            logger.error("FCM send_each_for_multicast 批次失敗：%s", exc)
            aggregate.failure_count += len(batch_tokens)
            for t in batch_tokens:
                aggregate.results.append(TokenSendResult(token=t, success=False, error_code=str(exc)))
            continue

        for idx, resp in enumerate(batch_response.responses):
            token = batch_tokens[idx]
            if resp.success:
                aggregate.success_count += 1
                aggregate.results.append(
                    TokenSendResult(token=token, success=True, message_id=resp.message_id)
                )
            else:
                aggregate.failure_count += 1
                err = resp.exception
                invalid = _is_invalid_token_error(err)
                if invalid:
                    aggregate.invalid_tokens.append(token)
                aggregate.results.append(
                    TokenSendResult(
                        token=token,
                        success=False,
                        error_code=str(getattr(err, "code", err)),
                        is_invalid_token=invalid,
                    )
                )

    logger.info(
        "FCM 發送完成：total=%d success=%d failure=%d invalid_tokens=%d",
        aggregate.total,
        aggregate.success_count,
        aggregate.failure_count,
        len(aggregate.invalid_tokens),
    )
    return aggregate
