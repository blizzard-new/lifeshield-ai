from __future__ import annotations

import hashlib
import json
import re
import shutil
import uuid
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from app.agents.memory_engine.backends import (
    BackendUnavailableError,
    ChromaBackend,
    JsonlMemoryRepository,
    KeywordBackend,
    TfidfBackend,
    score_near_duplicate,
)
from app.agents.memory_engine.embedding_provider import (
    DeterministicEmbeddingProvider,
    EmbeddingProvider,
    create_embedding_provider,
)
from app.agents.memory_engine.schemas import (
    MemoryDecisionLogEntry,
    MemoryItem,
    MemoryItemType,
    MemoryMatch,
    MemoryMetadata,
    MemorySearchResult,
    MemoryUpsertResult,
)
from app.core.config import Settings, get_settings
from app.utils.pii_redact import redact_pii

_PROJECT_ROOT = Path(__file__).resolve().parents[3]
_URL_RE = re.compile(r"https?://[^\s]+|www\.[^\s]+", re.IGNORECASE)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))


def _normalize(text: str) -> str:
    return " ".join((text or "").strip().lower().split())


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def _extract_domain(text: str) -> str:
    candidate = (text or "").strip()
    if not candidate:
        return ""
    if "://" not in candidate and "." in candidate and " " not in candidate:
        candidate = f"https://{candidate}"
    if _URL_RE.search(candidate):
        token = _URL_RE.search(candidate)
        if token is not None:
            candidate = token.group(0)
    try:
        parsed = urlparse(candidate)
        host = (parsed.netloc or parsed.path or "").strip().lower()
    except Exception:
        return ""
    if host.startswith("www."):
        return host[4:]
    return host


def _metadata_from_dict(payload: dict[str, Any]) -> MemoryMetadata:
    try:
        return MemoryMetadata.model_validate(payload)
    except Exception:
        safe: dict[str, Any] = {}
        for key, value in payload.items():
            safe[str(key)] = value
        return MemoryMetadata.model_validate(safe)


