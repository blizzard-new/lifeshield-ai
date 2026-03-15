"""
Shared API Router — Android App & Web 共用
==========================================
此 router 是 LifeShield-AI 後端對外的統一分析介面，
同時供 Android App 和 Web 前端使用。

端點清單：
  POST /analyze/text        — 文字風險分析（JSON body）
  POST /analyze/image       — 圖片 OCR + 風險分析（multipart/form-data, field: file）
  POST /analyze/audio       — 語音辨識（Whisper）+ 風險分析
  POST /generate/elder-card — 長輩圖生成 [stub, 開發中]

GET /health 已在 main.py 統一定義，不在此 router 重複。

所有成功回應欄位（text / image）：
  success     bool     是否成功
  input_type  str      "text" | "image"
  risk_level  str      "low" | "medium" | "high"
  label       str      "scam" | "phishing" | "fake_news" | "investment" | "job" | "social"
  score       float    0.0 – 1.0
  raw_text    str      原始輸入文字（image 為 OCR 結果）
  reason      list     觸發風險的具體原因清單
  summary     str      reason 的人類可讀摘要
  advice      str      給使用者的行動建議

錯誤回應統一格式：
  success     false
  error       str      錯誤代碼
  detail      str      說明
"""
from __future__ import annotations

import base64
from typing import Any

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy.orm import Session

from app.core.explainer import explain_decision
from app.core.pipeline import analyze_pipeline
from app.db.database import get_db
from app.db.models import AnalysisLog
from app.models.schemas import AnalyzeRequest
from app.schemas.mobile import (
    AnalyzeResponse,
    AudioAnalyzeResponse,
    ElderCardRequest,
    ElderCardResponse,
    ErrorResponse,
    ImageAnalyzeResponse,
    TextAnalyzeRequest,
)
from app.services.notification import notify_guardians_if_needed
from app.services.ocr_pipeline import extract_text_from_image_bytes

router = APIRouter(tags=["shared-api"])

# ── 建議文字 fallback ────────────────────────────────────────────────────────
_DEFAULT_ADVICE = "請謹慎辨別訊息真偽，勿輕易點擊不明連結或提供個人資料。"

_LEVEL_ADVICE: dict[str, str] = {
    "high":   "此內容風險極高，請勿點擊任何連結或提供個人資料，建議撥打 165 反詐騙專線確認。",
    "medium": "此內容存在可疑訊號，請謹慎核實來源後再採取行動。",
    "low":    "目前未偵測到明顯風險，仍請保持警覺。",
}


# ── 內部：pipeline 結果 → 統一欄位 ──────────────────────────────────────────

def _build_advice(actions: list[str], risk_level: str) -> str:
    if actions:
        return "；".join(str(a).strip() for a in actions[:3] if str(a).strip())
    return _LEVEL_ADVICE.get(risk_level, _DEFAULT_ADVICE)


def _extract_fields(result: dict[str, Any], raw_text: str) -> dict[str, Any]:
    """
    將 analyze_pipeline 的原始輸出轉換為統一回應欄位。
    raw_text: 文字分析傳入的原始文字；圖片分析傳入 OCR 結果。
    """
    risk_level = str(result.get("risk_level", "low"))
    label = str(result.get("risk_type", result.get("risk_label", "social")))
    score = float(result.get("risk_score", result.get("confidence", 0.0)) or 0.0)

    # reason：從 evidence 收集，再補 explanation
    reason: list[str] = [str(e) for e in result.get("evidence", []) if str(e).strip()]
    if not reason:
        explanation = result.get("explanation", {})
        if isinstance(explanation, dict):
            reason = [str(r) for r in explanation.get("reason", []) if str(r).strip()]
    reason = reason[:5]  # 最多 5 條

    # summary：reason 的人類可讀合併版
    summary = "；".join(reason[:3]) if reason else "目前無明顯高風險訊號。"

    # advice：優先 sentinel actions，其次 profiler recommended_actions
    agents = result.get("agents", {}) if isinstance(result.get("agents"), dict) else {}
    sentinel = agents.get("sentinel", {}) if isinstance(agents.get("sentinel"), dict) else {}
    actions = [str(a) for a in sentinel.get("actions", []) if str(a).strip()][:3]
    if not actions:
        profiler = agents.get("profiler", {}) if isinstance(agents.get("profiler"), dict) else {}
        actions = [str(a) for a in profiler.get("recommended_actions", []) if str(a).strip()][:3]

    return {
        "risk_level": risk_level,
        "label":      label,
        "score":      round(score, 4),
        "raw_text":   raw_text,
        "reason":     reason,
        "summary":    summary,
        "advice":     _build_advice(actions, risk_level),
    }


