from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable

try:
    import numpy as np
except Exception:  # pragma: no cover - dependency may be intentionally missing in fallback mode
    np = None  # type: ignore[assignment]

from app.ml.embedding_encoder import DEFAULT_EMBEDDING_MODEL_ID, EmbeddingEncoder

_DEFAULT_SEED_PATH = Path(__file__).resolve().parents[2] / "data" / "seed_texts.json"
_EPS = 1e-9

LogFn = Callable[..., None]


def _log(
    logger: LogFn | None,
    *,
    event: str,
    message: str,
    level: str = "info",
    source: str = "embedding_anomaly",
    detail: dict[str, Any] | None = None,
) -> None:
    if logger is None:
        return
    logger(
        stage="embedding_anomaly",
        event=event,
        message=message,
        source=source,
        level=level,
        detail=detail or {},
    )


def _to_unit_vector(row: np.ndarray) -> np.ndarray:
    if np is None:
        return []
    vec = np.asarray(row, dtype=np.float32).reshape(-1)
    norm = float(np.linalg.norm(vec))
    if norm <= _EPS:
        return np.zeros_like(vec, dtype=np.float32)
    return vec / norm


def _cosine_similarity(a: np.ndarray, b: np.ndarray) -> float:
    if np is None:
        return 0.0
    if a.size == 0 or b.size == 0:
        return 0.0
    score = float(np.dot(a, b))
    return max(-1.0, min(1.0, score))


def _clamp_0_100(value: float) -> float:
    return max(0.0, min(100.0, float(value)))