class MemoryService:
    def __init__(self, settings: Settings | None = None) -> None:
        self.settings = settings or get_settings()
        self.repository = JsonlMemoryRepository(self.settings.resolved_memory_store_path)
        self.requested_backend = self.settings.resolved_memory_backend
        self.default_top_k = self.settings.resolved_memory_top_k
        self.threshold = self.settings.resolved_memory_sim_threshold
        self.near_dup_threshold = self.settings.resolved_memory_near_dup_threshold
        self.ttl_days = self.settings.resolved_memory_ttl_days
        self.decay_per_day = self.settings.resolved_memory_decay_per_day
        self.persist_dir = Path(self.settings.resolved_chroma_persist_dir)
        self._provider = self._build_embedding_provider()
        self._backend_cache: dict[str, Any] = {}

    def _append_log(
        self,
        decision_log: list[MemoryDecisionLogEntry] | None,
        *,
        stage: str,
        event: str,
        message: str,
        level: str = "info",
        detail: dict[str, Any] | None = None,
    ) -> None:
        if decision_log is None:
            return
        decision_log.append(
            MemoryDecisionLogEntry(
                step=len(decision_log) + 1,
                stage=stage,
                event=event,
                message=message,
                level=level,  # type: ignore[arg-type]
                timestamp=_now_iso(),
                detail=detail or {},
            )
        )

    def _build_embedding_provider(self) -> EmbeddingProvider:
        provider_name = self.settings.resolved_embedding_provider
        model_name = self.settings.resolved_embedding_model
        try:
            return create_embedding_provider(provider=provider_name, model_name=model_name)
        except Exception:
            return DeterministicEmbeddingProvider()

    def embed_text(self, text: str) -> list[float]:
        try:
            return [float(v) for v in self._provider.embed_text(text or "")]
        except Exception:
            return [float(v) for v in DeterministicEmbeddingProvider().embed_text(text or "")]

    def _backend_candidates(self) -> list[str]:
        if self.requested_backend == "chroma":
            return ["chroma", "tfidf", "keyword"]
        if self.requested_backend == "tfidf":
            return ["tfidf", "keyword"]
        return ["keyword"]

    def _get_backend(self, name: str) -> Any:
        cached = self._backend_cache.get(name)
        if cached is not None:
            return cached
        if name == "chroma":
            backend = ChromaBackend(
                persist_dir=str(self.persist_dir),
                embedding_provider=self._provider,
                collection_cases=self.settings.resolved_chroma_collection_cases,
                collection_users=self.settings.resolved_chroma_collection_users,
                collection_evidence=self.settings.resolved_chroma_collection_evidence,
                metric="cosine",
            )
        elif name == "tfidf":
            backend = TfidfBackend()
        else:
            backend = KeywordBackend()
        self._backend_cache[name] = backend
        return backend

    def _active_items(self) -> list[MemoryItem]:
        rows = self.repository.load_items()
        now = datetime.now(timezone.utc)
        output: list[MemoryItem] = []
        for row in rows:
            expires_at = (row.expires_at or "").strip()
            if not expires_at:
                output.append(row)
                continue
            try:
                exp = datetime.fromisoformat(expires_at)
            except Exception:
                output.append(row)
                continue
            if exp > now:
                output.append(row)
        return output

    def _metadata_signature(self, metadata: MemoryMetadata) -> str:
        payload = {
            "source": metadata.source,
            "domain": metadata.domain,
            "risk_label": metadata.risk_label,
            "score": round(float(metadata.score or 0.0), 4),
            "entities": metadata.entities,
            "tags": metadata.tags,
            "references": metadata.references,
            "key_signals_summary": metadata.key_signals_summary,
        }
        return _sha(json.dumps(payload, ensure_ascii=False, sort_keys=True))

    def _build_case_id(self, item_type: MemoryItemType, text_hash: str, domain: str) -> str:
        seed = f"{item_type}|{domain}|{text_hash[:24]}"
        return f"case_{_sha(seed)[:16]}"

    def _find_case_anchor(
        self,
        *,
        text: str,
        item_type: MemoryItemType,
        domain: str,
        items: list[MemoryItem],
    ) -> tuple[MemoryItem | None, float]:
        best_item: MemoryItem | None = None
        best_score = 0.0
        for row in reversed(items):
            if row.type != item_type:
                continue
            row_domain = (row.metadata.domain or "").strip().lower()
            if domain and row_domain and row_domain != domain:
                continue
            score = score_near_duplicate(text, row.text)
            if score > best_score:
                best_score = score
                best_item = row
        return best_item, best_score

    def upsert_memory(
        self,
        item: MemoryItem,
        *,
        decision_log: list[MemoryDecisionLogEntry] | None = None,
    ) -> MemoryUpsertResult:
        cleaned_text = redact_pii(item.text or "").strip() or "[EMPTY]"
        metadata = item.metadata if isinstance(item.metadata, MemoryMetadata) else _metadata_from_dict(item.metadata)
        metadata.domain = metadata.domain or _extract_domain(str(metadata.source or ""))
        if not metadata.domain:
            metadata.domain = _extract_domain(cleaned_text)

        normalized = _normalize(cleaned_text)
        text_hash = _sha(normalized)
        existing = self._active_items()
        meta_signature = self._metadata_signature(metadata)

        for row in reversed(existing):
            if row.type != item.type:
                continue
            if row.text_hash != text_hash:
                continue
            if (row.user_id or "") != (item.user_id or ""):
                continue
            if (row.session_id or "") != (item.session_id or ""):
                continue
            if self._metadata_signature(row.metadata) != meta_signature:
                continue
            self._append_log(
                decision_log,
                stage="memory_upsert",
                event="dedup_exact_skip",
                message="Skipped exact duplicate memory item.",
                detail={"existing_id": row.id, "case_id": row.case_id, "version": row.version},
            )
            return MemoryUpsertResult(
                item=row,
                created=False,
                reason="exact_duplicate_skipped",
                backend="keyword",
                decision_log=decision_log or [],
            )

        anchor, near_score = self._find_case_anchor(
            text=cleaned_text,
            item_type=item.type,
            domain=metadata.domain,
            items=existing,
        )
        case_id = self._build_case_id(item.type, text_hash=text_hash, domain=metadata.domain)
        version = 1
        reason = "new_case"
        if anchor is not None and near_score >= self.near_dup_threshold:
            case_id = anchor.case_id or case_id
            version = int(anchor.version) + 1
            reason = "near_duplicate_version_bump"
        else:
            for row in existing:
                if row.case_id == case_id:
                    version = max(version, int(row.version) + 1)
                    reason = "same_case_version_bump"

        expires_at = None
        if self.ttl_days > 0:
            expires_at = (datetime.now(timezone.utc) + timedelta(days=self.ttl_days)).isoformat()

        new_item = MemoryItem(
            id=str(uuid.uuid4()),
            created_at=_now_iso(),
            type=item.type,
            text=cleaned_text,
            metadata=metadata,
            user_id=(item.user_id or "").strip() or None,
            session_id=(item.session_id or "").strip() or None,
            text_hash=text_hash,
            case_id=case_id,
            version=max(1, version),
            expires_at=expires_at,
        )
        self.repository.append_item(new_item)
        self._append_log(
            decision_log,
            stage="memory_upsert",
            event="memory_record_appended",
            message="Memory item appended to persistent store.",
            detail={
                "id": new_item.id,
                "case_id": new_item.case_id,
                "version": new_item.version,
                "reason": reason,
                "expires_at": new_item.expires_at or "",
            },
        )

        backend_used = "keyword"
        for backend_name in self._backend_candidates():
            try:
                backend = self._get_backend(backend_name)
                backend.upsert(new_item)
                backend_used = backend_name
                self._append_log(
                    decision_log,
                    stage="memory_upsert",
                    event="backend_upsert_success",
                    message="Backend accepted memory upsert.",
                    detail={"backend": backend_name},
                )
                break
            except BackendUnavailableError as exc:
                self._append_log(
                    decision_log,
                    stage="memory_upsert",
                    event="backend_unavailable",
                    message="Backend unavailable during upsert. Falling back.",
                    level="warning",
                    detail={"backend": backend_name, "error": f"{exc.__class__.__name__}: {exc}"},
                )
            except Exception as exc:
                self._append_log(
                    decision_log,
                    stage="memory_upsert",
                    event="backend_upsert_error",
                    message="Backend upsert failed. Falling back.",
                    level="warning",
                    detail={"backend": backend_name, "error": f"{exc.__class__.__name__}: {exc}"},
                )

        return MemoryUpsertResult(
            item=new_item,
            created=True,
            reason=reason,
            backend=backend_used,  # type: ignore[arg-type]
            decision_log=decision_log or [],
        )

    def add_case(
        self,
        *,
        text: str,
        metadata: dict[str, Any] | None = None,
        item_type: MemoryItemType = "scam_case",
        user_id: str | None = None,
        session_id: str | None = None,
        decision_log: list[MemoryDecisionLogEntry] | None = None,
    ) -> MemoryUpsertResult:
        payload = _metadata_from_dict(metadata or {})
        item = MemoryItem(
            id=str(uuid.uuid4()),
            created_at=_now_iso(),
            type=item_type,
            text=text or "",
            metadata=payload,
            user_id=user_id,
            session_id=session_id,
        )
        return self.upsert_memory(item, decision_log=decision_log)

    def _apply_filters(self, items: list[MemoryItem], filters: dict[str, Any]) -> list[MemoryItem]:
        if not filters:
            return items

        type_filter = filters.get("type")
        allowed_types: set[str] = set()
        if isinstance(type_filter, str) and type_filter.strip():
            allowed_types.add(type_filter.strip())
        if isinstance(type_filter, list):
            allowed_types = {str(value).strip() for value in type_filter if str(value).strip()}

        domain_filter = str(filters.get("domain", "")).strip().lower()
        user_filter = str(filters.get("user_id", "")).strip()
        session_filter = str(filters.get("session_id", "")).strip()

        tags_filter: set[str] = set()
        tags_value = filters.get("tags")
        if isinstance(tags_value, list):
            tags_filter = {str(value).strip().lower() for value in tags_value if str(value).strip()}

        entity_filter = filters.get("entities")
        output: list[MemoryItem] = []
        for row in items:
            if allowed_types and row.type not in allowed_types:
                continue
            if domain_filter:
                row_domain = (row.metadata.domain or "").strip().lower()
                if row_domain != domain_filter:
                    continue
            if user_filter and (row.user_id or "") != user_filter:
                continue
            if session_filter and (row.session_id or "") != session_filter:
                continue
            if tags_filter:
                row_tags = {str(tag).strip().lower() for tag in row.metadata.tags}
                if row_tags.isdisjoint(tags_filter):
                    continue
            if isinstance(entity_filter, dict):
                entities = row.metadata.entities if isinstance(row.metadata.entities, dict) else {}
                mismatch = False
                for key, expected in entity_filter.items():
                    value = entities.get(str(key))
                    if isinstance(expected, list):
                        expected_values = {str(v) for v in expected}
                        if isinstance(value, list):
                            value_set = {str(v) for v in value}
                            if value_set.isdisjoint(expected_values):
                                mismatch = True
                                break
                        elif str(value) not in expected_values:
                            mismatch = True
                            break
                        continue
                    if isinstance(value, list):
                        if str(expected) not in [str(v) for v in value]:
                            mismatch = True
                            break
                    elif str(value) != str(expected):
                        mismatch = True
                        break
                if mismatch:
                    continue
            output.append(row)
        return output

    def _age_days(self, item: MemoryItem) -> float:
        try:
            created = datetime.fromisoformat(item.created_at)
        except Exception:
            return 0.0
        delta = datetime.now(timezone.utc) - created
        return max(0.0, float(delta.total_seconds()) / 86400.0)

    def _apply_decay(self, score: float, item: MemoryItem, reasons: list[str]) -> tuple[float, list[str]]:
        if self.decay_per_day <= 0:
            return _clamp(score), reasons
        days = self._age_days(item)
        factor = max(0.0, 1.0 - (days * self.decay_per_day))
        adjusted = _clamp(float(score) * factor)
        if factor < 0.999:
            reasons = [*reasons, f"time_decay_factor={factor:.4f}"]
        return adjusted, reasons

    def query_memory(
        self,
        text: str,
        *,
        k: int | None = None,
        filters: dict[str, Any] | None = None,
        decision_log: list[MemoryDecisionLogEntry] | None = None,
    ) -> MemorySearchResult:
        query_text = redact_pii(text or "").strip()
        top_k = max(1, min(int(k or self.default_top_k or 5), 50))
        if not query_text:
            self._append_log(
                decision_log,
                stage="memory_query",
                event="query_empty",
                message="Query text is empty. Skip search.",
                level="warning",
            )
            return MemorySearchResult(
                backend="keyword",
                memory_hits=[],
                summary="No query text provided.",
                k=top_k,
                hit=False,
                top_similarity=0.0,
                decision_log=decision_log or [],
            )

        items = self._active_items()
        filtered = self._apply_filters(items, filters or {})
        self._append_log(
            decision_log,
            stage="memory_query",
            event="candidates_ready",
            message="Memory candidates prepared for search.",
            detail={"total_items": len(items), "filtered_items": len(filtered), "k": top_k},
        )
        if not filtered:
            return MemorySearchResult(
                backend="keyword",
                memory_hits=[],
                summary="No memory candidates match current filters.",
                k=top_k,
                hit=False,
                top_similarity=0.0,
                decision_log=decision_log or [],
            )

        id_to_item = {row.id: row for row in filtered}
        backend_used = "keyword"
        raw_rows: list[tuple[str, float, list[str]]] = []
        for backend_name in self._backend_candidates():
            try:
                backend = self._get_backend(backend_name)
                raw_rows = backend.search(query_text=query_text, items=filtered, k=top_k)
                backend_used = backend_name
                self._append_log(
                    decision_log,
                    stage="memory_query",
                    event="backend_search_success",
                    message="Memory backend query succeeded.",
                    detail={"backend": backend_name, "hit_count": len(raw_rows)},
                )
                break
            except BackendUnavailableError as exc:
                self._append_log(
                    decision_log,
                    stage="memory_query",
                    event="backend_unavailable",
                    message="Memory backend unavailable. Falling back.",
                    level="warning",
                    detail={"backend": backend_name, "error": f"{exc.__class__.__name__}: {exc}"},
                )
            except Exception as exc:
                self._append_log(
                    decision_log,
                    stage="memory_query",
                    event="backend_search_error",
                    message="Memory backend query failed. Falling back.",
                    level="warning",
                    detail={"backend": backend_name, "error": f"{exc.__class__.__name__}: {exc}"},
                )

        matches: list[MemoryMatch] = []
        for item_id, score, reasons in raw_rows:
            item = id_to_item.get(item_id)
            if item is None:
                continue
            adjusted_score, adjusted_reasons = self._apply_decay(score, item, reasons)
            matches.append(
                MemoryMatch(
                    item=item,
                    similarity_score=round(adjusted_score, 6),
                    reasons=adjusted_reasons,
                )
            )

        matches.sort(key=lambda row: row.similarity_score, reverse=True)
        matches = matches[:top_k]
        top_similarity = float(matches[0].similarity_score) if matches else 0.0
        hit = bool(top_similarity >= self.threshold)
        summary = self.explain_matches(matches)
        self._append_log(
            decision_log,
            stage="memory_query",
            event="query_complete",
            message="Memory query completed.",
            detail={
                "backend": backend_used,
                "top_similarity": round(top_similarity, 6),
                "threshold": self.threshold,
                "hit": hit,
            },
        )

        return MemorySearchResult(
            backend=backend_used,  # type: ignore[arg-type]
            memory_hits=matches,
            summary=summary,
            k=top_k,
            hit=hit,
            top_similarity=round(top_similarity, 6),
            decision_log=decision_log or [],
        )

    def search(
        self,
        text: str,
        *,
        filters: dict[str, Any] | None = None,
        k: int | None = None,
        decision_log: list[MemoryDecisionLogEntry] | None = None,
    ) -> MemorySearchResult:
        return self.query_memory(text, k=k, filters=filters, decision_log=decision_log)

    def explain_matches(self, matches: list[MemoryMatch]) -> str:
        if not matches:
            return "No similar memory cases."
        pieces: list[str] = []
        for row in matches[:3]:
            label = (row.item.metadata.risk_label or "unknown").strip()
            source = (row.item.metadata.source or "memory").strip()
            pieces.append(f"{label} @{source} ({row.similarity_score:.2f})")
        return "Top memory matches: " + "; ".join(pieces)

    def reset_storage(self, *, clear_chroma: bool = True) -> None:
        self.repository.clear()
        self._backend_cache.clear()
        if clear_chroma and self.persist_dir.exists():
            shutil.rmtree(self.persist_dir, ignore_errors=True)


@lru_cache
def get_memory_service() -> MemoryService:
    return MemoryService()