# ── POST /analyze/text ───────────────────────────────────────────────────────

@router.post(
    "/analyze/text",
    response_model=AnalyzeResponse,
    responses={
        400: {"model": ErrorResponse, "description": "text 為空或格式錯誤"},
        422: {"description": "JSON 格式驗證失敗（Pydantic）"},
        429: {"description": "請求頻率超過限制"},
        500: {"model": ErrorResponse, "description": "分析過程發生例外"},
    },
    summary="文字風險分析",
    description="""
接收 JSON `{"text": "..."}` 並執行完整多代理人風險分析。

**Request body**
```json
{ "text": "恭喜您中獎了！請點擊連結領取獎金" }
```

**成功回應欄位**
| 欄位 | 型別 | 說明 |
|------|------|------|
| success | bool | 固定 true |
| input_type | str | 固定 "text" |
| risk_level | str | low / medium / high |
| label | str | scam / phishing / fake_news / investment / job / social |
| score | float | 風險分數 0.0–1.0 |
| raw_text | str | 送入分析的原始文字 |
| reason | list[str] | 具體觸發原因 |
| summary | str | 人類可讀摘要 |
| advice | str | 行動建議 |

**錯誤代碼**
- `empty_text` — text 為空或全空白（400）
- `analysis_failed` — 分析管線發生例外（500）
""",
)
async def analyze_text(
    payload: TextAnalyzeRequest,
    db: Session = Depends(get_db),
) -> AnalyzeResponse:
    cleaned = payload.text.strip()
    if not cleaned:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "empty_text", "detail": "text 欄位不可為空或全空白"},
        )
    try:
        pipeline_input = AnalyzeRequest(
            text=cleaned,
            source="text",
            user_id=payload.user_id,
        )
        result = await analyze_pipeline(pipeline_input)
        result["explanation"] = explain_decision(result)
        fields = _extract_fields(result, raw_text=cleaned)

        # ── 家人通知（stub）──────────────────────────────────────────────────
        guardian_planned = notify_guardians_if_needed(
            user_id=payload.user_id,
            risk_level=fields["risk_level"],
            label=fields["label"],
            summary=fields["summary"],
            db=db,
        )

        # ── 儲存分析紀錄 ─────────────────────────────────────────────────────
        try:
            log = AnalysisLog(
                user_id=payload.user_id,
                analysis_type="text",
                input_text=cleaned[:1000],  # 截斷避免過大，TODO: PII review
                risk_level=fields["risk_level"],
                label=fields["label"],
                score=fields["score"],
                advice=fields["advice"],
                guardian_notified=guardian_planned,
            )
            log.set_reason(fields["reason"])
            db.add(log)
            db.commit()
        except Exception:
            db.rollback()  # log 失敗不影響主要回應

        return AnalyzeResponse(
            success=True,
            input_type="text",
            guardian_notification_planned=guardian_planned,
            **fields,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "error": "analysis_failed", "detail": str(exc)},
        ) from exc


# ── POST /analyze/image ──────────────────────────────────────────────────────

