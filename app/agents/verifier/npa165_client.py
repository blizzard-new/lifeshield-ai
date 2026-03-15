from __future__ import annotations

import csv
import os
import re
from pathlib import Path
from typing import Any

import requests

from app.agents.verifier.decision_log import append_log, now_iso
from app.agents.verifier.schemas import DecisionLogEntry, EvidenceItem
from app.core.config import get_settings

NPA165_DATASET_URL = (
    "https://opdadm.moi.gov.tw/api/v1/no-auth/resource/api/dataset/"
    "4F4DF9A5-DF4C-4EE8-A50D-869347D38D9E/resource/54BA236C-C5C5-43D1-BE61-30F330295F70/download"
)
_DEFAULT_CACHE_PATH = Path(__file__).resolve().parents[3] / "data" / "165_rumor.csv"

_WORD_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")

_SEQ_KEYS = ("SeqNo", "seq", "id", "序號", "編號")
_TITLE_KEYS = ("title", "標題", "主題", "案由")
_PUBLISHED_KEYS = ("published_at", "date", "發布日期", "發佈日期", "公告日期")
_CONTENT_KEYS = ("content", "內容", "說明", "描述", "內文")


def _clip(text: str, limit: int = 320) -> str:
    value = re.sub(r"\s+", " ", text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


def _tokenize(text: str) -> list[str]:
    lowered = (text or "").lower()
    words = [token for token in _WORD_RE.findall(lowered)]
    chars = _CJK_RE.findall(lowered)
    bigrams = [chars[idx] + chars[idx + 1] for idx in range(len(chars) - 1)]
    return words + bigrams


def _pick(row: dict[str, str], aliases: tuple[str, ...]) -> str:
    for key in aliases:
        value = str(row.get(key, "")).strip()
        if value:
            return value
    return ""


class NPA165Client:
    def __init__(
        self,
        dataset_url: str = NPA165_DATASET_URL,
        cache_path: str | Path | None = None,
        retriever_mode: str | None = None,
        timeout_sec: int = 20,
        session: Any | None = None,
    ) -> None:
        settings = get_settings()
        env_cache = (os.getenv("NPA165_CACHE_PATH", "") or "").strip()
        config_cache = settings.resolved_npa165_cache_path
        config_mode = settings.resolved_retriever_mode
        self.dataset_url = dataset_url
        self.cache_path = Path(cache_path or env_cache or config_cache or _DEFAULT_CACHE_PATH)
        self.retriever_mode = (retriever_mode or os.getenv("RETRIEVER_MODE", config_mode)).strip().lower()
        if self.retriever_mode not in {"keyword", "vector"}:
            self.retriever_mode = "keyword"
        self.timeout_sec = max(5, int(timeout_sec))
        self.session = session or requests

        self._rows: list[dict[str, str]] = []
        self._inverted_index: dict[str, set[int]] = {}
        self._vectorizer: Any | None = None
        self._doc_matrix: Any | None = None

    def fetch_latest_dataset(
        self,
        force_refresh: bool = False,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[dict[str, str]]:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        need_download = force_refresh or not self.cache_path.exists()

        if need_download:
            append_log(
                decision_log,
                stage="npa165",
                event="npa165_download_start",
                message="Refreshing 165 anti-fraud dataset.",
                source="npa165",
                detail={"force_refresh": force_refresh, "cache_path": str(self.cache_path)},
            )
            try:
                response = self.session.get(self.dataset_url, timeout=self.timeout_sec)
                response.raise_for_status()
                self.cache_path.write_bytes(response.content)
                append_log(
                    decision_log,
                    stage="npa165",
                    event="npa165_download_success",
                    message="Downloaded 165 dataset successfully.",
                    source="npa165",
                    detail={"bytes": len(response.content)},
                )
            except requests.RequestException as exc:
                append_log(
                    decision_log,
                    stage="npa165",
                    event="npa165_download_failed",
                    message="Failed to download 165 dataset. Fallback to local cache.",
                    source="npa165",
                    level="warning",
                    detail={"error": f"{exc.__class__.__name__}: {exc}"},
                )
                if not self.cache_path.exists():
                    self._clear_runtime_cache()
                    return []

        rows = self._parse_csv(self.cache_path)
        self._rows = rows
        self._build_index(rows)
        append_log(
            decision_log,
            stage="npa165",
            event="npa165_dataset_ready",
            message="165 dataset is ready for search.",
            source="npa165",
            detail={"row_count": len(self._rows), "mode": self.retriever_mode},
        )
        return list(self._rows)

    def search(
        self,
        text: str,
        k: int = 5,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[EvidenceItem]:
        query = re.sub(r"\s+", " ", text or "").strip()
        if not query:
            append_log(
                decision_log,
                stage="npa165",
                event="npa165_search_skipped_empty_query",
                message="Skip NPA165 search because query is empty.",
                source="npa165",
                level="warning",
            )
            return []

        if not self._rows:
            self.fetch_latest_dataset(force_refresh=False, decision_log=decision_log)
        if not self._rows:
            return []

        top_k = max(1, min(int(k), 20))
        query_tokens = _tokenize(query)
        if not query_tokens:
            return []

        keyword_scores = self._keyword_scores(query_tokens)
        vector_scores = self._vector_scores(query) if self.retriever_mode == "vector" else {}

        combined: dict[int, float] = {}
        all_doc_ids = set(keyword_scores.keys()).union(vector_scores.keys())
        for idx in all_doc_ids:
            kw = keyword_scores.get(idx, 0.0)
            vec = vector_scores.get(idx, 0.0)
            if vec > 0 and kw > 0:
                score = 0.55 * vec + 0.45 * kw
            else:
                score = max(vec, kw)
            if score <= 0:
                continue
            combined[idx] = min(1.0, float(score))

        ranked = sorted(combined.items(), key=lambda item: item[1], reverse=True)[:top_k]
        output: list[EvidenceItem] = []
        for idx, score in ranked:
            row = self._rows[idx]
            output.append(
                EvidenceItem(
                    source="npa165",
                    url=self.dataset_url,
                    title=row.get("title") or "165 anti-fraud bulletin",
                    excerpt=_clip(row.get("content", "")),
                    relevance_score=round(float(score), 4),
                    credibility_score=0.96,
                    credibility_reasons=["tw_police_anti_fraud_dataset_38262", "official_government_source"],
                    retrieved_at=now_iso(),
                )
            )

        append_log(
            decision_log,
            stage="npa165",
            event="npa165_search_complete",
            message="Completed NPA165 evidence search.",
            source="npa165",
            detail={"hit_count": len(output)},
        )
        return output

    def _parse_csv(self, path: Path) -> list[dict[str, str]]:
        rows: list[dict[str, str]] = []
        try:
            with path.open("r", encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                for raw in reader:
                    if not isinstance(raw, dict):
                        continue
                    normalized_raw = {str(k).strip(): str(v).strip() for k, v in raw.items() if k}
                    seq = _pick(normalized_raw, _SEQ_KEYS)
                    title = _pick(normalized_raw, _TITLE_KEYS)
                    published_at = _pick(normalized_raw, _PUBLISHED_KEYS)
                    content = _pick(normalized_raw, _CONTENT_KEYS)
                    if not (seq or title or content):
                        continue
                    rows.append(
                        {
                            "seq": seq,
                            "title": title,
                            "published_at": published_at,
                            "content": content,
                        }
                    )
        except OSError:
            return []
        return rows

    def _build_index(self, rows: list[dict[str, str]]) -> None:
        self._inverted_index = {}
        for idx, row in enumerate(rows):
            doc = " ".join([row.get("title", ""), row.get("content", "")]).strip()
            for token in set(_tokenize(doc)):
                if not token:
                    continue
                self._inverted_index.setdefault(token, set()).add(idx)

        self._vectorizer = None
        self._doc_matrix = None
        if self.retriever_mode != "vector" or not rows:
            return

        try:
            from sklearn.feature_extraction.text import TfidfVectorizer
        except Exception:
            return

        try:
            docs = [" ".join([row.get("title", ""), row.get("content", "")]).strip() for row in rows]
            vectorizer = TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 4), min_df=1)
            matrix = vectorizer.fit_transform(docs)
            self._vectorizer = vectorizer
            self._doc_matrix = matrix
        except Exception:
            self._vectorizer = None
            self._doc_matrix = None

    def _keyword_scores(self, query_tokens: list[str]) -> dict[int, float]:
        scores: dict[int, float] = {}
        unique_tokens = [token for token in set(query_tokens) if token in self._inverted_index]
        if not unique_tokens:
            return scores

        denom = max(1, len(unique_tokens))
        for token in unique_tokens:
            for idx in self._inverted_index.get(token, set()):
                scores[idx] = scores.get(idx, 0.0) + (1.0 / denom)

        for idx, score in list(scores.items()):
            scores[idx] = min(1.0, score)
        return scores

    def _vector_scores(self, query: str) -> dict[int, float]:
        if self._vectorizer is None or self._doc_matrix is None:
            return {}
        try:
            query_vec = self._vectorizer.transform([query])
            sims = (self._doc_matrix @ query_vec.T).toarray().ravel()
        except Exception:
            return {}

        output: dict[int, float] = {}
        for idx, value in enumerate(sims.tolist()):
            score = float(value)
            if score <= 0:
                continue
            output[idx] = min(1.0, score)
        return output

    def _clear_runtime_cache(self) -> None:
        self._rows = []
        self._inverted_index = {}
        self._vectorizer = None
        self._doc_matrix = None
