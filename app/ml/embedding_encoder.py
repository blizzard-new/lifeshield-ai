from __future__ import annotations

import importlib
from typing import Any, Callable

try:
    import numpy as np
except Exception:  # pragma: no cover - dependency may be intentionally missing in fallback mode
    np = None  # type: ignore[assignment]

DEFAULT_EMBEDDING_MODEL_ID = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
_EPS = 1e-9

LogFn = Callable[..., None]


def _log(
    logger: LogFn | None,
    *,
    event: str,
    message: str,
    level: str = "info",
    detail: dict[str, Any] | None = None,
) -> None:
    if logger is None:
        return
    logger(
        stage="embedding_anomaly",
        event=event,
        message=message,
        source="embedding_encoder",
        level=level,
        detail=detail or {},
    )


class EmbeddingEncoder:
    def __init__(
        self,
        *,
        model_id: str = DEFAULT_EMBEDDING_MODEL_ID,
        max_length: int = 256,
        batch_size: int = 8,
    ) -> None:
        self.model_id = (model_id or DEFAULT_EMBEDDING_MODEL_ID).strip() or DEFAULT_EMBEDDING_MODEL_ID
        self.max_length = max(16, int(max_length))
        self.batch_size = max(1, int(batch_size))

        self._torch: Any | None = None
        self._auto_tokenizer: Any | None = None
        self._auto_model: Any | None = None
        self._device: Any | None = None
        self._tokenizer: Any | None = None
        self._model: Any | None = None
        self._load_attempted = False

        self.available = False
        self.notes = "encoder_not_loaded"
        self.device_name = "cpu"

    def _empty_matrix(self, rows: int) -> Any:
        if np is None:
            return []
        return np.zeros((max(0, int(rows)), 0), dtype=np.float32)

    def _ensure_backend(self) -> None:
        if self._torch is not None and self._auto_tokenizer is not None and self._auto_model is not None:
            return

        torch_mod = importlib.import_module("torch")
        transformers_mod = importlib.import_module("transformers")
        auto_tokenizer = getattr(transformers_mod, "AutoTokenizer", None)
        auto_model = getattr(transformers_mod, "AutoModel", None)
        if auto_tokenizer is None or auto_model is None:
            raise RuntimeError("transformers AutoTokenizer/AutoModel unavailable")

        self._torch = torch_mod
        self._auto_tokenizer = auto_tokenizer
        self._auto_model = auto_model

    def _ensure_model(self, logger: LogFn | None = None) -> bool:
        if self.available and self._tokenizer is not None and self._model is not None and self._torch is not None:
            return True
        if self._load_attempted and not self.available:
            return False

        self._load_attempted = True
        try:
            self._ensure_backend()
            assert self._torch is not None
            assert self._auto_model is not None
            assert self._auto_tokenizer is not None

            device_name = "cuda" if bool(self._torch.cuda.is_available()) else "cpu"
            self._device = self._torch.device(device_name)
            self.device_name = device_name
            self._tokenizer = self._auto_tokenizer.from_pretrained(self.model_id)
            self._model = self._auto_model.from_pretrained(self.model_id)
            self._model.to(self._device)
            self._model.eval()

            self.available = True
            self.notes = "encoder_ready"
            _log(
                logger,
                event="embedding_model_loaded",
                message="Embedding encoder model loaded successfully.",
                detail={"model_id": self.model_id, "device": self.device_name},
            )
            return True
        except Exception as exc:
            self.available = False
            self.notes = f"{exc.__class__.__name__}: {exc}"
            _log(
                logger,
                event="embedding_model_unavailable",
                message="Embedding encoder failed to load; fallback mode enabled.",
                level="warning",
                detail={"model_id": self.model_id, "error": self.notes},
            )
            return False

    def _mean_pool(self, token_embeddings: Any, attention_mask: Any) -> Any:
        assert self._torch is not None
        expanded_mask = attention_mask.unsqueeze(-1).expand(token_embeddings.size()).float()
        summed = (token_embeddings * expanded_mask).sum(dim=1)
        denom = expanded_mask.sum(dim=1).clamp(min=_EPS)
        return summed / denom

    def encode(self, texts: list[str], logger: LogFn | None = None) -> np.ndarray:
        normalized_rows = [str(text or "").strip() for text in (texts or [])]
        row_count = len(normalized_rows)
        if row_count == 0:
            return self._empty_matrix(0)

        if np is None:
            self.available = False
            self.notes = "numpy_not_available"
            _log(
                logger,
                event="embedding_numpy_missing",
                message="numpy is unavailable; embedding encoder fallback enabled.",
                level="warning",
            )
            return self._empty_matrix(row_count)

        if not self._ensure_model(logger=logger):
            return self._empty_matrix(row_count)

        assert self._torch is not None
        assert self._tokenizer is not None
        assert self._model is not None
        assert self._device is not None

        output_rows: list[Any] = []
        try:
            for start in range(0, row_count, self.batch_size):
                chunk = normalized_rows[start : start + self.batch_size]
                if not chunk:
                    continue
                chunk_inputs = [line if line else " " for line in chunk]
                encoded = self._tokenizer(
                    chunk_inputs,
                    padding=True,
                    truncation=True,
                    max_length=self.max_length,
                    return_tensors="pt",
                )
                encoded = {name: tensor.to(self._device) for name, tensor in encoded.items()}
                attention_mask = encoded.get("attention_mask")
                if attention_mask is None:
                    raise RuntimeError("attention_mask missing from tokenizer output")

                with self._torch.no_grad():
                    model_output = self._model(**encoded)
                    last_hidden_state = getattr(model_output, "last_hidden_state", None)
                    if last_hidden_state is None and isinstance(model_output, (tuple, list)) and model_output:
                        last_hidden_state = model_output[0]
                    if last_hidden_state is None:
                        raise RuntimeError("model output missing last_hidden_state")

                    pooled = self._mean_pool(last_hidden_state, attention_mask)
                    embeddings = self._torch.nn.functional.normalize(pooled, p=2, dim=1)
                output_rows.append(embeddings.detach().cpu().numpy().astype(np.float32))

            if not output_rows:
                return self._empty_matrix(row_count)
            return np.vstack(output_rows)
        except Exception as exc:
            self.available = False
            self.notes = f"{exc.__class__.__name__}: {exc}"
            _log(
                logger,
                event="embedding_encode_failed",
                message="Embedding inference failed; fallback mode enabled.",
                level="warning",
                detail={"model_id": self.model_id, "error": self.notes},
            )
            return self._empty_matrix(row_count)