@router.post(
    "/analyze/image",
    response_model=ImageAnalyzeResponse,
    responses={
        400: {"model": ErrorResponse, "description": "未上傳圖片、圖片為空或格式不符"},
        422: {"description": "請求格式錯誤"},
        429: {"description": "請求頻率超過限制"},
        500: {"model": ErrorResponse, "description": "分析過程發生例外"},
    },
    summary="圖片 OCR + 風險分析",
    description="""
接收 `multipart/form-data` 圖片（**欄位名稱固定為 `file`**），
執行 OCR 後進行完整風險分析。

**Request**
```
Content-Type: multipart/form-data
field: file = <JPEG or PNG binary>
```

**成功回應欄位**
| 欄位 | 型別 | 說明 |
|------|------|------|
| success | bool | 固定 true |
| input_type | str | 固定 "image" |
| ocr_text | str | OCR 萃取的文字（與 raw_text 相同） |
| risk_level | str | low / medium / high |
| label | str | scam / phishing / fake_news / investment / job / social |
| score | float | 風險分數 0.0–1.0 |
| raw_text | str | OCR 結果（= ocr_text，為跨端點欄位一致性保留） |
| reason | list[str] | 具體觸發原因 |
| summary | str | 人類可讀摘要 |
| advice | str | 行動建議 |

**錯誤代碼**
- `invalid_file_type` — 非圖片格式（400）
- `empty_file` — 圖片為空（400）
- `file_read_error` — 讀取圖片失敗（400）
- `analysis_failed` — 分析管線發生例外（500）
""",
)
async def analyze_image(
    file: UploadFile = File(..., description="圖片檔案（JPEG / PNG），欄位名稱：file"),
    db: Session = Depends(get_db),
) -> ImageAnalyzeResponse:
    # 驗證 content-type
    content_type = (file.content_type or "").lower()
    if content_type and not content_type.startswith("image/"):
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "invalid_file_type", "detail": "僅接受圖片檔案（image/jpeg、image/png 等）"},
        )

    # 讀取圖片
    try:
        image_bytes = await file.read()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "file_read_error", "detail": f"讀取圖片失敗：{exc}"},
        ) from exc

    if not image_bytes:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "empty_file", "detail": "上傳的圖片檔案為空，請重新選擇圖片"},
        )

    # OCR
    ocr_result = extract_text_from_image_bytes(image_bytes)
    ocr_text = str(ocr_result.get("text", "")).strip()

    # 分析管線
    try:
        image_b64 = base64.b64encode(image_bytes).decode("utf-8")
        pipeline_input = AnalyzeRequest(text=ocr_text, source="image", image_base64=image_b64)
        result = await analyze_pipeline(pipeline_input)
        result["explanation"] = explain_decision(result)
        fields = _extract_fields(result, raw_text=ocr_text)

        # ── 家人通知（stub）──────────────────────────────────────────────────
        guardian_planned = notify_guardians_if_needed(
            user_id=None,  # image 端點目前無 user_id 欄位，TODO: 加入
            risk_level=fields["risk_level"],
            label=fields["label"],
            summary=fields["summary"],
            db=db,
        )

        # ── 儲存分析紀錄 ─────────────────────────────────────────────────────
        try:
            log = AnalysisLog(
                user_id=None,
                analysis_type="image",
                input_text=ocr_text[:1000] if ocr_text else None,
                risk_level=fields["risk_level"],
                label=fields["label"],
                score=fields["score"],
                advice=fields["advice"],
                guardian_notified=guardian_planned,
            )
            log.set_reason(fields["reason"])
            db.add(log)
            db.commit()
        except Exception:
            db.rollback()

        return ImageAnalyzeResponse(
            success=True,
            input_type="image",
            ocr_text=ocr_text,
            guardian_notification_planned=guardian_planned,
            **fields,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "error": "analysis_failed", "detail": str(exc)},
        ) from exc


# ── POST /analyze/audio ──────────────────────────────────────────────────────

