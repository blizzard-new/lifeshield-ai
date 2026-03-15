"""
Blessing Scheduler — 每日安心祝福推播排程
==========================================
使用 APScheduler BackgroundScheduler，每天早上 8:00（Asia/Taipei）
自動找出今日祝福內容並發送 FCM 推播給所有啟用此功能的使用者。

排程啟動：
  在 app/main.py 的 lifespan hook 中呼叫 start_blessing_scheduler()

Job 流程：
  1. 取得今日 DailyBlessing（DB 無資料時使用內建預設祝福）
  2. 查詢所有 daily_blessing_enabled=True 且有 active token 的使用者裝置
  3. 批次發送 FCM（由 fcm_service.send_daily_blessing 處理）
  4. 寫入 NotificationLog（sent / failed / invalid_token）
  5. 將 FCM 回傳 invalid 的 token 標記為 is_active=False
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timezone

logger = logging.getLogger(__name__)

# ── 內建預設祝福庫（當 DB 無當日資料時使用）────────────────────────────────
_DEFAULT_BLESSINGS = [
    ("早安，平安是福 ☀️", "今天也是美好的一天，願您身體健康、平安如意。"),
    ("早安，微笑迎接每一天 😊", "好心情帶來好運氣，今天一定會順心如意！"),
    ("早安，珍惜當下 🌸", "生活中的小確幸，值得好好品味。願您今天開心快樂。"),
    ("早安，健康最重要 💪", "記得多喝水、適時休息，身體是最寶貴的財富。"),
    ("早安，感恩每一天 🙏", "感謝身邊關心您的人，願幸福一直伴隨您左右。"),
    ("早安，今天也要加油 🌟", "每一天都是新的開始，昨天的不順今天重新來過！"),
    ("早安，家人最溫暖 ❤️", "有家人陪伴的日子，是最幸福的時光。"),
]


def _get_default_blessing_for_today() -> tuple[str, str]:
    """根據今日日期選取預設祝福（保持同一天相同內容）。"""
    idx = date.today().timetuple().tm_yday % len(_DEFAULT_BLESSINGS)
    return _DEFAULT_BLESSINGS[idx]


# ── 排程 Job 主函式 ──────────────────────────────────────────────────────────

def _send_daily_blessing_job() -> None:
    """
    排程 Job：發送每日安心祝福。
    在背景執行緒中執行，使用同步 SQLAlchemy session。

    手動觸發方式：
        from app.services.blessing_scheduler import _send_daily_blessing_job
        _send_daily_blessing_job()
    """
    # ── logging 防呆：手動執行時 root logger 可能無 handler，確保輸出可見 ──────
    if not logging.root.handlers:
        logging.basicConfig(
            level=logging.INFO,
            format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        )

    logger.info("=" * 60)
    logger.info("[BLESSING JOB] 排程 Job 開始執行")
    logger.info("[BLESSING JOB] 執行時間（UTC）：%s", datetime.now(timezone.utc).isoformat())

    # 延遲 import，避免模組載入時觸發 DB 連線
    from app.db.database import _session_factory
    from app.db.models import DailyBlessing, DeviceToken, NotificationLog, User
    from app.services.fcm_service import send_daily_blessing

    db = _session_factory()()
    try:
        today = date.today()
        logger.info("[BLESSING JOB] 查詢日期：%s", today.isoformat())

        # ── Step 1：取得今日祝福 ─────────────────────────────────────────────
        logger.info("[BLESSING JOB] Step 1 — 查詢 daily_blessings 表...")
        blessing = db.query(DailyBlessing).filter(
            DailyBlessing.blessing_date == today
        ).first()

        if blessing:
            blessing_id = blessing.id
            title = blessing.title
            body = blessing.body
            image_url = blessing.image_url
            logger.info(
                "[BLESSING JOB] Step 1 ✅ 找到今日祝福：id=%s title=%r",
                blessing_id, title,
            )
        else:
            default_title, default_body = _get_default_blessing_for_today()
            blessing_id = f"default-{today.isoformat()}"
            title = default_title
            body = default_body
            image_url = None
            logger.warning(
                "[BLESSING JOB] Step 1 ⚠️  DB 無今日祝福（%s），使用預設：%r",
                today.isoformat(), title,
            )

        # ── Step 2：查詢有效裝置 Token ───────────────────────────────────────
        logger.info("[BLESSING JOB] Step 2 — 查詢啟用每日祝福的有效裝置 token...")

        try:
            # 標準查詢：含 daily_blessing_enabled 過濾
            active_tokens_with_info = (
                db.query(DeviceToken)
                .outerjoin(User, DeviceToken.user_id == User.id)
                .filter(
                    DeviceToken.is_active == True,
                    # user_id=NULL（未登入裝置）或 user 有啟用每日祝福
                    (DeviceToken.user_id == None) | (User.daily_blessing_enabled == True),
                )
                .all()
            )
            logger.info(
                "[BLESSING JOB] Step 2 ✅ 標準查詢完成，找到 %d 個有效 token",
                len(active_tokens_with_info),
            )

        except Exception as query_exc:
            # 最常見原因：users 表缺少 daily_blessing_enabled 欄位
            # （SQLite create_all 不會 ALTER 既有表）
            logger.warning(
                "[BLESSING JOB] Step 2 ⚠️  標準查詢失敗（錯誤：%s）\n"
                "  可能原因：users 表缺少 daily_blessing_enabled 欄位\n"
                "  修復方式：執行以下 SQL 後重啟\n"
                "  ALTER TABLE users ADD COLUMN daily_blessing_enabled BOOLEAN NOT NULL DEFAULT 1;\n"
                "  現在改用 fallback 查詢（不篩選 daily_blessing_enabled）...",
                query_exc,
            )
            db.rollback()  # 清除失敗查詢的 transaction 狀態
            # Fallback：只過濾 is_active，不篩選 daily_blessing_enabled
            active_tokens_with_info = (
                db.query(DeviceToken)
                .filter(DeviceToken.is_active == True)
                .all()
            )
            logger.info(
                "[BLESSING JOB] Step 2 ✅ Fallback 查詢完成，找到 %d 個有效 token",
                len(active_tokens_with_info),
            )

        if not active_tokens_with_info:
            logger.warning(
                "[BLESSING JOB] Step 2 ⚠️  無有效裝置 token，提前結束。\n"
                "  請確認：device_tokens 表有 is_active=1 的記錄，且已呼叫 POST /devices/register",
            )
            return

        token_list = [dt.fcm_token for dt in active_tokens_with_info]
        token_id_map = {dt.fcm_token: dt.id for dt in active_tokens_with_info}
        token_user_map = {dt.fcm_token: dt.user_id for dt in active_tokens_with_info}

        logger.info(
            "[BLESSING JOB] Step 2 ✅ 準備發送給 %d 個裝置：",
            len(token_list),
        )
        for i, dt in enumerate(active_tokens_with_info):
            logger.info(
                "[BLESSING JOB]   [%d] device_id=%s platform=%s user_id=%s token=...%s",
                i, dt.id, dt.platform, dt.user_id or "anonymous", dt.fcm_token[-20:],
            )

        # ── Step 3：發送 FCM ─────────────────────────────────────────────────
        logger.info(
            "[BLESSING JOB] Step 3 — 開始呼叫 Firebase Admin SDK，共 %d 個 token...",
            len(token_list),
        )
        fcm_result = send_daily_blessing(
            tokens=token_list,
            blessing_id=blessing_id,
            title=title,
            body=body,
            image_url=image_url,
        )
        logger.info(
            "[BLESSING JOB] Step 3 ✅ FCM 發送完成：total=%d sent=%d failed=%d invalid=%d",
            fcm_result.total,
            fcm_result.success_count,
            fcm_result.failure_count,
            len(fcm_result.invalid_tokens),
        )
        for item in fcm_result.results:
            if item.success:
                logger.info(
                    "[BLESSING JOB]   ✅ sent  token=...%s message_id=%s",
                    item.token[-20:], item.message_id,
                )
            else:
                logger.warning(
                    "[BLESSING JOB]   ❌ failed token=...%s error=%s is_invalid=%s",
                    item.token[-20:], item.error_code, item.is_invalid_token,
                )

        # ── Step 4：寫入 NotificationLog ─────────────────────────────────────
        logger.info("[BLESSING JOB] Step 4 — 寫入 NotificationLog...")
        logs_inserted = 0
        for item in fcm_result.results:
            status = "sent" if item.success else (
                "invalid_token" if item.is_invalid_token else "failed"
            )
            if blessing:
                # DB 有今日祝福 → FK 合法，正常寫入
                log_entry = NotificationLog(
                    blessing_id=blessing_id,
                    device_token_id=token_id_map.get(item.token),
                    user_id=token_user_map.get(item.token),
                    status=status,
                    fcm_message_id=item.message_id,
                    error_message=item.error_code if not item.success else None,
                )
                db.add(log_entry)
                logs_inserted += 1
            else:
                # 使用預設祝福（blessing_id 是虛擬字串，FK 不存在）→ 跳過寫入
                logger.info(
                    "[BLESSING JOB]   ℹ️  使用預設祝福，跳過 NotificationLog（無 FK）token=...%s",
                    item.token[-20:],
                )

        logger.info(
            "[BLESSING JOB] Step 4 ✅ 準備寫入 %d 筆 NotificationLog", logs_inserted,
        )

        # ── Step 5：標記失效 token ───────────────────────────────────────────
        if fcm_result.invalid_tokens:
            logger.warning(
                "[BLESSING JOB] Step 5 ⚠️  標記 %d 個失效 token 為 inactive",
                len(fcm_result.invalid_tokens),
            )
            db.query(DeviceToken).filter(
                DeviceToken.fcm_token.in_(fcm_result.invalid_tokens)
            ).update({"is_active": False}, synchronize_session=False)
        else:
            logger.info("[BLESSING JOB] Step 5 ✅ 無失效 token，跳過標記")

        db.commit()
        logger.info(
            "[BLESSING JOB] Step 4 ✅ DB commit 完成，NotificationLog 已寫入 %d 筆",
            logs_inserted,
        )
        logger.info(
            "[BLESSING JOB] === Job 完成：sent=%d / failed=%d / invalid=%d / logs_written=%d ===",
            fcm_result.success_count,
            fcm_result.failure_count,
            len(fcm_result.invalid_tokens),
            logs_inserted,
        )
        logger.info("=" * 60)

    except Exception as exc:
        logger.exception("[BLESSING JOB] ❌ Job 發生未預期例外（完整 traceback 如上）：%s", exc)
        db.rollback()
    finally:
        db.close()
        logger.info("[BLESSING JOB] DB session 已關閉")


# ── Scheduler 啟動 / 關閉 ────────────────────────────────────────────────────

_scheduler = None


def start_blessing_scheduler(send_hour: int = 8) -> None:
    """
    啟動每日安心祝福排程。

    Parameters
    ----------
    send_hour : int
        每天發送時間（小時，Asia/Taipei，預設 8 = 早上 8:00）
    """
    global _scheduler
    try:
        from apscheduler.schedulers.background import BackgroundScheduler  # type: ignore[import]
        from apscheduler.triggers.cron import CronTrigger  # type: ignore[import]
    except ImportError as exc:
        logger.warning(
            "apscheduler 尚未安裝，每日推播排程無法啟動。\n"
            "請執行：pip install apscheduler\n原因：%s", exc
        )
        return

    # 使用 pytz 物件而非字串，避免 Windows 上 zoneinfo 找不到 IANA 資料庫
    # （Windows 沒有內建 IANA tzdata；直接傳字串會觸發 ZoneInfoNotFoundError）
    try:
        import pytz  # type: ignore[import]
        tz = pytz.timezone("Asia/Taipei")
    except ImportError:
        logger.error(
            "pytz 未安裝，無法解析 Asia/Taipei 時區，排程啟動失敗。\n"
            "請執行：pip install pytz"
        )
        return
    except Exception as exc:
        logger.error("解析 Asia/Taipei 時區失敗：%s", exc)
        return

    if _scheduler is not None and _scheduler.running:
        logger.info("排程已在執行中，跳過重複啟動")
        return

    _scheduler = BackgroundScheduler(timezone=tz)
    _scheduler.add_job(
        _send_daily_blessing_job,
        trigger=CronTrigger(hour=send_hour, minute=0, timezone=tz),
        id="daily_blessing",
        replace_existing=True,
        misfire_grace_time=300,  # 允許 5 分鐘延遲補發
    )
    _scheduler.start()
    logger.info("每日安心祝福排程已啟動（每天 %02d:00 Asia/Taipei）", send_hour)


def stop_blessing_scheduler() -> None:
    """關閉排程（FastAPI shutdown 時呼叫）。"""
    global _scheduler
    if _scheduler is not None and _scheduler.running:
        _scheduler.shutdown(wait=False)
        logger.info("每日安心祝福排程已關閉")
