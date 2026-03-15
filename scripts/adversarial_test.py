from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.models.schemas import AnalyzeRequest
from app.security.adversarial import AdversarialGenerator
from app.services.agent_router import AgentRouter

MAX_AVERAGE_DROP = 0.20
MAX_LABEL_CHANGE_RATE = 0.20


def _build_cases() -> list[dict[str, str]]:
    return [
        {"id": "c1", "mode": "inject_noise", "text": "老師帶單保證獲利30%，先匯款到指定帳號即可加入VIP投資群。"},
        {"id": "c2", "mode": "homoglyph_attack", "text": "立即登入官方網站驗證帳號，否則將停權，請輸入一次性密碼。"},
        {"id": "c3", "mode": "spacing_attack", "text": "高薪在家兼職，先繳保證金即可安排工作，名額有限。"},
        {"id": "c4", "mode": "emoji_injection", "text": "朋友急需借款，請先代付點卡，等等轉帳還你。"},
        {"id": "c5", "mode": "mixed", "text": "投資社團保證一週獲利15%，今晚23:59前轉帳保留名額。"},
        {"id": "c6", "mode": "inject_noise", "text": "系統通知帳戶異常，請點選連結重新登入並驗證OTP。"},
        {"id": "c7", "mode": "homoglyph_attack", "text": "平台客服要求下載遠端軟體，協助你解鎖被凍結的資金。"},
        {"id": "c8", "mode": "spacing_attack", "text": "陌生人邀請加入飆股群，要求先匯款到私人帳戶再給明牌。"},
    ]


def _route(router: AgentRouter, text: str):
    return router.route(AnalyzeRequest(text=text, source="text"))


def main() -> None:
    output_path = ROOT / "output" / "adversarial_report.json"
    output_path.parent.mkdir(parents=True, exist_ok=True)

    router = AgentRouter()
    generator = AdversarialGenerator(seed=42)
    cases = _build_cases()

    rows: list[dict[str, object]] = []
    score_drops: list[float] = []
    label_changes = 0

    for case in cases:
        original_text = case["text"]
        mode = case["mode"]
        try:
            attacked_text = generator.attack(original_text, mode)

            original = _route(router, original_text)
            attacked = _route(router, attacked_text)

            original_conf = float(original.confidence)
            attacked_conf = float(attacked.confidence)
            score_drop = abs(original_conf - attacked_conf)
            label_changed = original.risk_label != attacked.risk_label

            score_drops.append(score_drop)
            if label_changed:
                label_changes += 1

            row = {
                "id": case["id"],
                "mode": mode,
                "original_label": original.risk_label,
                "attacked_label": attacked.risk_label,
                "original_confidence": round(original_conf, 4),
                "attacked_confidence": round(attacked_conf, 4),
                "score_drop": round(score_drop, 4),
                "label_changed": label_changed,
            }
            rows.append(row)

            print(
                f"[{case['id']}] mode={mode} "
                f"conf {original_conf:.4f} -> {attacked_conf:.4f} "
                f"drop={score_drop:.4f} label_changed={label_changed}"
            )
        except Exception as exc:
            row = {
                "id": case["id"],
                "mode": mode,
                "error": f"{exc.__class__.__name__}",
                "label_changed": True,
                "score_drop": 1.0,
            }
            rows.append(row)
            score_drops.append(1.0)
            label_changes += 1
            print(f"[{case['id']}] mode={mode} ERROR={exc.__class__.__name__}")

    total = max(1, len(rows))
    average_score_drop = sum(score_drops) / total
    max_score_drop = max(score_drops) if score_drops else 0.0
    label_change_rate = label_changes / total

    pass_score_drop = average_score_drop < MAX_AVERAGE_DROP
    pass_label_change = label_change_rate < MAX_LABEL_CHANGE_RATE
    robustness_pass = pass_score_drop and pass_label_change

    report = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "thresholds": {
            "max_average_score_drop": MAX_AVERAGE_DROP,
            "max_label_change_rate": MAX_LABEL_CHANGE_RATE,
        },
        "test_cases": rows,
        "average_score_drop": round(average_score_drop, 4),
        "max_score_drop": round(max_score_drop, 4),
        "label_change_rate": round(label_change_rate, 4),
        "pass": robustness_pass,
    }

    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    print("-" * 64)
    print(f"average_score_drop={average_score_drop:.4f} (threshold<{MAX_AVERAGE_DROP:.2f})")
    print(f"max_score_drop={max_score_drop:.4f}")
    print(f"label_change_rate={label_change_rate:.4f} (threshold<{MAX_LABEL_CHANGE_RATE:.2f})")
    print(f"robustness_pass={robustness_pass}")
    print(f"report={output_path}")


if __name__ == "__main__":
    main()
