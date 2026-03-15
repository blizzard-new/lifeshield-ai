from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.ml.anomaly_detector import get_embedding_anomaly_detector


def _render_result(label: str, text: str, payload: dict[str, object]) -> None:
    print(f"[{label}] text: {text}")
    print(
        json.dumps(
            {
                "available": payload.get("available", False),
                "predicted_cluster": payload.get("predicted_cluster", "unknown"),
                "anomaly_score": payload.get("anomaly_score", 0.0),
                "similarities": payload.get("similarities", {}),
                "model_id": payload.get("model_id", ""),
                "notes": payload.get("notes", ""),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    print("-" * 60)


def main() -> None:
    detector = get_embedding_anomaly_detector()

    if len(sys.argv) >= 3:
        normal_text = str(sys.argv[1]).strip()
        scam_text = str(sys.argv[2]).strip()
    else:
        normal_text = "物流通知：您的包裹已到店，請於七日內憑取貨碼領取。"
        scam_text = "客服退款要我先轉帳並提供OTP驗證碼，還要點連結登入。"

    normal_result = detector.detect(normal_text)
    scam_result = detector.detect(scam_text)

    _render_result("NORMAL", normal_text, normal_result)
    _render_result("SCAM", scam_text, scam_result)

    try:
        normal_score = float(normal_result.get("anomaly_score", 0.0) or 0.0)
    except Exception:
        normal_score = 0.0
    try:
        scam_score = float(scam_result.get("anomaly_score", 0.0) or 0.0)
    except Exception:
        scam_score = 0.0

    print(
        json.dumps(
            {
                "score_gap_abs": round(abs(scam_score - normal_score), 4),
                "normal_cluster": normal_result.get("predicted_cluster", "unknown"),
                "scam_cluster": scam_result.get("predicted_cluster", "unknown"),
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
