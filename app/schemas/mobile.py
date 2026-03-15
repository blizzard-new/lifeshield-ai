"""
Mobile / Shared API schemas
============================
供 Android App 與 Web 共用的 request / response Pydantic models。

端點對應：
  GET  /health              → HealthResponse
  POST /analyze/text        → TextAnalyzeRequest → AnalyzeResponse
  POST /analyze/image       → (multipart/form-data) → ImageAnalyzeResponse
  POST /analyze/audio       → (multipart/form-data) → AudioAnalyzeResponse
  POST /generate/elder-card → ElderCardRequest → ElderCardResponse           [stub]

錯誤回應（所有端點共用）→ ErrorResponse
"""
from __future__ import annotations

from pydantic import BaseModel, Field


# ─────────────────────────────────────────────────────────────────────────────
# Requests
# ─────────────────────────────────────────────────────────────────────────────

class TextAnalyzeRequest(BaseModel):
    """POST /analyze/text 請求。"""
    text: str = Field(
        ...,
        min_length=1,
        max_length=8000,
        description="欲分析的文字內容（不可為空）",
    )
    user_id: str | None = Field(
        None,
        description="（選填）使用者 user_id，用於儲存分析紀錄與高風險家人通知。由 /users/register 取得。",
    )

    model_config = {
        "json_schema_extra": {
            "example": {
                "text": "恭喜您中獎了！請點擊連結領取獎金，限時 24 小時。",
                "user_id": "optional-uuid",
            }
        }
    }


class ElderCardRequest(BaseModel):
    """POST /generate/elder-card 請求。"""
    text: str = Field(..., min_length=1, max_length=500, description="要顯示在長輩圖上的警告文字")
    risk_level: str = Field("high", description="風險等級，影響圖片配色：low / medium / high")
    label: str = Field("scam", description="風險類型，用於標題文字")

    model_config = {
        "json_schema_extra": {
            "example": {
                "text": "這則訊息疑似詐騙，請勿匯款！",
                "risk_level": "high",
                "label": "scam",
            }
        }
    }


# ─────────────────────────────────────────────────────────────────────────────
# Shared success response base
# ─────────────────────────────────────────────────────────────────────────────

class _AnalyzeBase(BaseModel):
    """所有分析回應的共同欄位（Android / Web 共用）。"""
    success: bool = True
    input_type: str = Field(..., description="輸入類型：text / image / audio")
    risk_level: str = Field(..., description="風險等級：low / medium / high")
    label: str = Field(
        ...,
        description="風險類型：scam / phishing / fake_news / investment / job / social",
    )
    score: float = Field(..., ge=0.0, le=1.0, description="風險分數 0.0–1.0")
    raw_text: str = Field(..., description="分析的原始文字（文字分析為輸入本身；圖片為 OCR 結果）")
    reason: list[str] = Field(default_factory=list, description="觸發風險判斷的具體原因清單")
    summary: str = Field(..., description="風險摘要（reason 的人類可讀版本）")
    advice: str = Field(..., description="給使用者的具體行動建議")
    guardian_notification_planned: bool = Field(
        False,
        description="高風險（risk_level=high）且使用者已設定家人時為 true，表示已進入家人通知流程",
    )


# ─────────────────────────────────────────────────────────────────────────────
# Success responses
# ─────────────────────────────────────────────────────────────────────────────

class AnalyzeResponse(_AnalyzeBase):
    """POST /analyze/text 回應。"""
    input_type: str = Field("text", description="固定為 text")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "input_type": "text",
                "risk_level": "high",
                "label": "scam",
                "score": 0.95,
                "raw_text": "恭喜您中獎了！請點擊連結領取獎金",
                "reason": ["疑似詐騙關鍵字：中獎", "包含誘導性連結"],
                "summary": "這段內容疑似詐騙，包含中獎誘導與不明連結",
                "advice": "請勿點擊連結，可撥打 165 反詐騙專線確認",
            }
        }
    }


class ImageAnalyzeResponse(_AnalyzeBase):
    """POST /analyze/image 回應。"""
    input_type: str = Field("image", description="固定為 image")
    ocr_text: str = Field(..., description="OCR 萃取文字（與 raw_text 相同，為 image 端點保留的欄位）")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "input_type": "image",
                "risk_level": "medium",
                "label": "phishing",
                "score": 0.81,
                "raw_text": "限時優惠 保證獲利 立即加入 VIP 群組",
                "ocr_text": "限時優惠 保證獲利 立即加入 VIP 群組",
                "reason": ["含高風險投資詞彙：保證獲利", "誘導加入私密群組"],
                "summary": "圖片內容疑似包含投資詐騙訊息",
                "advice": "請勿提供帳密或驗證碼，謹慎核實來源",
            }
        }
    }


class AudioAnalyzeResponse(_AnalyzeBase):
    """POST /analyze/audio 回應。"""
    input_type: str = Field("audio", description="固定為 audio")
    transcript: str = Field(..., description="語音辨識結果（繁體中文）")
    asr_language: str = Field("unknown", description="ASR 偵測到的原始語言代碼（zh / en / ...）")
    asr_provider: str = Field("faster-whisper", description="使用的 ASR 引擎名稱")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": True,
                "input_type": "audio",
                "transcript": "你好，我想詢問一下你們的投資方案，保證每月獲利二十趴？",
                "asr_language": "zh",
                "asr_provider": "faster-whisper",
                "risk_level": "high",
                "label": "investment",
                "score": 0.92,
                "raw_text": "你好，我想詢問一下你們的投資方案，保證每月獲利二十趴？",
                "reason": ["疑似保證獲利投資話術", "高報酬承諾"],
                "summary": "通話內容疑似包含投資詐騙話術",
                "advice": "請勿相信保證獲利承諾，可撥打 165 反詐騙專線確認",
            }
        }
    }


class ElderCardResponse(BaseModel):
    """POST /generate/elder-card 回應（stub，功能開發中）。"""
    success: bool = False
    input_type: str = "elder-card"
    error: str = "not_implemented"
    detail: str = "長輩圖生成功能開發中，敬請期待。"
    # 正式版會有：image_base64: str = ""


# ─────────────────────────────────────────────────────────────────────────────
# Health
# ─────────────────────────────────────────────────────────────────────────────

class HealthResponse(BaseModel):
    """GET /health 回應。"""
    success: bool = True
    message: str = "LifeShield AI backend is running"


# ─────────────────────────────────────────────────────────────────────────────
# Error response（所有端點共用）
# ─────────────────────────────────────────────────────────────────────────────

class ErrorResponse(BaseModel):
    """API 錯誤回應統一格式。"""
    success: bool = False
    error: str = Field(..., description="錯誤類型代碼，例如 empty_text / invalid_file_type / analysis_failed")
    detail: str = Field(default="", description="錯誤詳細說明")

    model_config = {
        "json_schema_extra": {
            "example": {
                "success": False,
                "error": "empty_text",
                "detail": "text 欄位不可為空或全空白",
            }
        }
    }


# ── 向下相容舊名稱（避免破壞已用 MobileAnalyzeResponse 的其他程式碼）──────────
MobileAnalyzeResponse = AnalyzeResponse
MobileImageAnalyzeResponse = ImageAnalyzeResponse
MobileErrorResponse = ErrorResponse
