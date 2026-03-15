from __future__ import annotations

import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests

from app.agents.verifier.decision_log import append_log, now_iso
from app.agents.verifier.schemas import DecisionLogEntry, EvidenceItem
from app.core.config import get_settings

COFACTS_GRAPHQL_URL = "https://api.cofacts.tw/graphql"
_FALLBACK_DATA_PATH = Path(__file__).resolve().parents[3] / "data" / "fact_check" / "cofacts_sample.json"

_GRAPHQL_SEARCH = """
query SearchArticles($query: String!, $first: Int!) {
  ListArticles(filter: {moreLikeThis: {like: $query}}, first: $first) {
    edges {
      node {
        id
        text
        createdAt
        articleReplies {
          replyType
          reply {
            id
            type
            text
            reference
            hyperlinks {
              url
              title
              summary
            }
          }
        }
      }
    }
  }
}
""".strip()

_WORD_RE = re.compile(r"[a-z0-9]{2,}", re.IGNORECASE)
_CJK_RE = re.compile(r"[\u4e00-\u9fff]")


def _clip(text: str, limit: int = 320) -> str:
    value = re.sub(r"\s+", " ", text or "").strip()
    if len(value) <= limit:
        return value
    return value[: max(1, limit - 3)] + "..."


def _tokenize(text: str) -> set[str]:
    lowered = (text or "").lower()
    words = set(_WORD_RE.findall(lowered))
    chars = _CJK_RE.findall(lowered)
    bigrams = {chars[idx] + chars[idx + 1] for idx in range(len(chars) - 1)}
    return words.union(bigrams)


def _similarity(a: str, b: str) -> float:
    a_set = _tokenize(a)
    b_set = _tokenize(b)
    if not a_set or not b_set:
        return 0.0
    score = len(a_set.intersection(b_set)) / max(1, len(a_set))
    return max(0.0, min(1.0, round(score, 4)))


