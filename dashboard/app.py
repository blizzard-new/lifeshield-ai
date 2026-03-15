from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if "app" in sys.modules and not hasattr(sys.modules["app"], "__path__"):
    del sys.modules["app"]

from app.core.pipeline import analyze_pipeline
from app.models.schemas import AnalyzeRequest


def _url_risk_score(sentinel: dict[str, Any]) -> float:
    signals = sentinel.get("signals", {}) if isinstance(sentinel.get("signals"), dict) else {}
    url_scan = signals.get("url_scan", {}) if isinstance(signals.get("url_scan"), dict) else {}
    overall = str(url_scan.get("overall", "unknown")).lower()
    if overall == "malicious":
        return 1.0
    if overall == "suspicious":
        return 0.7
    if overall == "safe":
        return 0.1
    return 0.3


def _investment_keyword_score(sentinel: dict[str, Any]) -> float:
    signals = sentinel.get("signals", {}) if isinstance(sentinel.get("signals"), dict) else {}
    classifier = signals.get("classifier", {}) if isinstance(signals.get("classifier"), dict) else {}
    keywords = classifier.get("matched_keywords", []) if isinstance(classifier.get("matched_keywords"), list) else []
    investment_terms = {"投資", "保證獲利", "獲利", "入金", "匯款", "vip", "roi"}
    hits = [k for k in keywords if str(k).strip().lower() in {t.lower() for t in investment_terms}]
    return min(1.0, 0.25 * len(hits))


def _fact_mismatch_score(verifier: dict[str, Any]) -> float:
    verdict = verifier.get("verdict", {}) if isinstance(verifier.get("verdict"), dict) else {}
    label = str(verdict.get("label", "unknown")).lower()
    conf = float(verdict.get("confidence", 0.0) or 0.0)
    if label == "scam":
        return min(1.0, conf)
    if label == "suspicious":
        return min(1.0, conf * 0.8)
    if label == "safe":
        return min(1.0, conf * 0.15)
    return min(1.0, conf * 0.4)


def _image_risk_score(sentinel: dict[str, Any]) -> float:
    signals = sentinel.get("signals", {}) if isinstance(sentinel.get("signals"), dict) else {}
    image = signals.get("image_signal_agent", {}) if isinstance(signals.get("image_signal_agent"), dict) else {}
    return max(0.0, min(1.0, float(image.get("image_risk_score", 0.0) or 0.0)))


def _render_radar(scores: dict[str, float]) -> None:
    categories = list(scores.keys())
    values = [scores[k] for k in categories]
    try:
        import plotly.graph_objects as go

        fig = go.Figure()
        fig.add_trace(
            go.Scatterpolar(
                r=values + [values[0]],
                theta=categories + [categories[0]],
                fill="toself",
                name="Risk Signals",
            )
        )
        fig.update_layout(
            polar={"radialaxis": {"visible": True, "range": [0, 1]}},
            showlegend=False,
            margin=dict(l=30, r=30, t=30, b=30),
        )
        st.plotly_chart(fig, use_container_width=True)
    except Exception:
        st.bar_chart(scores)


def _render_timeline(result: dict[str, Any]) -> None:
    logs = result.get("decision_log", []) if isinstance(result.get("decision_log"), list) else []
    rows: list[dict[str, Any]] = []
    final_score = float(result.get("risk_score", result.get("confidence", 0.0)) or 0.0)
    if not logs:
        rows = [{"step": 1, "score": final_score}]
    else:
        for idx, row in enumerate(logs, start=1):
            if not isinstance(row, dict):
                continue
            detail = row.get("detail", {}) if isinstance(row.get("detail"), dict) else {}
            score = float(detail.get("risk_score", final_score) or final_score)
            rows.append({"step": idx, "score": score})
    try:
        import pandas as pd

        df = pd.DataFrame(rows)
        st.line_chart(df.set_index("step")["score"], height=240)
    except Exception:
        st.write(rows)


async def _analyze(text: str, url: str) -> dict[str, Any]:
    payload = AnalyzeRequest(text=text, url=url or None, source="text")
    return await analyze_pipeline(payload)


def main() -> None:
    st.set_page_config(page_title="LifeShield Risk Radar", layout="wide")
    st.title("LifeShield AI Dashboard")
    st.caption("Risk Radar / Timeline / Confidence")

    if "result" not in st.session_state:
        st.session_state["result"] = None

    text = st.text_area("Input Text", height=160)
    url = st.text_input("URL (optional)")

    if st.button("Analyze", type="primary", use_container_width=True):
        if not text.strip() and not url.strip():
            st.warning("Please provide text or URL.")
        else:
            with st.spinner("Analyzing..."):
                import asyncio

                st.session_state["result"] = asyncio.run(_analyze(text.strip(), url.strip()))

    result = st.session_state.get("result")
    if not isinstance(result, dict):
        st.info("No analysis yet.")
        return

    agents = result.get("agents", {}) if isinstance(result.get("agents"), dict) else {}
    sentinel = agents.get("sentinel", {}) if isinstance(agents.get("sentinel"), dict) else {}
    verifier = agents.get("verifier", {}) if isinstance(agents.get("verifier"), dict) else {}

    st.markdown("## Risk Radar")
    signal_scores = {
        "url risk": _url_risk_score(sentinel),
        "investment keyword": _investment_keyword_score(sentinel),
        "fact mismatch": _fact_mismatch_score(verifier),
        "image risk": _image_risk_score(sentinel),
    }

    col1, col2 = st.columns([2, 1], gap="large")
    with col1:
        _render_radar(signal_scores)
    with col2:
        confidence = float(result.get("risk_score", result.get("confidence", 0.0)) or 0.0)
        st.metric("Confidence score", f"{confidence:.2%}")
        st.metric("Risk level", str(result.get("risk_level", "unknown")))
        st.metric("Risk type", str(result.get("risk_type", result.get("risk_label", "unknown"))))

    st.markdown("## Timeline")
    _render_timeline(result)

    st.markdown("## Signals")
    st.json({k: round(v, 4) for k, v in signal_scores.items()})


if __name__ == "__main__":
    main()