class EmbeddingAnomalyDetector:
    def __init__(
        self,
        *,
        model_id: str = DEFAULT_EMBEDDING_MODEL_ID,
        seed_path: Path = _DEFAULT_SEED_PATH,
        encoder: EmbeddingEncoder | None = None,
        min_seed_size: int = 8,
    ) -> None:
        self.model_id = (model_id or DEFAULT_EMBEDDING_MODEL_ID).strip() or DEFAULT_EMBEDDING_MODEL_ID
        self.seed_path = seed_path
        self.encoder = encoder or EmbeddingEncoder(model_id=self.model_id)
        self.min_seed_size = max(2, int(min_seed_size))

        self._centroid_normal: np.ndarray | None = None
        self._centroid_scam: np.ndarray | None = None
        self.notes = "centroids_not_ready"

    def _fallback_payload(self, notes: str) -> dict[str, Any]:
        return {
            "available": False,
            "predicted_cluster": "unknown",
            "anomaly_score": 0.0,
            "similarities": {"normal": 0.0, "scam": 0.0},
            "model_id": self.model_id,
            "notes": str(notes or "embedding_anomaly_unavailable"),
        }

    def _shape_info(self, value: Any) -> list[int]:
        if np is not None and isinstance(value, np.ndarray):
            return [int(x) for x in value.shape]
        return []

    def _load_seed_samples(self, logger: LogFn | None = None) -> dict[str, list[str]]:
        if not self.seed_path.exists():
            _log(
                logger,
                event="embedding_seed_missing",
                message="Embedding seed dataset is missing.",
                level="warning",
                detail={"seed_path": str(self.seed_path)},
            )
            return {"normal": [], "scam": []}

        try:
            payload = json.loads(self.seed_path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError) as exc:
            _log(
                logger,
                event="embedding_seed_load_failed",
                message="Embedding seed dataset failed to load.",
                level="warning",
                detail={"seed_path": str(self.seed_path), "error": f"{exc.__class__.__name__}: {exc}"},
            )
            return {"normal": [], "scam": []}

        if not isinstance(payload, dict):
            _log(
                logger,
                event="embedding_seed_invalid_format",
                message="Embedding seed dataset format is invalid.",
                level="warning",
                detail={"seed_path": str(self.seed_path)},
            )
            return {"normal": [], "scam": []}

        normal = payload.get("normal", [])
        scam = payload.get("scam", [])
        normal_rows = [str(row).strip() for row in normal if str(row).strip()] if isinstance(normal, list) else []
        scam_rows = [str(row).strip() for row in scam if str(row).strip()] if isinstance(scam, list) else []
        return {"normal": normal_rows, "scam": scam_rows}

    def _ensure_centroids(self, logger: LogFn | None = None) -> bool:
        if np is None:
            self.notes = "numpy_not_available"
            _log(
                logger,
                event="embedding_numpy_missing",
                message="numpy is unavailable; embedding anomaly fallback enabled.",
                level="warning",
            )
            return False

        if self._centroid_normal is not None and self._centroid_scam is not None:
            return True

        seeds = self._load_seed_samples(logger=logger)
        normal_texts = seeds.get("normal", [])
        scam_texts = seeds.get("scam", [])
        if len(normal_texts) < self.min_seed_size or len(scam_texts) < self.min_seed_size:
            self.notes = "insufficient_seed_samples"
            _log(
                logger,
                event="embedding_seed_insufficient",
                message="Seed samples are insufficient for centroid building.",
                level="warning",
                detail={
                    "normal_count": len(normal_texts),
                    "scam_count": len(scam_texts),
                    "required_min": self.min_seed_size,
                },
            )
            return False

        normal_emb = self.encoder.encode(normal_texts, logger=logger)
        scam_emb = self.encoder.encode(scam_texts, logger=logger)
        if normal_emb.ndim != 2 or scam_emb.ndim != 2 or normal_emb.shape[1] == 0 or scam_emb.shape[1] == 0:
            self.notes = "seed_embedding_unavailable"
            _log(
                logger,
                event="embedding_seed_encode_unavailable",
                message="Seed embeddings are unavailable; fallback mode enabled.",
                level="warning",
                detail={
                    "normal_shape": self._shape_info(normal_emb),
                    "scam_shape": self._shape_info(scam_emb),
                },
            )
            return False

        if normal_emb.shape[1] != scam_emb.shape[1]:
            self.notes = "seed_embedding_dim_mismatch"
            _log(
                logger,
                event="embedding_seed_dim_mismatch",
                message="Seed embedding dimensions mismatch between classes.",
                level="warning",
                detail={"normal_dim": int(normal_emb.shape[1]), "scam_dim": int(scam_emb.shape[1])},
            )
            return False

        self._centroid_normal = _to_unit_vector(np.mean(normal_emb, axis=0))
        self._centroid_scam = _to_unit_vector(np.mean(scam_emb, axis=0))
        self.notes = "centroids_ready"
        _log(
            logger,
            event="embedding_centroids_ready",
            message="Embedding centroids built from seed samples.",
            detail={
                "normal_count": len(normal_texts),
                "scam_count": len(scam_texts),
                "dimension": int(normal_emb.shape[1]),
            },
        )
        return True

    def detect(self, text: str, logger: LogFn | None = None) -> dict[str, Any]:
        if np is None:
            _log(
                logger,
                event="embedding_numpy_missing",
                message="Embedding anomaly detector unavailable because numpy is missing.",
                level="warning",
            )
            return self._fallback_payload("numpy_not_available")

        query = " ".join((text or "").split())
        if not query:
            _log(
                logger,
                event="embedding_anomaly_skipped_empty",
                message="Embedding anomaly detection skipped because input text is empty.",
                level="warning",
            )
            return self._fallback_payload("empty_input")

        try:
            if not self._ensure_centroids(logger=logger):
                _log(
                    logger,
                    event="embedding_anomaly_fallback",
                    message="Embedding anomaly detection fallback: centroids unavailable.",
                    level="warning",
                    detail={"notes": self.notes},
                )
                return self._fallback_payload(self.notes)

            assert self._centroid_normal is not None
            assert self._centroid_scam is not None

            encoded = self.encoder.encode([query], logger=logger)
            if encoded.ndim != 2 or encoded.shape[0] != 1 or encoded.shape[1] == 0:
                _log(
                    logger,
                    event="embedding_anomaly_fallback",
                    message="Embedding anomaly detection fallback: input embedding unavailable.",
                    level="warning",
                    detail={"shape": self._shape_info(encoded)},
                )
                return self._fallback_payload("input_embedding_unavailable")

            x = _to_unit_vector(encoded[0])
            sim_normal = _cosine_similarity(x, self._centroid_normal)
            sim_scam = _cosine_similarity(x, self._centroid_scam)
            predicted_cluster = "scam" if sim_scam > sim_normal else "normal"
            anomaly_score = round(_clamp_0_100((1.0 - max(sim_normal, sim_scam)) * 100.0), 2)

            result = {
                "available": True,
                "predicted_cluster": predicted_cluster,
                "anomaly_score": anomaly_score,
                "similarities": {
                    "normal": round(sim_normal, 4),
                    "scam": round(sim_scam, 4),
                },
                "model_id": self.model_id,
                "notes": "ok",
            }
            _log(
                logger,
                event="embedding_anomaly_scored",
                message="Embedding anomaly detection completed.",
                detail={
                    "predicted_cluster": predicted_cluster,
                    "anomaly_score": anomaly_score,
                    "sim_normal": round(sim_normal, 4),
                    "sim_scam": round(sim_scam, 4),
                },
            )
            return result
        except Exception as exc:
            _log(
                logger,
                event="embedding_anomaly_failed",
                message="Embedding anomaly detection failed; returned fallback.",
                level="error",
                detail={"error": f"{exc.__class__.__name__}: {exc}"},
            )
            return self._fallback_payload(f"{exc.__class__.__name__}: {exc}")


@lru_cache
def get_embedding_anomaly_detector() -> EmbeddingAnomalyDetector:
    return EmbeddingAnomalyDetector()