class CofactsClient:
    def __init__(
        self,
        endpoint: str = COFACTS_GRAPHQL_URL,
        app_secret: str | None = None,
        timeout_sec: int = 12,
        max_retries: int = 2,
        backoff_base_sec: float = 0.6,
        rate_limit_sec: float = 0.15,
        fallback_data_path: Path = _FALLBACK_DATA_PATH,
        session: Any | None = None,
    ) -> None:
        settings = get_settings()
        config_secret = settings.resolved_cofacts_app_secret
        env_secret = os.getenv("COFACTS_APP_SECRET", "")
        self.endpoint = endpoint
        self.app_secret = (app_secret if app_secret is not None else config_secret or env_secret).strip()
        self.timeout_sec = max(3, int(timeout_sec))
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_sec = max(0.1, float(backoff_base_sec))
        self.rate_limit_sec = max(0.0, float(rate_limit_sec))
        self.fallback_data_path = fallback_data_path
        self.session = session or requests

    def search(
        self,
        query: str,
        k: int = 5,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[EvidenceItem]:
        q = re.sub(r"\s+", " ", query or "").strip()
        top_k = max(1, min(int(k), 10))
        if not q:
            append_log(
                decision_log,
                stage="cofacts",
                event="cofacts_search_skipped_empty_query",
                message="Skip Cofacts search because query is empty.",
                source="cofacts",
                level="warning",
                detail={"k": top_k},
            )
            return []

        if not self.app_secret:
            append_log(
                decision_log,
                stage="cofacts",
                event="cofacts_key_missing_fallback",
                message="COFACTS_APP_SECRET is missing; using local fallback dataset.",
                source="cofacts_hf_fallback_stub",
                level="warning",
            )
            return self._search_fallback_dataset(q, k=top_k, decision_log=decision_log)

        evidence = self._search_graphql(q, k=top_k, decision_log=decision_log)
        if evidence:
            return evidence

        append_log(
            decision_log,
            stage="cofacts",
            event="cofacts_graphql_nohit_fallback",
            message="Cofacts GraphQL returned no usable evidence; fallback to local dataset.",
            source="cofacts_hf_fallback_stub",
            level="warning",
        )
        return self._search_fallback_dataset(q, k=top_k, decision_log=decision_log)

    def _search_graphql(
        self,
        query: str,
        k: int,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[EvidenceItem]:
        payload = {"query": _GRAPHQL_SEARCH, "variables": {"query": query, "first": max(2, min(k * 2, 10))}}
        headers = {"Content-Type": "application/json", "x-app-secret": self.app_secret}
        raw: dict[str, Any] = {}

        for attempt in range(self.max_retries + 1):
            try:
                response = self.session.post(
                    self.endpoint,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_sec,
                )
                if response.status_code in {429, 500, 502, 503, 504} and attempt < self.max_retries:
                    delay = round(self.backoff_base_sec * (2**attempt), 2)
                    append_log(
                        decision_log,
                        stage="cofacts",
                        event="cofacts_retry",
                        message="Transient Cofacts API status; retrying.",
                        source="cofacts",
                        level="warning",
                        detail={"attempt": attempt + 1, "status_code": response.status_code, "sleep_sec": delay},
                    )
                    time.sleep(delay)
                    continue

                response.raise_for_status()
                raw = response.json() if response.content else {}
                if isinstance(raw, dict) and raw.get("errors") and attempt < self.max_retries:
                    delay = round(self.backoff_base_sec * (2**attempt), 2)
                    append_log(
                        decision_log,
                        stage="cofacts",
                        event="cofacts_graphql_error_retry",
                        message="Cofacts GraphQL returned errors; retrying.",
                        source="cofacts",
                        level="warning",
                        detail={"attempt": attempt + 1, "sleep_sec": delay},
                    )
                    time.sleep(delay)
                    continue
                break
            except requests.RequestException as exc:
                if attempt >= self.max_retries:
                    append_log(
                        decision_log,
                        stage="cofacts",
                        event="cofacts_graphql_failed",
                        message="Cofacts GraphQL request failed; switch to fallback.",
                        source="cofacts",
                        level="error",
                        detail={"error": f"{exc.__class__.__name__}: {exc}", "attempt": attempt + 1},
                    )
                    return []

                delay = round(self.backoff_base_sec * (2**attempt), 2)
                append_log(
                    decision_log,
                    stage="cofacts",
                    event="cofacts_retry_exception",
                    message="Exception on Cofacts request; retrying.",
                    source="cofacts",
                    level="warning",
                    detail={"attempt": attempt + 1, "sleep_sec": delay, "error": exc.__class__.__name__},
                )
                time.sleep(delay)

        if self.rate_limit_sec > 0:
            time.sleep(self.rate_limit_sec)

        edges = (
            raw.get("data", {})
            .get("ListArticles", {})
            .get("edges", [])
            if isinstance(raw, dict)
            else []
        )
        if not isinstance(edges, list):
            return []

        items: list[EvidenceItem] = []
        for row in edges:
            node = row.get("node", {}) if isinstance(row, dict) else {}
            if not isinstance(node, dict):
                continue

            article_text = str(node.get("text", "") or "").strip()
            article_id = str(node.get("id", "") or "").strip()
            article_url = f"https://cofacts.tw/article/{article_id}" if article_id else "https://cofacts.tw"
            article_relevance = _similarity(query, article_text)
            article_replies = node.get("articleReplies", [])

            if isinstance(article_replies, list) and article_replies:
                for reply_wrap in article_replies:
                    reply = reply_wrap.get("reply", {}) if isinstance(reply_wrap, dict) else {}
                    if not isinstance(reply, dict):
                        continue

                    reply_text = str(reply.get("text", "") or "").strip()
                    reply_ref = str(reply.get("reference", "") or "").strip()
                    hyperlinks = reply.get("hyperlinks", [])
                    link_url = ""
                    link_title = None
                    if isinstance(hyperlinks, list) and hyperlinks:
                        first_link = hyperlinks[0] if isinstance(hyperlinks[0], dict) else {}
                        link_url = str(first_link.get("url", "") or "").strip()
                        link_title = str(first_link.get("title", "") or "").strip() or None

                    excerpt = _clip("\n".join(part for part in [reply_text, reply_ref] if part) or article_text)
                    rel = max(article_relevance, _similarity(query, f"{article_text}\n{reply_text}\n{reply_ref}"))
                    items.append(
                        EvidenceItem(
                            source="cofacts",
                            url=link_url or article_url,
                            title=link_title or "Cofacts reply",
                            excerpt=excerpt,
                            relevance_score=round(rel, 4),
                            credibility_score=0.84,
                            credibility_reasons=["cofacts_community_fact_check", "graphql_reply_match"],
                            retrieved_at=now_iso(),
                        )
                    )
            elif article_text:
                items.append(
                    EvidenceItem(
                        source="cofacts",
                        url=article_url,
                        title="Cofacts article",
                        excerpt=_clip(article_text),
                        relevance_score=round(article_relevance, 4),
                        credibility_score=0.78,
                        credibility_reasons=["cofacts_article_match"],
                        retrieved_at=now_iso(),
                    )
                )

        items.sort(key=lambda item: (item.relevance_score * item.credibility_score, item.relevance_score), reverse=True)
        return items[:k]

    def _search_fallback_dataset(
        self,
        query: str,
        k: int,
        decision_log: list[DecisionLogEntry] | None = None,
    ) -> list[EvidenceItem]:
        rows = self._load_fallback_rows()
        if not rows:
            append_log(
                decision_log,
                stage="cofacts",
                event="cofacts_fallback_empty",
                message="Fallback dataset is unavailable.",
                source="cofacts_hf_fallback_stub",
                level="warning",
            )
            return []

        scored: list[tuple[float, dict[str, Any]]] = []
        for row in rows:
            title = str(row.get("title", "")).strip()
            summary = str(row.get("summary", "")).strip()
            tags = row.get("tags", [])
            tag_text = " ".join(str(tag).strip() for tag in tags if str(tag).strip()) if isinstance(tags, list) else ""
            text_blob = " ".join([title, summary, tag_text]).strip()
            if not text_blob:
                continue
            score = _similarity(query, text_blob)
            if score <= 0:
                continue
            scored.append((score, row))

        scored.sort(key=lambda item: item[0], reverse=True)
        output: list[EvidenceItem] = []
        for score, row in scored[:k]:
            output.append(
                EvidenceItem(
                    source="cofacts_hf_fallback_stub",
                    url=str(row.get("url", "")).strip(),
                    title=str(row.get("title", "")).strip() or None,
                    excerpt=_clip(str(row.get("summary", "")).strip() or str(row.get("title", "")).strip()),
                    relevance_score=round(float(score), 4),
                    credibility_score=0.72,
                    credibility_reasons=["fallback_dataset_similarity"],
                    retrieved_at=now_iso(),
                )
            )

        append_log(
            decision_log,
            stage="cofacts",
            event="cofacts_fallback_complete",
            message="Fallback dataset query completed.",
            source="cofacts_hf_fallback_stub",
            detail={"hit_count": len(output)},
        )
        return output

    def _load_fallback_rows(self) -> list[dict[str, Any]]:
        if not self.fallback_data_path.exists():
            return []
        try:
            payload = json.loads(self.fallback_data_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError):
            return []
        if isinstance(payload, list):
            return [row for row in payload if isinstance(row, dict)]
        if isinstance(payload, dict) and isinstance(payload.get("items"), list):
            return [row for row in payload["items"] if isinstance(row, dict)]
        return []
