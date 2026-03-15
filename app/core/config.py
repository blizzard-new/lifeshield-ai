from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "LifeShield AI"
    chroma_path: str | None = None
    chroma_collection: str | None = None
    CHROMA_PERSIST_DIR: str = ""
    CHROMA_COLLECTION_CASES: str = "lifeshield_cases"
    CHROMA_COLLECTION_USERS: str = "lifeshield_users"
    CHROMA_COLLECTION_EVIDENCE: str = "lifeshield_evidence"
    embedding_model: str | None = None
    EMBEDDING_PROVIDER: str = "sentence_transformers"
    risk_model_dir: str | None = None
    line_channel_secret: str | None = None
    line_channel_access_token: str | None = None
    GOOGLE_SAFE_BROWSING_API_KEY: str | None = None
    FEATURE_SENTINEL: bool = True
    FEATURE_OCR: bool = True
    FEATURE_CLIP: bool = True
    FEATURE_TFIDF_VARIANT: bool = True
    TFIDF_ANALYZER: str = "char_wb"
    TFIDF_NGRAM_MIN: int = 3
    TFIDF_NGRAM_MAX: int = 5
    TFIDF_THRESHOLD: float = 0.80
    URL_SCAN_TIMEOUT_SEC: int = 8
    URL_SCAN_ALLOW_DEGRADED: bool = True
    FEATURE_URL_SCAN: bool = True
    FEATURE_URL_HEURISTIC: bool = True
    FEATURE_IMAGE_SIGNAL: bool = True
    FEATURE_FACT_CHECK: bool = True
    FACT_CHECK_THRESHOLD: float = 0.4
    FEATURE_NER: bool = True
    FEATURE_WIKI_LOOKUP: bool = True
    FEATURE_COMPANY_REGISTRY: bool = True
    FEATURE_DOMAIN_INTEL: bool = True
    FEATURE_CONTEXT_BOOSTER: bool = True
    FEATURE_PROFILER: bool = True
    FEATURE_PROFILER_LLM: bool = False
    PROFILER_PATTERN_PATH: str = "data/profiler/patterns.json"
    PROFILER_RULE_PATH: str = "data/profiler/rules.json"
    PROFILER_BEHAVIOR_PATH: str = "data/profiler/behavior_state.json"
    PROFILER_BEHAVIOR_WINDOW_SEC: int = 600
    PROFILER_DECAY_WINDOW_SEC: int = 1800
    PROFILER_HOT_RELOAD: bool = True
    # ── Tracker Agent ──
    FEATURE_TRACKER: bool = True
    SERPAPI_KEY: str | None = None
    BING_KEY: str | None = None
    SPACY_MODEL: str = "zh_core_web_sm"
    MOEA_MODE: str = "api"          # "api" | "stub"
    TRACKER_WEB_RESULTS: int = 5    # max web search results per query
    COFACTS_APP_SECRET: str | None = None
    NPA165_CACHE_PATH: str = "data/165_rumor.csv"
    RETRIEVER_MODE: str = "keyword"
    FEATURE_MEMORY: bool = False
    FEATURE_MEMORY_AUTOSAVE: bool = False
    FEATURE_CALIBRATION: bool = True
    CALIBRATION_MODE: str = "sigmoid"
    CALIBRATION_TEMPERATURE: float = 1.5
    FEATURE_AUDIT_LOG: bool = True
    AUDIT_LOG_PATH: str = "data/audit/audit.jsonl"
    MEMORY_SIM_THRESHOLD: float = 0.80
    W_MEMORY: float = 0.08
    MEMORY_STORE_PATH: str = "data/memory/memory.jsonl"
    MEMORY_BACKEND: str = "chroma"
    MEMORY_TOP_K: int = 5
    MEMORY_TTL_DAYS: int = 0
    MEMORY_NEAR_DUP_THRESHOLD: float = 0.93
    MEMORY_DECAY_PER_DAY: float = 0.0
    TESSERACT_PATH: str | None = None
    tesseract_cmd: str | None = None
    tessdata_prefix: str | None = None
    OCR_ENGINE: str | None = None
    # Backward compatibility for old env var USE_PADDLE_OCR.
    use_paddle_ocr: bool | None = None
    ocr_lang: str = "chi_tra+eng"
    max_reply_text_chars: int = 900
    RATE_LIMIT_PER_MIN: int = 100
    FEATURE_REDIS_CACHE: bool = True
    REDIS_URL: str | None = None
    URL_CACHE_TTL_SEC: int = 600
    FACT_CHECK_CACHE_TTL_SEC: int = 900
    CORS_ALLOWED_ORIGINS: str = "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5173,http://127.0.0.1:5173,chrome-extension://*"
    # 設為 true 時允許所有 Origin（開發 / tunnel 測試用），正式環境請設 false
    CORS_ALLOW_ALL_ORIGINS: bool = False
    # 自訂 Origin regex；非空時覆蓋自動產生的 regex
    CORS_ALLOW_ORIGIN_REGEX: str = ""
    # 資料庫連線字串（SQLAlchemy URL）
    # 開發用 SQLite（預設）：sqlite:///./data/lifeshield.db
    # 部署 PostgreSQL 範例：postgresql://user:pass@host/dbname
    DATABASE_URL: str = "sqlite:///./data/lifeshield.db"

    # ── Firebase / FCM 設定 ───────────────────────────────────────────────────
    # Firebase service account JSON 檔案路徑（相對於 backend 根目錄）
    # 從 Firebase Console → 專案設定 → 服務帳戶 → 產生新的私密金鑰 下載
    FCM_SERVICE_ACCOUNT_PATH: str = "data/firebase-service-account.json"

    # ── 每日安心祝福排程設定 ──────────────────────────────────────────────────
    # 是否啟用每日安心祝福排程（False=不啟動 APScheduler）
    FEATURE_DAILY_BLESSING: bool = True
    # 每天發送時間（小時，Asia/Taipei，0-23，預設 8 = 早上 8:00）
    BLESSING_SEND_HOUR: int = 8

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    @property
    def resolved_chroma_path(self) -> str:
        return self.resolved_chroma_persist_dir

    @property
    def resolved_chroma_persist_dir(self) -> str:
        value = (self.CHROMA_PERSIST_DIR or "").strip()
        if value:
            return value
        return self.chroma_path or "data/chroma"

    @property
    def resolved_chroma_collection(self) -> str:
        return self.chroma_collection or "incident_memory"

    @property
    def resolved_chroma_collection_cases(self) -> str:
        value = (self.CHROMA_COLLECTION_CASES or "").strip()
        return value or "lifeshield_cases"

    @property
    def resolved_chroma_collection_users(self) -> str:
        value = (self.CHROMA_COLLECTION_USERS or "").strip()
        return value or "lifeshield_users"

    @property
    def resolved_chroma_collection_evidence(self) -> str:
        value = (self.CHROMA_COLLECTION_EVIDENCE or "").strip()
        return value or "lifeshield_evidence"

    @property
    def resolved_embedding_model(self) -> str:
        return self.embedding_model or "sentence-transformers/all-MiniLM-L6-v2"

    @property
    def resolved_embedding_provider(self) -> str:
        value = (self.EMBEDDING_PROVIDER or "sentence_transformers").strip().lower()
        if value not in {"sentence_transformers", "openai", "none"}:
            return "none"
        return value

    @property
    def resolved_risk_model_dir(self) -> str:
        return self.risk_model_dir or "artifacts/risk_classifier"

    @property
    def resolved_line_channel_secret(self) -> str:
        return self.line_channel_secret or ""

    @property
    def resolved_line_channel_access_token(self) -> str:
        return self.line_channel_access_token or ""

    @property
    def resolved_google_safe_browsing_api_key(self) -> str:
        return (self.GOOGLE_SAFE_BROWSING_API_KEY or "").strip()

    @property
    def resolved_feature_sentinel(self) -> bool:
        return bool(self.FEATURE_SENTINEL)

    @property
    def resolved_feature_ocr(self) -> bool:
        return bool(self.FEATURE_OCR)

    @property
    def resolved_feature_clip(self) -> bool:
        return bool(self.FEATURE_CLIP)

    @property
    def resolved_feature_tfidf_variant(self) -> bool:
        return bool(self.FEATURE_TFIDF_VARIANT)

    @property
    def resolved_tfidf_analyzer(self) -> str:
        value = (self.TFIDF_ANALYZER or "").strip().lower()
        if value not in {"char_wb", "char", "word"}:
            return "char_wb"
        return value

    @property
    def resolved_tfidf_ngram_range(self) -> tuple[int, int]:
        try:
            low = int(self.TFIDF_NGRAM_MIN)
            high = int(self.TFIDF_NGRAM_MAX)
        except (TypeError, ValueError):
            return (3, 5)
        if low <= 0:
            low = 3
        if high < low:
            high = low
        return (low, high)

    @property
    def resolved_tfidf_threshold(self) -> float:
        try:
            value = float(self.TFIDF_THRESHOLD)
        except (TypeError, ValueError):
            value = 0.80
        if value < 0.0:
            return 0.0
        if value > 1.0:
            return 1.0
        return value

    @property
    def resolved_url_scan_timeout_sec(self) -> int:
        try:
            value = int(self.URL_SCAN_TIMEOUT_SEC)
        except (TypeError, ValueError):
            value = 8
        if value <= 0:
            return 8
        return min(value, 60)

    @property
    def resolved_url_scan_allow_degraded(self) -> bool:
        return bool(self.URL_SCAN_ALLOW_DEGRADED)

    @property
    def resolved_feature_url_scan(self) -> bool:
        return bool(self.FEATURE_URL_SCAN)

    @property
    def resolved_feature_url_heuristic(self) -> bool:
        return bool(self.FEATURE_URL_HEURISTIC)

    @property
    def resolved_feature_image_signal(self) -> bool:
        return bool(self.FEATURE_IMAGE_SIGNAL)

    @property
    def resolved_feature_fact_check(self) -> bool:
        return bool(self.FEATURE_FACT_CHECK)

    @property
    def resolved_fact_check_threshold(self) -> float:
        try:
            threshold = float(self.FACT_CHECK_THRESHOLD)
        except (TypeError, ValueError):
            threshold = 0.4
        if threshold < 0.0:
            return 0.0
        if threshold > 1.0:
            return 1.0
        return threshold

    @property
    def resolved_feature_ner(self) -> bool:
        return bool(self.FEATURE_NER)

    @property
    def resolved_feature_wiki_lookup(self) -> bool:
        return bool(self.FEATURE_WIKI_LOOKUP)

    @property
    def resolved_feature_company_registry(self) -> bool:
        return bool(self.FEATURE_COMPANY_REGISTRY)

    @property
    def resolved_feature_domain_intel(self) -> bool:
        return bool(self.FEATURE_DOMAIN_INTEL)

    @property
    def resolved_feature_context_booster(self) -> bool:
        return bool(self.FEATURE_CONTEXT_BOOSTER)

    @property
    def resolved_feature_profiler(self) -> bool:
        return bool(self.FEATURE_PROFILER)

    @property
    def resolved_feature_profiler_llm(self) -> bool:
        return bool(self.FEATURE_PROFILER_LLM)

    @property
    def resolved_profiler_pattern_path(self) -> str:
        value = (self.PROFILER_PATTERN_PATH or "").strip()
        return value or "data/profiler/patterns.json"

    @property
    def resolved_profiler_rule_path(self) -> str:
        value = (self.PROFILER_RULE_PATH or "").strip()
        return value or "data/profiler/rules.json"

    @property
    def resolved_profiler_behavior_path(self) -> str:
        value = (self.PROFILER_BEHAVIOR_PATH or "").strip()
        return value or "data/profiler/behavior_state.json"

    @property
    def resolved_profiler_behavior_window_sec(self) -> int:
        try:
            value = int(self.PROFILER_BEHAVIOR_WINDOW_SEC)
        except (TypeError, ValueError):
            value = 600
        return max(60, min(value, 7200))

    @property
    def resolved_profiler_decay_window_sec(self) -> int:
        try:
            value = int(self.PROFILER_DECAY_WINDOW_SEC)
        except (TypeError, ValueError):
            value = 1800
        return max(300, min(value, 86400))

    @property
    def resolved_profiler_hot_reload(self) -> bool:
        return bool(self.PROFILER_HOT_RELOAD)

    @property
    def resolved_feature_tracker(self) -> bool:
        return bool(self.FEATURE_TRACKER)

    @property
    def resolved_serpapi_key(self) -> str:
        return (self.SERPAPI_KEY or "").strip()

    @property
    def resolved_bing_key(self) -> str:
        return (self.BING_KEY or "").strip()

    @property
    def resolved_spacy_model(self) -> str:
        return (self.SPACY_MODEL or "zh_core_web_sm").strip()

    @property
    def resolved_moea_mode(self) -> str:
        mode = (self.MOEA_MODE or "api").strip().lower()
        return mode if mode in {"api", "stub"} else "api"

    @property
    def resolved_tracker_web_results(self) -> int:
        try:
            v = int(self.TRACKER_WEB_RESULTS)
        except (TypeError, ValueError):
            v = 5
        return max(1, min(v, 20))

    @property
    def resolved_cofacts_app_secret(self) -> str:
        return (self.COFACTS_APP_SECRET or "").strip()

    @property
    def resolved_npa165_cache_path(self) -> str:
        value = (self.NPA165_CACHE_PATH or "").strip()
        return value or "data/165_rumor.csv"

    @property
    def resolved_retriever_mode(self) -> str:
        mode = (self.RETRIEVER_MODE or "keyword").strip().lower()
        return mode if mode in {"keyword", "vector"} else "keyword"

    @property
    def resolved_feature_memory(self) -> bool:
        return bool(self.FEATURE_MEMORY)

    @property
    def resolved_feature_memory_autosave(self) -> bool:
        return bool(self.FEATURE_MEMORY_AUTOSAVE)

    @property
    def resolved_feature_calibration(self) -> bool:
        return bool(self.FEATURE_CALIBRATION)

    @property
    def resolved_calibration_mode(self) -> str:
        mode = (self.CALIBRATION_MODE or "sigmoid").strip().lower()
        if mode not in {"sigmoid", "temperature"}:
            return "sigmoid"
        return mode

    @property
    def resolved_calibration_temperature(self) -> float:
        try:
            value = float(self.CALIBRATION_TEMPERATURE)
        except (TypeError, ValueError):
            value = 1.5
        if value <= 0.0:
            return 1.5
        return value

    @property
    def resolved_feature_audit_log(self) -> bool:
        return bool(self.FEATURE_AUDIT_LOG)

    @property
    def resolved_audit_log_path(self) -> str:
        value = (self.AUDIT_LOG_PATH or "").strip()
        return value or "data/audit/audit.jsonl"

    @property
    def resolved_memory_sim_threshold(self) -> float:
        try:
            threshold = float(self.MEMORY_SIM_THRESHOLD)
        except (TypeError, ValueError):
            threshold = 0.80
        if threshold < 0.0:
            return 0.0
        if threshold > 1.0:
            return 1.0
        return threshold

    @property
    def resolved_w_memory(self) -> float:
        try:
            weight = float(self.W_MEMORY)
        except (TypeError, ValueError):
            weight = 0.08
        if weight < 0.0:
            return 0.0
        if weight > 1.0:
            return 1.0
        return weight

    @property
    def resolved_memory_store_path(self) -> str:
        value = (self.MEMORY_STORE_PATH or "").strip()
        return value or "data/memory/memory.jsonl"

    @property
    def resolved_memory_backend(self) -> str:
        value = (self.MEMORY_BACKEND or "chroma").strip().lower()
        if value not in {"chroma", "tfidf", "keyword"}:
            return "keyword"
        return value

    @property
    def resolved_memory_top_k(self) -> int:
        try:
            value = int(self.MEMORY_TOP_K)
        except (TypeError, ValueError):
            value = 5
        return max(1, min(value, 50))

    @property
    def resolved_memory_ttl_days(self) -> int:
        try:
            value = int(self.MEMORY_TTL_DAYS)
        except (TypeError, ValueError):
            value = 0
        return max(0, min(value, 3650))

    @property
    def resolved_memory_near_dup_threshold(self) -> float:
        try:
            value = float(self.MEMORY_NEAR_DUP_THRESHOLD)
        except (TypeError, ValueError):
            value = 0.93
        return max(0.5, min(value, 1.0))

    @property
    def resolved_memory_decay_per_day(self) -> float:
        try:
            value = float(self.MEMORY_DECAY_PER_DAY)
        except (TypeError, ValueError):
            value = 0.0
        return max(0.0, min(value, 1.0))

    @property
    def resolved_tesseract_cmd(self) -> str:
        return self.TESSERACT_PATH or self.tesseract_cmd or ""

    @property
    def resolved_tessdata_prefix(self) -> str:
        return self.tessdata_prefix or ""

    @property
    def resolved_ocr_engine(self) -> str:
        engine = (self.OCR_ENGINE or "").strip().lower()
        if engine in {"tesseract", "paddle"}:
            return engine
        if self.use_paddle_ocr is True:
            return "paddle"
        return "tesseract"

    @property
    def resolved_ocr_lang(self) -> str:
        return self.ocr_lang or "chi_tra+eng"

    @property
    def resolved_max_reply_text_chars(self) -> int:
        if self.max_reply_text_chars <= 0:
            return 900
        return self.max_reply_text_chars

    @property
    def resolved_rate_limit_per_min(self) -> int:
        try:
            value = int(self.RATE_LIMIT_PER_MIN)
        except (TypeError, ValueError):
            value = 100
        return max(1, min(value, 10000))

    @property
    def resolved_feature_redis_cache(self) -> bool:
        return bool(self.FEATURE_REDIS_CACHE)

    @property
    def resolved_redis_url(self) -> str:
        return (self.REDIS_URL or "").strip()

    @property
    def resolved_url_cache_ttl_sec(self) -> int:
        try:
            value = int(self.URL_CACHE_TTL_SEC)
        except (TypeError, ValueError):
            value = 600
        return max(1, min(value, 86400))

    @property
    def resolved_fact_check_cache_ttl_sec(self) -> int:
        try:
            value = int(self.FACT_CHECK_CACHE_TTL_SEC)
        except (TypeError, ValueError):
            value = 900
        return max(1, min(value, 86400))

    @property
    def resolved_cors_allowed_origins(self) -> list[str]:
        raw = (self.CORS_ALLOWED_ORIGINS or "").strip()
        if not raw:
            return []
        return [item.strip() for item in raw.split(",") if item.strip()]

    @property
    def resolved_database_url(self) -> str:
        return (self.DATABASE_URL or "").strip() or "sqlite:///./data/lifeshield.db"

    @property
    def resolved_cors_allow_origin_regex(self) -> str | None:
        # 1. 若設定了自訂 regex，直接使用
        custom = (self.CORS_ALLOW_ORIGIN_REGEX or "").strip()
        if custom:
            return custom

        # 2. 根據 CORS_ALLOWED_ORIGINS 自動建立 regex
        origins = self.resolved_cors_allowed_origins
        parts: list[str] = []

        # localhost / 127.0.0.1 任意 port
        if any("localhost" in o or "127.0.0.1" in o for o in origins):
            parts.append(r"https?://(localhost|127\.0\.0\.1)(:\d+)?")

        # Android 模擬器 host IP
        if any("10.0.2.2" in o for o in origins):
            parts.append(r"https?://10\.0\.2\.2(:\d+)?")

        # Chrome Extension
        if any("chrome-extension" in o for o in origins):
            parts.append(r"chrome-extension://.*")

        if parts:
            return r"^(" + r"|".join(parts) + r")$"
        return None


@lru_cache
def get_settings() -> Settings:
    return Settings()
