"""
Database engine & session factory.

預設使用 SQLite（開發期零設定）。
正式部署時在 .env 設定 DATABASE_URL=postgresql://... 即可切換。

使用方式（FastAPI Dependency Injection）：
    from app.db.database import get_db
    from sqlalchemy.orm import Session

    def my_endpoint(db: Session = Depends(get_db)):
        ...
"""
from __future__ import annotations

from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker


class Base(DeclarativeBase):
    """所有 ORM model 的共用 Base。"""


@lru_cache(maxsize=1)
def _engine():
    from app.core.config import get_settings

    url = get_settings().resolved_database_url
    # SQLite 在多執行緒下需要 check_same_thread=False
    kwargs = {"check_same_thread": False} if url.startswith("sqlite") else {}
    return create_engine(url, connect_args=kwargs)


@lru_cache(maxsize=1)
def _session_factory() -> sessionmaker:
    return sessionmaker(bind=_engine(), autocommit=False, autoflush=False)


def create_all_tables() -> None:
    """
    在應用程式啟動時呼叫，建立所有尚不存在的資料表。
    同時補齊 SQLite 既有資料表缺少的新欄位（`create_all` 不會 ALTER 已存在的表）。
    """
    import logging
    _log = logging.getLogger(__name__)

    # 先 import models 以確保 ORM class 已向 Base 註冊
    import app.db.models  # noqa: F401

    Base.metadata.create_all(bind=_engine())

    # ── SQLite 向後相容：補齊新增欄位 ────────────────────────────────────────
    # 每次新增 ORM 欄位時，在此加入對應的 ALTER TABLE（冪等：欄位已存在時忽略錯誤）
    _sqlite_add_missing_columns()
    _log.info("Database tables and columns ensured")


def _sqlite_add_missing_columns() -> None:
    """
    對 SQLite 既有資料表補齊新欄位。
    SQLAlchemy create_all 只建立不存在的表，不會 ALTER 已有表 → 需手動補。
    每個 ALTER TABLE 都包在 try/except 中，欄位已存在時忽略（冪等）。
    """
    from sqlalchemy import text

    _migrations = [
        # (說明, SQL)
        (
            "users.daily_blessing_enabled",
            "ALTER TABLE users ADD COLUMN daily_blessing_enabled BOOLEAN NOT NULL DEFAULT 1",
        ),
    ]

    with _engine().connect() as conn:
        for description, sql in _migrations:
            try:
                conn.execute(text(sql))
                conn.commit()
                import logging
                logging.getLogger(__name__).info("Migration applied: %s", description)
            except Exception:
                # 欄位已存在（OperationalError: duplicate column name）→ 正常忽略
                pass


def get_db():
    """FastAPI Dependency：提供 SQLAlchemy Session，使用完畢自動關閉。"""
    db: Session = _session_factory()()
    try:
        yield db
    finally:
        db.close()