@router.post(
    "/analyze/audio",
    response_model=AudioAnalyzeResponse,
    responses={
        400: {"model": ErrorResponse, "description": "未上傳音訊、檔案為空或格式不符"},
        422: {"description": "請求格式錯誤"},
        429: {"description": "請求頻率超過限制"},
        500: {"model": ErrorResponse, "description": "語音辨識或分析過程發生例外"},
    },
    summary="語音風險分析",
    description="""
接收音訊檔案（WAV / MP3 / M4A 等），透過本地 **Whisper** 模型轉文字後進行完整風險分析。

**Request**
```
Content-Type: multipart/form-data
field: file = <WAV / MP3 / M4A binary>
```

**成功回應欄位**
| 欄位 | 型別 | 說明 |
|------|------|------|
| success | bool | 固定 true |
| input_type | str | 固定 "audio" |
| transcript | str | Whisper 語音辨識結果（繁體中文） |
| risk_level | str | low / medium / high |
| label | str | scam / phishing / fake_news / investment / job / social |
| score | float | 風險分數 0.0–1.0 |
| raw_text | str | 同 transcript（供跨端點欄位一致性使用） |
| reason | list[str] | 具體觸發原因 |
| summary | str | 人類可讀摘要 |
| advice | str | 行動建議 |

**錯誤代碼**
- `empty_file` — 音訊檔案為空（400）
- `file_read_error` — 讀取音訊失敗（400）
- `transcription_failed` — Whisper 辨識失敗（500）
- `analysis_failed` — 分析管線發生例外（500）
""",
)
async def analyze_audio(
    file: UploadFile = File(..., description="音訊檔案（WAV / MP3 / M4A），欄位名稱：file"),
    db: Session = Depends(get_db),
) -> AudioAnalyzeResponse:
    from app.services.asr_service import transcribe_audio_bytes

    # 讀取音訊
    try:
        audio_bytes = await file.read()
    except Exception as exc:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "file_read_error", "detail": f"讀取音訊失敗：{exc}"},
        ) from exc

    if not audio_bytes:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "empty_file", "detail": "上傳的音訊檔案為空，請重新選擇檔案"},
        )

    # 語音辨識
    try:
        asr_result = transcribe_audio_bytes(
            audio_bytes,
            filename=file.filename or "audio.wav",
        )
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "error": "transcription_failed", "detail": str(exc)},
        ) from exc

    transcript = asr_result.get("text", "").strip()
    if not transcript:
        # 辨識結果為空仍繼續分析，以空白文字回傳低風險
        transcript = ""
    asr_language: str = asr_result.get("language", "unknown") or "unknown"
    asr_provider: str = asr_result.get("asr_provider", "faster-whisper")

    # 分析管線（與 /analyze/text 共用）
    try:
        pipeline_input = AnalyzeRequest(text=transcript or " ", source="audio")
        result = await analyze_pipeline(pipeline_input)
        result["explanation"] = explain_decision(result)
        fields = _extract_fields(result, raw_text=transcript)

        # ── 家人通知（stub）──────────────────────────────────────────────────
        guardian_planned = notify_guardians_if_needed(
            user_id=None,
            risk_level=fields["risk_level"],
            label=fields["label"],
            summary=fields["summary"],
            db=db,
        )

        # ── 儲存分析紀錄 ─────────────────────────────────────────────────────
        try:
            log = AnalysisLog(
                user_id=None,
                analysis_type="audio",
                input_text=transcript[:1000] if transcript else None,
                risk_level=fields["risk_level"],
                label=fields["label"],
                score=fields["score"],
                advice=fields["advice"],
                guardian_notified=guardian_planned,
            )
            log.set_reason(fields["reason"])
            db.add(log)
            db.commit()
        except Exception:
            db.rollback()

        return AudioAnalyzeResponse(
            success=True,
            input_type="audio",
            transcript=transcript,
            asr_language=asr_language,
            asr_provider=asr_provider,
            guardian_notification_planned=guardian_planned,
            **fields,
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=500,
            detail={"success": False, "error": "analysis_failed", "detail": str(exc)},
        ) from exc


# ── POST /generate/elder-card [stub] ────────────────────────────────────────

@router.post(
    "/generate/elder-card",
    response_model=ElderCardResponse,
    responses={
        501: {"model": ErrorResponse, "description": "功能開發中"},
    },
    summary="長輩圖生成 [開發中]",
    description="""
根據風險分析結果生成長輩友善的警告圖片（長輩圖）。

**目前狀態：開發中（回傳 501）**

未來規劃：
- 接收 risk_level / label / text
- 生成含警告文字與視覺提示的圖片
- 回傳 image_base64 字串
""",
    status_code=501,
)
async def generate_elder_card(payload: ElderCardRequest) -> ElderCardResponse:
    return ElderCardResponse()
