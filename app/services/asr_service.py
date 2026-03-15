"""
ASR Service — faster-whisper 本地語音辨識
==========================================
使用本地 faster-whisper 模型（small）將音訊轉換為繁體中文文字。

依賴安裝：
  pip install faster-whisper
  pip install opencc-python-reimplemented

模型首次載入時會自動下載，存放於 ~/.cache/huggingface/hub/。
CPU 推論使用 int8 量化，速度顯著快於 openai-whisper。
"""
from __future__ import annotations

import logging
import tempfile
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

# 支援的音訊副檔名（ffmpeg 原生支援）
SUPPORTED_EXTENSIONS = {".wav", ".mp3", ".m4a", ".ogg", ".flac", ".webm", ".mp4"}

# 模組層級快取（process 生命週期內只載入一次）
_whisper_model: Any = None
_whisper_model_size: str = ""


def _load_whisper_model(model_size: str = "small") -> Any:
    """懶載入 faster-whisper 模型（process 生命週期內只載入一次）。"""
    global _whisper_model, _whisper_model_size
    if _whisper_model is not None and _whisper_model_size == model_size:
        return _whisper_model
    try:
        from faster_whisper import WhisperModel  # type: ignore[import]
        logger.info("Loading faster-whisper model: %s (cpu / int8)", model_size)
        _whisper_model = WhisperModel(model_size, device="cpu", compute_type="int8")
        _whisper_model_size = model_size
        logger.info("faster-whisper model loaded: %s", model_size)
        return _whisper_model
    except ImportError as exc:
        raise RuntimeError(
            "faster-whisper 尚未安裝。請執行：\n"
            "  pip install faster-whisper"
        ) from exc


def _to_traditional_chinese(text: str) -> str:
    """將簡體中文轉換為繁體中文（Whisper 對中文預設輸出簡中）。"""
    try:
        from opencc import OpenCC  # type: ignore[import]
        cc = OpenCC("s2t")  # Simplified → Traditional
        return cc.convert(text)
    except ImportError:
        logger.warning(
            "opencc-python-reimplemented 尚未安裝，跳過繁簡轉換。"
            "請執行：pip install opencc-python-reimplemented"
        )
        return text


def transcribe_audio_bytes(
    audio_bytes: bytes,
    filename: str = "audio.wav",
    model_size: str = "small",
) -> dict[str, Any]:
    """
    將音訊 bytes 轉換為文字。

    Parameters
    ----------
    audio_bytes : bytes
        音訊檔案的原始位元組。
    filename : str
        原始檔名（用於推斷副檔名）。
    model_size : str
        faster-whisper 模型大小（tiny / base / small / medium / large-v3）。

    Returns
    -------
    dict
        {
            "text":         str,   # 繁體中文轉錄結果
            "language":     str,   # 偵測到的原始語言（zh / en / ...）
            "segments":     list,  # 分段資訊（含 start / end / text）
            "asr_provider": str,   # 固定為 "faster-whisper"
        }

    Raises
    ------
    RuntimeError
        faster-whisper 未安裝或模型載入失敗時。
    ValueError
        音訊 bytes 為空時。
    """
    if not audio_bytes:
        raise ValueError("音訊資料為空，無法進行語音辨識")

    # 決定暫存檔副檔名
    suffix = Path(filename).suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        suffix = ".wav"  # fallback

    model = _load_whisper_model(model_size)

    # 寫入暫存檔，faster-whisper 需要實際檔案路徑
    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as tmp:
        tmp.write(audio_bytes)
        tmp_path = tmp.name

    try:
        # faster-whisper 回傳 (generator, TranscriptionInfo)
        segments_gen, info = model.transcribe(
            tmp_path,
            language=None,    # 自動偵測語言
            task="transcribe",
            beam_size=5,
        )
        # segments 是 generator，需一次性消費
        segment_list = list(segments_gen)
    finally:
        try:
            Path(tmp_path).unlink(missing_ok=True)
        except Exception:
            pass

    raw_text = "".join(seg.text for seg in segment_list).strip()
    detected_language: str = (info.language if info else None) or "unknown"

    # 若偵測到中文，轉換為繁體
    if detected_language in {"zh", "chinese"}:
        raw_text = _to_traditional_chinese(raw_text)

    return {
        "text": raw_text,
        "language": detected_language,
        "segments": [
            {"start": s.start, "end": s.end, "text": s.text}
            for s in segment_list
        ],
        "asr_provider": "faster-whisper",
    }
