from __future__ import annotations

from pathlib import Path
from typing import Any

import streamlit as st

from app.utils.jsonl import read_jsonl
from app.utils.pii_redact import redact_pii
from dashboard.i18n import t
from dashboard.utils_html import is_safe_http_url, safe_text


def _to_table(rows: list[dict[str, Any]]) -> Any:
    try:
        import pandas as pd

        return pd.DataFrame(rows)
    except Exception:
        return rows


def _show_table(rows: list[dict[str, Any]]) -> None:
    st.dataframe(_to_table(rows), use_container_width=True, hide_index=True)


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _redact_value(v) for k, v in value.items()}
    return value


def _risk_level_text(risk_level: str) -> str:
    normalized = (risk_level or "").strip().lower()
    if normalized == "high":
        return t("summary.level.high")
    if normalized == "medium":
        return t("summary.level.medium")
    return t("summary.level.low")


def _conclusion_sentence(risk_level: str) -> str:
    normalized = (risk_level or "").strip().lower()
    if normalized == "high":
        return t("summary.sentence.high")
    if normalized == "medium":
        return t("summary.sentence.medium")
    return t("summary.sentence.low")


def render_sentinel_signal_cards(result: dict[str, Any]) -> None:
    signals = result.get("signals", {}) if isinstance(result.get("signals"), dict) else {}

    st.markdown("### Sentinel Classifier")
    clf = signals.get("classifier", {}) if isinstance(signals.get("classifier"), dict) else {}
    confidence = float(clf.get("confidence", 0.0) or 0.0)
    clf_label = str(clf.get("label", "unknown") or "unknown")
    keywords = clf.get("matched_keywords", []) if isinstance(clf.get("matched_keywords"), list) else []

    c1, c2 = st.columns(2)
    with c1:
        st.metric("Confidence", f"{confidence:.2%}")
    with c2:
        st.metric("Label", clf_label)

    if keywords:
        st.caption("Keywords")
        st.write(", ".join(str(k) for k in keywords[:10]))

    st.markdown("### URL Scan")
    url_scan = signals.get("url_scan", {}) if isinstance(signals.get("url_scan"), dict) else {}
    url_rows = url_scan.get("urls", []) if isinstance(url_scan.get("urls"), list) else []
    if url_rows:
        rows: list[dict[str, Any]] = []
        for item in url_rows:
            if not isinstance(item, dict):
                continue
            rows.append(
                {
                    "url": str(item.get("url", "") or ""),
                    "status": str(item.get("status", "unknown") or "unknown"),
                    "vendor": str(item.get("vendor", "") or ""),
                    "detail": str(item.get("detail", "") or ""),
                }
            )
        _show_table(rows)
        st.caption(f"overall: {str(url_scan.get('overall', 'unknown') or 'unknown')}")
    else:
        st.info("No URL scan results.")

    with st.expander("OCR signals", expanded=False):
        ocr = signals.get("ocr", {}) if isinstance(signals.get("ocr"), dict) else {}
        ocr_text = str(ocr.get("text", "") or "").strip()
        if ocr_text:
            st.code(redact_pii(ocr_text)[:1200])
        else:
            st.info("No OCR text.")

        debug = ocr.get("debug", {}) if isinstance(ocr.get("debug"), dict) else {}
        if debug:
            st.json(_redact_value(debug))

    st.markdown("### CLIP")
    clip = signals.get("clip", {}) if isinstance(signals.get("clip"), dict) else {}
    clip_labels = clip.get("labels", []) if isinstance(clip.get("labels"), list) else []
    if not clip_labels:
        st.info("No CLIP labels.")
    else:
        rows: list[dict[str, Any]] = []
        for item in clip_labels[:3]:
            if not isinstance(item, dict):
                continue
            rows.append(
                {
                    "label": str(item.get("label", "") or ""),
                    "score": float(item.get("score", 0.0) or 0.0),
                }
            )
        _show_table(rows)


def render_embedding_anomaly_card(result: dict[str, Any]) -> None:
    st.markdown("### Embedding Anomaly")

    payload = result.get("embedding_anomaly")
    if not isinstance(payload, dict):
        signals = result.get("signals", {}) if isinstance(result.get("signals"), dict) else {}
        payload = signals.get("embedding_anomaly") if isinstance(signals.get("embedding_anomaly"), dict) else {}
        if not payload and isinstance(signals.get("profiler"), dict):
            profiler_payload = signals.get("profiler", {})
            payload = (
                profiler_payload.get("embedding_anomaly")
                if isinstance(profiler_payload.get("embedding_anomaly"), dict)
                else {}
            )
    if not isinstance(payload, dict) or not payload:
        st.info("No embedding anomaly result.")
        return

    available = bool(payload.get("available", False))
    cluster = str(payload.get("predicted_cluster", "unknown") or "unknown")
    notes = str(payload.get("notes", "") or "").strip()
    model_id = str(payload.get("model_id", "") or "").strip()

    try:
        anomaly_score = float(payload.get("anomaly_score", 0.0) or 0.0)
    except Exception:
        anomaly_score = 0.0
    anomaly_score = max(0.0, min(100.0, anomaly_score))

    similarities = payload.get("similarities", {}) if isinstance(payload.get("similarities"), dict) else {}
    try:
        sim_normal = float(similarities.get("normal", 0.0) or 0.0)
    except Exception:
        sim_normal = 0.0
    try:
        sim_scam = float(similarities.get("scam", 0.0) or 0.0)
    except Exception:
        sim_scam = 0.0

    c1, c2, c3 = st.columns(3)
    with c1:
        st.metric("predicted_cluster", cluster)
    with c2:
        st.metric("anomaly_score", f"{anomaly_score:.2f}%")
    with c3:
        st.metric("available", "yes" if available else "no")

    st.progress(anomaly_score / 100.0)

    s1, s2 = st.columns(2)
    with s1:
        st.metric("similarity.normal", f"{sim_normal:.4f}")
    with s2:
        st.metric("similarity.scam", f"{sim_scam:.4f}")

    if not available:
        st.markdown(
            "<span style='background:rgba(248,81,73,0.12);color:#f85149;border:1px solid #f85149;"
            "border-radius:6px;padding:4px 10px;font-size:12px;font-weight:700;'>"
            "Embedding model unavailable (fallback)</span>",
            unsafe_allow_html=True,
        )

    meta: list[str] = []
    if model_id:
        meta.append(f"model: {model_id}")
    if notes:
        meta.append(f"notes: {notes}")
    if meta:
        st.caption(" | ".join(meta))


def render_summary(result: dict[str, Any], ui_mode: str = "senior") -> None:
    risk_level = str(result.get("risk_level", "low") or "low")
    risk_label = str(result.get("risk_label", "") or "")
    event_id = str(result.get("event_id", "") or "")

    st.markdown(f'<div class="ls-label">{t("summary.title")}</div>', unsafe_allow_html=True)

    if ui_mode == "senior":
        st.metric("Risk Level", _risk_level_text(risk_level))
        if risk_label:
            st.caption(risk_label)
        st.write(_conclusion_sentence(risk_level))
    else:
        c1, c2 = st.columns(2)
        with c1:
            st.metric(t("summary.level"), _risk_level_text(risk_level))
        with c2:
            st.metric(t("summary.label"), risk_label or "-")

    reasons = result.get("reasons", []) if isinstance(result.get("reasons"), list) else []
    if reasons:
        st.markdown(f'<div class="ls-label">{t("summary.reasons")}</div>', unsafe_allow_html=True)
        for idx, reason in enumerate(reasons[:5], start=1):
            st.write(f"{idx}. {str(reason)}")

    if event_id:
        st.caption(f"event_id: {event_id}")


def render_actions(result: dict[str, Any], ui_mode: str = "senior") -> None:
    actions = result.get("actions", []) if isinstance(result.get("actions"), list) else []
    st.markdown(f'<div class="ls-label">{t("actions.title")}</div>', unsafe_allow_html=True)
    if not actions:
        st.info(t("actions.empty"))
        return

    for idx, action in enumerate(actions[:5], start=1):
        st.write(f"{idx}. {redact_pii(str(action))}")


def _reference_links(signals: dict[str, Any]) -> list[str]:
    links: list[str] = []

    url_scan = signals.get("url_scan", {}) if isinstance(signals.get("url_scan"), dict) else {}
    for row in url_scan.get("urls", []) if isinstance(url_scan.get("urls"), list) else []:
        if isinstance(row, dict):
            val = str(row.get("url", "") or "").strip()
            if val:
                links.append(val)

    refs = signals.get("references", []) if isinstance(signals.get("references"), list) else []
    for row in refs:
        if isinstance(row, dict):
            val = str(row.get("url", "") or "").strip()
            if val:
                links.append(val)
        elif isinstance(row, str) and row.strip():
            links.append(row.strip())

    deduped: list[str] = []
    seen: set[str] = set()
    for item in links:
        if item in seen:
            continue
        seen.add(item)
        deduped.append(item)
    return deduped


def render_details(
    result: dict[str, Any],
    submitted_preview: str,
    ocr_debug: dict[str, Any] | None = None,
    audit_path: str | Path | None = None,
    ui_mode: str = "senior",
) -> None:
    signals = result.get("signals", {}) if isinstance(result.get("signals"), dict) else {}
    evidence = result.get("evidence", []) if isinstance(result.get("evidence"), list) else []
    links = _reference_links(signals)
    event_id = str(result.get("event_id", "") or "")

    with st.expander(t("details.title"), expanded=(ui_mode == "pro")):
        st.markdown(
            f'<div class="ls-label" style="margin-top:4px">{t("details.input_preview")}</div>',
            unsafe_allow_html=True,
        )
        st.code(redact_pii(submitted_preview)[:360] or t("details.input_preview_empty"), language="text")

        st.markdown(f'<div class="ls-label">{t("details.evidence")}</div>', unsafe_allow_html=True)
        if evidence:
            for idx, line in enumerate(evidence[:10], start=1):
                st.write(f"{idx}. {redact_pii(str(line))}")
        else:
            st.info(t("details.evidence_empty"))

        st.markdown(f'<div class="ls-label">{t("details.reference_links")}</div>', unsafe_allow_html=True)
        if links:
            for link in links[:10]:
                st.write(link)
        else:
            st.info(t("details.reference_links_empty"))

        if ocr_debug:
            st.markdown(f'<div class="ls-label">{t("details.ocr_debug")}</div>', unsafe_allow_html=True)
            st.json(_redact_value(ocr_debug))

        if event_id:
            st.caption(f"event_id: {event_id}")

        if audit_path:
            st.caption(f"audit: {audit_path}")


def render_result_panel(
    result: dict[str, Any],
    submitted_preview: str,
    ocr_debug: dict[str, Any] | None = None,
    audit_path: str | Path | None = None,
    ui_mode: str = "senior",
) -> None:
    render_summary(result=result, ui_mode=ui_mode)
    render_actions(result=result, ui_mode=ui_mode)
    render_details(
        result=result,
        submitted_preview=submitted_preview,
        ocr_debug=ocr_debug,
        audit_path=audit_path,
        ui_mode=ui_mode,
    )


def render_audit_panel(audit_path: str | Path, limit: int = 20) -> None:
    rows = read_jsonl(audit_path, limit=limit, newest_first=True)
    if not rows:
        st.info(t("audit.none"))
        return

    _LEVEL_STYLE: dict[str, tuple[str, str]] = {
        "high":   ("#f85149", "rgba(248,81,73,0.12)"),
        "medium": ("#d29922", "rgba(210,153,34,0.10)"),
        "low":    ("#3fb950", "rgba(63,185,80,0.10)"),
    }
    _HIGH_LABELS   = {"investment", "phishing", "scam"}
    _MEDIUM_LABELS = {"social", "job", "fake_news"}

    def _label_style(label: str) -> tuple[str, str]:
        l = label.lower()
        if l in _HIGH_LABELS:
            return "#f85149", "rgba(248,81,73,0.12)"
        if l in _MEDIUM_LABELS:
            return "#d29922", "rgba(210,153,34,0.10)"
        return "#8b949e", "rgba(139,148,158,0.10)"

    def _conf_style(conf: float) -> tuple[str, str]:
        if conf >= 0.80:
            return "#f85149", "rgba(248,81,73,0.12)"
        if conf >= 0.50:
            return "#d29922", "rgba(210,153,34,0.10)"
        return "#3fb950", "rgba(63,185,80,0.10)"

    # ?? 敶抵銵冽 ??
    rows_html = ""
    for row in rows:
        event_id   = str(row.get("event_id", ""))
        timestamp  = str(row.get("timestamp", ""))
        risk_level = str(row.get("risk_level", "")).lower()
        risk_label = str(row.get("risk_label", ""))
        conf       = float(row.get("confidence_calibrated", row.get("confidence_raw", 0.0)))
        summary    = redact_pii(str(row.get("key_signals_summary", "")))

        lvl_fg, lvl_bg = _LEVEL_STYLE.get(risk_level, ("#8b949e", "rgba(139,148,158,0.10)"))
        lbl_fg, lbl_bg = _label_style(risk_label)
        con_fg, con_bg = _conf_style(conf)
        bar_pct = int(conf * 100)

        rows_html += (
            f"<tr style='border-bottom:1px solid #30363d;'>"
            f"<td style='padding:8px 12px;font-size:12px;color:#8b949e;white-space:nowrap;'>{timestamp}</td>"
            f"<td style='padding:8px 12px;font-size:12px;color:#8b949e;font-family:monospace;'>{event_id[:8]}</td>"
            f"<td style='padding:8px 12px;'>"
            f"<span style='font-size:12px;font-weight:700;color:{lvl_fg};"
            f"background:{lvl_bg};border:1px solid {lvl_fg};border-radius:5px;padding:2px 8px;'>"
            f"{risk_level}</span></td>"
            f"<td style='padding:8px 12px;'>"
            f"<span style='font-size:12px;font-weight:700;color:{lbl_fg};"
            f"background:{lbl_bg};border:1px solid {lbl_fg};border-radius:5px;padding:2px 8px;'>"
            f"{risk_label}</span></td>"
            f"<td style='padding:8px 12px;'>"
            f"<div style='display:flex;align-items:center;gap:8px;'>"
            f"<span style='font-size:12px;font-weight:700;color:{con_fg};"
            f"background:{con_bg};border:1px solid {con_fg};border-radius:5px;padding:2px 8px;'>"
            f"{conf:.2%}</span>"
            f"<div style='flex:1;min-width:50px;background:#21262d;border-radius:3px;height:6px;'>"
            f"<div style='width:{bar_pct}%;background:{con_fg};height:100%;border-radius:3px;'></div>"
            f"</div></div></td>"
            f"<td style='padding:8px 12px;font-size:12px;color:#8b949e;max-width:200px;'>{summary}</td>"
            f"</tr>"
        )

    st.markdown(
        f"<table style='width:100%;border-collapse:collapse;"
        f"background:#161b22;border:1px solid #30363d;border-radius:10px;overflow:hidden;'>"
        f"<thead><tr style='border-bottom:1px solid #30363d;'>"
        + "".join(
            f"<th style='padding:8px 12px;text-align:left;font-size:11px;font-weight:700;"
            f"letter-spacing:1.2px;text-transform:uppercase;color:#58a6ff;'>{h}</th>"
            for h in [
                t("audit.table.timestamp"), "ID",
                t("audit.table.risk_level"), t("audit.table.risk_label"),
                t("audit.table.confidence_calibrated"), t("audit.table.key_signals_summary"),
            ]
        )
        + f"</tr></thead><tbody>{rows_html}</tbody></table>",
        unsafe_allow_html=True,
    )

    # ?? 撅?閰單? ??
    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
    for row in rows[: min(10, len(rows))]:
        event_id   = str(row.get("event_id", ""))
        timestamp  = str(row.get("timestamp", ""))
        risk_level = str(row.get("risk_level", "")).lower()
        risk_label = str(row.get("risk_label", ""))
        conf_raw   = float(row.get("confidence_raw", 0.0))
        conf_cal   = float(row.get("confidence_calibrated", conf_raw))
        duration   = float(row.get("duration_ms", 0.0))
        errors     = row.get("errors", [])

        lvl_fg, _  = _LEVEL_STYLE.get(risk_level, ("#8b949e", ""))
        lbl_fg, _  = _label_style(risk_label)
        cal_fg, _  = _conf_style(conf_cal)
        raw_fg, _  = _conf_style(conf_raw)

        if duration < 1000:
            dur_fg, dur_bg, dur_border = "#3fb950", "rgba(63,185,80,0.10)",   "#3fb950"
        elif duration < 3000:
            dur_fg, dur_bg, dur_border = "#d29922", "rgba(210,153,34,0.10)", "#d29922"
        else:
            dur_fg, dur_bg, dur_border = "#f85149", "rgba(248,81,73,0.12)",  "#f85149"

        expander_label = f"{timestamp} | {event_id[:8]} | {risk_level}"
        with st.expander(expander_label, expanded=False):
            errors_badge = (
                f"<span style='font-size:13px;font-weight:700;color:#f85149;"
                f"background:rgba(248,81,73,0.12);border:1px solid #f85149;"
                f"border-radius:6px;padding:4px 12px;'>錯誤 {len(errors)}</span>"
                if errors else ""
            )
            st.markdown(
                f"<div style='display:flex;gap:8px;flex-wrap:wrap;margin-bottom:12px;'>"
                f"<span style='font-size:13px;font-weight:700;color:{lvl_fg};"
                f"background:rgba(0,0,0,0.2);border:1px solid {lvl_fg};"
                f"border-radius:6px;padding:4px 12px;'>{risk_level}</span>"
                f"<span style='font-size:13px;font-weight:700;color:{lbl_fg};"
                f"background:rgba(0,0,0,0.2);border:1px solid {lbl_fg};"
                f"border-radius:6px;padding:4px 12px;'>{risk_label}</span>"
                f"<span style='font-size:13px;font-weight:700;color:{cal_fg};"
                f"background:rgba(0,0,0,0.2);border:1px solid {cal_fg};"
                f"border-radius:6px;padding:4px 12px;'>校正信心 {conf_cal:.2%}</span>"
                f"<span style='font-size:13px;font-weight:700;color:{raw_fg};"
                f"background:rgba(0,0,0,0.2);border:1px solid #30363d;"
                f"border-radius:6px;padding:4px 12px;'>原始信心 {conf_raw:.2%}</span>"
                f"<span style='font-size:13px;font-weight:700;color:{dur_fg};"
                f"background:{dur_bg};border:1px solid {dur_border};"
                f"border-radius:6px;padding:4px 12px;'>耗時 {duration:.0f} ms</span>"
                f"{errors_badge}"
                f"</div>",
                unsafe_allow_html=True,
            )
            st.write(
                {
                    t("audit.detail.event_id"): event_id,
                    t("audit.detail.redacted_text_preview"): redact_pii(str(row.get("redacted_text_preview", ""))),
                    t("audit.detail.key_signals_summary"): redact_pii(str(row.get("key_signals_summary", ""))),
                    **({"errors": errors} if errors else {}),
                }
            )


def render_memory_panel(memory_path: str | Path, limit: int = 20) -> None:
    rows = read_jsonl(memory_path, limit=limit, newest_first=True)
    if not rows:
        st.info(t("memory.none"))
        return

    _HIGH_LABELS   = {"investment", "phishing", "scam"}
    _MEDIUM_LABELS = {"social", "job", "fake_news"}

    def _label_style(label: str) -> tuple[str, str]:
        """? (???? ???"""
        l = label.lower()
        if l in _HIGH_LABELS:
            return "#f85149", "rgba(248,81,73,0.12)"
        if l in _MEDIUM_LABELS:
            return "#d29922", "rgba(210,153,34,0.10)"
        return "#8b949e", "rgba(139,148,158,0.10)"

    def _conf_style(conf: float) -> tuple[str, str]:
        if conf >= 0.80:
            return "#f85149", "rgba(248,81,73,0.12)"
        if conf >= 0.50:
            return "#d29922", "rgba(210,153,34,0.10)"
        return "#3fb950", "rgba(63,185,80,0.10)"

    # ?? 敶抵銵冽 ??
    rows_html = ""
    for row in rows:
        rid        = str(row.get("record_id", row.get("id", "")))
        created    = str(row.get("created_at", ""))
        metadata   = row.get("metadata", {}) if isinstance(row.get("metadata"), dict) else {}
        risk_label = str(row.get("risk_label", metadata.get("risk_label", "")))
        conf       = float(row.get("confidence", float(metadata.get("score", 0.0) or 0.0) / 100.0))
        summary    = redact_pii(str(row.get("key_signals_summary", metadata.get("key_signals_summary", ""))))

        lbl_fg, lbl_bg = _label_style(risk_label)
        con_fg, con_bg = _conf_style(conf)
        bar_pct = int(conf * 100)

        rows_html += (
            f"<tr style='border-bottom:1px solid #30363d;'>"
            f"<td style='padding:8px 12px;font-size:12px;color:#8b949e;white-space:nowrap;'>{created}</td>"
            f"<td style='padding:8px 12px;font-size:12px;color:#8b949e;font-family:monospace;'>{rid[:8]}</td>"
            f"<td style='padding:8px 12px;'>"
            f"<span style='font-size:12px;font-weight:700;color:{lbl_fg};"
            f"background:{lbl_bg};border:1px solid {lbl_fg};border-radius:5px;padding:2px 8px;'>"
            f"{risk_label}</span></td>"
            f"<td style='padding:8px 12px;'>"
            f"<div style='display:flex;align-items:center;gap:8px;'>"
            f"<span style='font-size:12px;font-weight:700;color:{con_fg};"
            f"background:{con_bg};border:1px solid {con_fg};border-radius:5px;padding:2px 8px;'>"
            f"{conf:.2%}</span>"
            f"<div style='flex:1;min-width:50px;background:#21262d;border-radius:3px;height:6px;'>"
            f"<div style='width:{bar_pct}%;background:{con_fg};height:100%;border-radius:3px;'></div>"
            f"</div></div></td>"
            f"<td style='padding:8px 12px;font-size:12px;color:#8b949e;max-width:220px;'>{summary}</td>"
            f"</tr>"
        )

    st.markdown(
        f"<table style='width:100%;border-collapse:collapse;"
        f"background:#161b22;border:1px solid #30363d;border-radius:10px;overflow:hidden;'>"
        f"<thead><tr style='border-bottom:1px solid #30363d;'>"
        + "".join(
            f"<th style='padding:8px 12px;text-align:left;font-size:11px;font-weight:700;"
            f"letter-spacing:1.2px;text-transform:uppercase;color:#58a6ff;'>{h}</th>"
            for h in [t("memory.table.created_at"), "ID", t("memory.table.risk_label"),
                      t("memory.table.confidence"), t("memory.table.key_signals_summary")]
        )
        + f"</tr></thead><tbody>{rows_html}</tbody></table>",
        unsafe_allow_html=True,
    )

    # ?? 撅?閰單? ??
    st.markdown("<div style='height:12px'></div>", unsafe_allow_html=True)
    for row in rows[: min(10, len(rows))]:
        rid        = str(row.get("record_id", row.get("id", "")))
        metadata   = row.get("metadata", {}) if isinstance(row.get("metadata"), dict) else {}
        risk_label = str(row.get("risk_label", metadata.get("risk_label", "")))
        conf       = float(row.get("confidence", float(metadata.get("score", 0.0) or 0.0) / 100.0))
        lbl_fg, _  = _label_style(risk_label)
        con_fg, _  = _conf_style(conf)
        expander_label = f"{row.get('created_at', '')} | {rid[:8]} | {risk_label}"
        bar_pct = int(conf * 100)
        with st.expander(expander_label, expanded=False):
            st.markdown(
                f"<div style='display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:12px;'>"
                f"<span style='font-size:13px;font-weight:700;color:{lbl_fg};"
                f"background:rgba(0,0,0,0.2);border:1px solid {lbl_fg};"
                f"border-radius:6px;padding:4px 12px;'>{risk_label}</span>"
                f"<span style='font-size:13px;font-weight:700;color:{con_fg};"
                f"background:rgba(0,0,0,0.2);border:1px solid {con_fg};"
                f"border-radius:6px;padding:4px 12px;'>信心 {conf:.2%}</span>"
                f"<div style='flex:1;min-width:80px;background:#21262d;border-radius:4px;height:8px;'>"
                f"<div style='width:{bar_pct}%;background:{con_fg};height:100%;border-radius:4px;'></div>"
                f"</div>"
                f"</div>",
                unsafe_allow_html=True,
            )
            st.write(
                {
                    t("memory.detail.record_id"): rid,
                    t("memory.detail.text_hash"): row.get("text_hash", ""),
                    t("memory.detail.text_redacted"): redact_pii(str(row.get("text_redacted", row.get("text", "")))),
                    t("memory.detail.key_signals_summary"): redact_pii(
                        str(row.get("key_signals_summary", metadata.get("key_signals_summary", "")))
                    ),
                }
            )


def render_tracker_panel(tracker_output: dict[str, Any]) -> None:
    """Render TrackerAgent decision log + evidence summary."""
    if not tracker_output:
        st.info("No tracker result yet.")
        return

    overall = float(tracker_output.get("overall_score", 0.0) or 0.0)
    reasons = tracker_output.get("reasons", []) if isinstance(tracker_output.get("reasons"), list) else []
    decision_log = (
        tracker_output.get("decision_log", [])
        if isinstance(tracker_output.get("decision_log"), list)
        else []
    )
    entities = tracker_output.get("entities", []) if isinstance(tracker_output.get("entities"), list) else []
    web_results = tracker_output.get("web_results", []) if isinstance(tracker_output.get("web_results"), list) else []
    company_records = (
        tracker_output.get("company_records", [])
        if isinstance(tracker_output.get("company_records"), list)
        else []
    )

    st.markdown("### Tracker Score")
    st.metric("overall_score", f"{overall:.1f}")

    if reasons:
        st.markdown("### Tracker Reasons")
        for idx, reason in enumerate(reasons[:8], start=1):
            st.write(f"{idx}. {str(reason)}")

    st.markdown("### Entities")
    if entities:
        rows: list[dict[str, Any]] = []
        for row in entities[:30]:
            if isinstance(row, dict):
                rows.append(row)
            elif hasattr(row, "__dict__"):
                rows.append(dict(row.__dict__))
        _show_table(rows)
    else:
        st.info("No entities.")

    st.markdown("### Web Results")
    if web_results:
        rows = []
        for row in web_results[:30]:
            if isinstance(row, dict):
                rows.append(row)
            elif hasattr(row, "__dict__"):
                rows.append(dict(row.__dict__))
        _show_table(rows)
    else:
        st.info("No web results.")

    st.markdown("### Company Records")
    if company_records:
        rows = []
        for row in company_records[:30]:
            if isinstance(row, dict):
                rows.append(row)
            elif hasattr(row, "__dict__"):
                rows.append(dict(row.__dict__))
        _show_table(rows)
    else:
        st.info("No company records.")

    st.markdown("### Tracker Decision Log")
    if not decision_log:
        st.info("No decision log.")
    else:
        for row in decision_log:
            if not isinstance(row, dict):
                continue
            step = row.get("step", "")
            stage = row.get("stage", "")
            event = row.get("event", "")
            with st.expander(f"step {step}: {stage}/{event}", expanded=False):
                st.json(row)


_VRF_VERDICT_STYLE: dict[str, tuple[str, str, str]] = {
    "safe":       ("#3fb950", "rgba(63,185,80,0.12)",   "🟢 SAFE"),
    "suspicious": ("#d29922", "rgba(210,153,34,0.10)",  "🟡 SUSPICIOUS"),
    "scam":       ("#f85149", "rgba(248,81,73,0.12)",   "🔴 SCAM"),
    "unknown":    ("#8b949e", "rgba(139,148,158,0.12)", "⚪ UNKNOWN"),
}

_VRF_SOURCE_STYLE: dict[str, tuple[str, str]] = {
    "cofacts": ("#388bfd", "rgba(56,139,253,0.15)"),
    "npa165":  ("#d29922", "rgba(210,153,34,0.15)"),
    "rag":     ("#3fb950", "rgba(63,185,80,0.15)"),
    "web":     ("#79c0ff", "rgba(121,192,255,0.15)"),
    "local":   ("#8b949e", "rgba(139,148,158,0.15)"),
}

VRF_EVIDENCE_TOPN = 5


def _vrf_str(val: Any, default: str = "") -> str:
    return str(val) if val is not None else default


def _vrf_float(val: Any, default: float = 0.0) -> float:
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _vrf_int(val: Any, default: int = 0) -> int:
    try:
        return int(val)
    except (TypeError, ValueError):
        return default


def _vrf_domain(url: str) -> str:
    if not is_safe_http_url(url):
        return ""
    try:
        from urllib.parse import urlparse
        return urlparse(str(url)).netloc or ""
    except Exception:
        return ""


def _vrf_cred_badge_html(score: Any) -> str:
    if score is None:
        return (
            "<span style='background:#21262d;color:#6e7681;border:1px solid #30363d;"
            "border-radius:4px;padding:2px 8px;font-size:11px;font-weight:700;'>N/A</span>"
        )
    v = _vrf_float(score)
    pct = int(v * 100)
    if pct >= 70:
        fg, bg = "#3fb950", "rgba(63,185,80,0.15)"
    elif pct >= 40:
        fg, bg = "#d29922", "rgba(210,153,34,0.15)"
    else:
        fg, bg = "#f85149", "rgba(248,81,73,0.15)"
    return (
        f"<span style='background:{bg};color:{fg};border:1px solid {fg};"
        f"border-radius:4px;padding:2px 8px;font-size:11px;font-weight:700;'>{pct}</span>"
    )


def _vrf_src_badge_html(source: str) -> str:
    k = (source or "").lower()
    if "cofacts" in k:
        nk = "cofacts"
    elif "165" in k or "npa" in k:
        nk = "npa165"
    elif "rag" in k:
        nk = "rag"
    elif "web" in k:
        nk = "web"
    elif "local" in k:
        nk = "local"
    else:
        nk = ""
    fg, bg = _VRF_SOURCE_STYLE.get(nk, ("#8b949e", "rgba(139,148,158,0.15)"))
    label = safe_text(source or "unknown")
    return (
        f"<span style='background:{bg};color:{fg};border:1px solid {fg};"
        f"border-radius:4px;padding:2px 7px;font-size:10px;font-weight:700;"
        f"text-transform:uppercase;letter-spacing:0.5px;'>{label}</span>"
    )


def _vrf_excerpt_html(excerpt: str, limit: int = 160) -> str:
    """Returns HTML for excerpt and uses <details> to avoid nested st.expander."""
    text = _vrf_str(excerpt, "").strip()
    if not text:
        return ""

    short = safe_text(text[:limit] + ("..." if len(text) > limit else ""))
    if len(text) <= limit:
        return (
            "<div style='font-size:12px;color:#c9d1d9;line-height:1.6;margin-top:8px;"
            f"padding:8px 10px;background:#0d1117;border-radius:6px;"
            f"border:1px solid #21262d;'>{short}</div>"
        )

    preview = safe_text(text[:70] + ("..." if len(text) > 70 else ""))
    full = safe_text(text)
    return (
        f"<details style='margin-top:8px;'>"
        f"<summary style='cursor:pointer;color:#58a6ff;font-size:12px;font-weight:600;"
        f"background:#21262d;border:1px solid #30363d;border-radius:6px;padding:5px 10px;"
        f"list-style:none;outline:none;'>More: {preview}</summary>"
        f"<div style='margin-top:6px;background:#0d1117;border:1px solid #30363d;"
        f"border-radius:6px;padding:10px;font-size:12px;color:#c9d1d9;line-height:1.6;'>"
        f"{full}</div></details>"
    )


def _vrf_evidence_card_html(item: dict[str, Any], col_fg: str) -> str:
    source = _vrf_str(item.get("source"), "unknown")
    url = _vrf_str(item.get("url"), "").strip()
    title = item.get("title")
    excerpt = _vrf_str(item.get("excerpt") or item.get("snippet"), "")
    cred_raw = item.get("credibility_score")
    domain = _vrf_domain(url)

    display_title_raw = _vrf_str(title) if title else (domain or source)
    display_title = safe_text(display_title_raw)
    safe_href = safe_text(url)
    safe_domain = safe_text(domain)

    title_html = (
        f"<a href='{safe_href}' target='_blank' rel='noopener' "
        f"style='color:#58a6ff;font-weight:700;font-size:13px;"
        f"text-decoration:none;word-break:break-all;'>{display_title}</a>"
        if is_safe_http_url(url) else
        f"<span style='color:#e6edf3;font-weight:700;font-size:13px;"
        f"word-break:break-all;'>{display_title}</span>"
    )
    domain_span = (
        f"<span style='color:#6e7681;font-size:11px;'>{safe_domain}</span>&nbsp;"
        if domain and domain != display_title_raw else ""
    )
    return (
        f"<div style='background:#161b22;border:1px solid {col_fg};"
        f"border-left:3px solid {col_fg};border-radius:8px;"
        f"padding:10px 12px;margin-bottom:10px;'>"
        f"<div style='margin-bottom:6px;'>{title_html}</div>"
        f"<div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap;'>"
        f"{domain_span}Cred:&nbsp;{_vrf_cred_badge_html(cred_raw)}"
        f"&nbsp;&nbsp;{_vrf_src_badge_html(source)}"
        f"</div>"
        f"{_vrf_excerpt_html(excerpt, limit=160)}"
        f"</div>"
    )


def _vrf_col_header_html(title: str, count: int, fg: str, bg: str, icon: str) -> str:
    safe_title = safe_text(title)
    safe_icon = safe_text(icon)
    return (
        f"<div style='background:{bg};border:1px solid {fg};border-radius:8px;"
        f"padding:7px 12px;margin-bottom:10px;text-align:center;'>"
        f"<span style='font-size:12px;font-weight:700;color:{fg};"
        f"text-transform:uppercase;letter-spacing:1px;'>"
        f"{safe_icon} {safe_title} ({count})</span></div>"
    )


def _vrf_empty_state_html() -> str:
    return (
        "<div style='text-align:center;padding:18px 10px;color:#6e7681;"
        "font-size:12px;border:1px dashed #30363d;border-radius:8px;"
        "margin-bottom:8px;'>暫無證據</div>"
    )


def _vrf_filter_items(
    items: list[dict[str, Any]],
    col_label: str,
    filter_mode: str,
    high_cred_only: bool,
) -> list[dict[str, Any]]:
    out = items if (filter_mode == "all" or filter_mode == col_label) else []
    if high_cred_only:
        out = [x for x in out if _vrf_float(x.get("credibility_score")) >= 0.70]
    return out


def render_verifier_panel(verifier_output: dict[str, Any]) -> None:
    """Production-grade Verifier Dashboard: Verdict Summary + 3-col Evidence + Log."""
    if not verifier_output:
        st.info("No verifier result yet.")
        return

    verdict_d = verifier_output.get("verdict") or {}
    verdict_d = verdict_d if isinstance(verdict_d, dict) else {}
    label = _vrf_str(verdict_d.get("label"), "unknown").lower()
    confidence = _vrf_float(verdict_d.get("confidence"), 0.0)
    reasons = [r for r in (verifier_output.get("reasons") or []) if isinstance(r, str)]
    claims = [c for c in (verifier_output.get("claims") or []) if isinstance(c, dict)]
    chains = [c for c in (verifier_output.get("evidence_chain") or []) if isinstance(c, dict)]
    dec_log = [e for e in (verifier_output.get("decision_log") or []) if isinstance(e, dict)]
    rsteps = [s for s in (verifier_output.get("reasoning_steps") or []) if isinstance(s, dict)]
    raw_sum = verifier_output.get("raw_sources_summary") or {}
    raw_sum = raw_sum if isinstance(raw_sum, dict) else {}
    chain_map: dict[str, dict[str, Any]] = {_vrf_str(r.get("claim_id"), ""): r for r in chains}

    fg, vbg, badge_text = _VRF_VERDICT_STYLE.get(label, _VRF_VERDICT_STYLE["unknown"])
    conf_pct = max(0, min(100, int(confidence * 100)))
    conf_fg = "#3fb950" if conf_pct >= 70 else "#d29922" if conf_pct >= 40 else "#f85149"

    src_hits = raw_sum.get("source_hits") or {}
    src_hits = src_hits if isinstance(src_hits, dict) else {}
    cofacts_n = _vrf_int(src_hits.get("cofacts"), 0)
    npa165_n = _vrf_int(src_hits.get("npa165"), 0)
    rag_n = _vrf_int(src_hits.get("rag"), 0)
    total_ev = _vrf_int(raw_sum.get("total_evidence"), 0)
    last_ts = _vrf_str(dec_log[-1].get("timestamp"), "") if dec_log else ""

    fallback_flags = [
        _vrf_str(e.get("event"), "")
        for e in dec_log
        if any(
            kw in _vrf_str(e.get("event"), "").lower()
            for kw in ("missing", "fallback", "skip", "unavailable")
        )
    ][:4]

    reasons_html = "".join(
        f"<div style='display:flex;gap:8px;margin:4px 0;'>"
        f"<span style='color:{fg};font-weight:700;min-width:18px;font-size:13px;'>{i}.</span>"
        f"<span style='color:#e6edf3;font-size:13px;line-height:1.5;'>{safe_text(r)}</span></div>"
        for i, r in enumerate(reasons[:6], 1)
    ) or "<span style='color:#6e7681;font-size:13px;'>No reasons.</span>"

    fallback_html = (
        "<div style='margin-top:10px;'>"
        "<span style='font-size:11px;color:#8b949e;'>Fallback: </span>"
        + "".join(
            f"<span style='background:rgba(248,81,73,0.12);color:#f85149;"
            f"border:1px solid rgba(248,81,73,0.4);border-radius:4px;"
            f"padding:1px 7px;font-size:10px;margin-right:4px;'>{safe_text(flag)}</span>"
            for flag in fallback_flags
        )
        + "</div>"
    ) if fallback_flags else ""

    ts_html = (
        f"<span style='font-size:11px;color:#6e7681;'>Last update: {safe_text(last_ts)}</span>"
        if last_ts else ""
    )

    st.markdown(
        f"<div style='background:#161b22;border:1px solid {fg};border-radius:14px;"
        f"padding:22px 26px;margin-bottom:18px;'>"
        f"<div style='display:flex;align-items:flex-start;gap:20px;"
        f"flex-wrap:wrap;margin-bottom:14px;'>"
        f"<div style='background:{vbg};border:1px solid {fg};border-radius:10px;"
        f"padding:12px 20px;text-align:center;min-width:140px;'>"
        f"<div style='font-size:22px;font-weight:900;color:{fg};"
        f"letter-spacing:1px;margin-bottom:6px;'>{badge_text}</div>"
        f"<div style='font-size:11px;color:#8b949e;margin-bottom:4px;'>Confidence</div>"
        f"<div style='background:#21262d;border-radius:4px;height:5px;"
        f"overflow:hidden;margin-bottom:4px;'>"
        f"<div style='width:{conf_pct}%;background:{conf_fg};height:100%;'></div></div>"
        f"<div style='font-size:20px;font-weight:800;color:{conf_fg};'>{conf_pct}%</div></div>"
        f"<div style='flex:1;min-width:200px;'>"
        f"<div style='font-size:11px;font-weight:700;letter-spacing:1.5px;"
        f"text-transform:uppercase;color:#58a6ff;margin-bottom:8px;'>Reasons</div>"
        f"{reasons_html}</div></div>"
        f"<div style='display:flex;gap:10px;flex-wrap:wrap;align-items:center;"
        f"padding-top:12px;border-top:1px solid #30363d;'>"
        f"<span style='font-size:11px;color:#8b949e;'>Evidence hits</span>"
        f"<span style='background:#1f3a5f;color:#58a6ff;border-radius:5px;"
        f"padding:2px 10px;font-size:12px;font-weight:700;'>Cofacts {cofacts_n}</span>"
        f"<span style='background:#3a2e0d;color:#d29922;border-radius:5px;"
        f"padding:2px 10px;font-size:12px;font-weight:700;'>165 {npa165_n}</span>"
        f"<span style='background:#0d2818;color:#3fb950;border-radius:5px;"
        f"padding:2px 10px;font-size:12px;font-weight:700;'>RAG {rag_n}</span>"
        f"<span style='background:#21262d;color:#8b949e;border-radius:5px;"
        f"padding:2px 10px;font-size:12px;font-weight:700;'>Total {total_ev}</span>"
        f"<span style='flex:1'></span>{ts_html}</div>"
        f"{fallback_html}</div>",
        unsafe_allow_html=True,
    )

    vrf_mode = st.radio(
        "Verifier mode",
        options=["judge", "engineer"],
        format_func=lambda v: (
            "Judge view (evidence chain + reasoning)"
            if v == "judge"
            else "Engineer view (logs)"
        ),
        horizontal=True,
        key="vrf_display_mode",
        label_visibility="collapsed",
    )

    if rsteps:
        st.markdown('<div class="ls-label">Reasoning Steps</div>', unsafe_allow_html=True)
        for idx, step in enumerate(rsteps, start=1):
            cid = _vrf_str(step.get("claim_id"), "N/A")
            ctxt = _vrf_str(step.get("claim_text"), "")
            summ = _vrf_str(step.get("summary"), "")
            sup = _vrf_int(step.get("supporting_count"), 0)
            con = _vrf_int(step.get("contradicting_count"), 0)
            unk = _vrf_int(step.get("unknown_count"), 0)

            short = ctxt[:60] + ("..." if len(ctxt) > 60 else "")
            with st.expander(f"{cid} - {short}", expanded=(vrf_mode == "judge" and idx == 1)):
                summary_html = safe_text(summ or "No summary")
                st.markdown(
                    f"<div style='background:#161b22;border:1px solid #30363d;"
                    f"border-radius:8px;padding:12px 16px;'>"
                    f"<div style='font-size:13px;color:#c9d1d9;line-height:1.6;"
                    f"margin-bottom:10px;'>{summary_html}</div>"
                    f"<div style='display:flex;gap:14px;flex-wrap:wrap;'>"
                    f"<span style='color:#3fb950;font-size:12px;font-weight:600;'>Supporting {sup}</span>"
                    f"<span style='color:#f85149;font-size:12px;font-weight:600;'>Contradicting {con}</span>"
                    f"<span style='color:#8b949e;font-size:12px;font-weight:600;'>Unknown {unk}</span>"
                    f"</div></div>",
                    unsafe_allow_html=True,
                )

    st.markdown('<div class="ls-label">Claim Evidence Chain</div>', unsafe_allow_html=True)
    if not claims:
        st.markdown(
            "<div style='background:#161b22;border:1px dashed #30363d;border-radius:10px;"
            "padding:22px;text-align:center;color:#6e7681;font-size:13px;'>"
            "No claim evidence available."
            "</div>",
            unsafe_allow_html=True,
        )
    else:
        for claim_idx, claim in enumerate(claims, start=1):
            claim_id = _vrf_str(claim.get("id"), "N/A")
            claim_text = _vrf_str(claim.get("text"), "")
            claim_type = _vrf_str(claim.get("type"), "statement")
            claim_conf = _vrf_float(claim.get("confidence"), 0.5)

            chain = chain_map.get(claim_id) or {}
            supporting = [i for i in (chain.get("supporting") or []) if isinstance(i, dict)]
            contradicting = [i for i in (chain.get("contradicting") or []) if isinstance(i, dict)]
            unknown = [i for i in (chain.get("unknown") or []) if isinstance(i, dict)]

            conf_c = max(0, min(100, int(claim_conf * 100)))
            conf_fg2 = "#3fb950" if conf_c >= 70 else "#d29922"
            conf_bg2 = "rgba(63,185,80,0.15)" if conf_c >= 70 else "rgba(210,153,34,0.15)"
            conf_chip = (
                f"<span style='background:{conf_bg2};color:{conf_fg2};"
                f"border:1px solid {conf_fg2};border-radius:5px;"
                f"padding:2px 9px;font-size:12px;font-weight:700;'>conf {conf_c}%</span>"
            )
            type_chip = (
                f"<span style='background:#21262d;color:#79c0ff;border:1px solid #30363d;"
                f"border-radius:5px;padding:2px 9px;font-size:11px;font-weight:600;"
                f"text-transform:uppercase;letter-spacing:0.5px;'>{safe_text(claim_type)}</span>"
            )

            header = claim_text[:80] + ("..." if len(claim_text) > 80 else "")
            with st.expander(f"Claim {claim_idx}: {header}", expanded=False):
                st.markdown(
                    f"<div style='margin-bottom:12px;display:flex;gap:10px;"
                    f"flex-wrap:wrap;align-items:center;'>"
                    f"<code style='color:#58a6ff;font-size:11px;'>{safe_text(claim_id)}</code>"
                    f"&nbsp;{type_chip}&nbsp;{conf_chip}"
                    f"<span style='color:#6e7681;font-size:11px;'>"
                    f"S {len(supporting)} / C {len(contradicting)} / U {len(unknown)}</span>"
                    f"</div>",
                    unsafe_allow_html=True,
                )

                _fc1, _fc2 = st.columns([3, 1])
                with _fc1:
                    fmode = st.selectbox(
                        "Evidence filter",
                        options=["all", "supporting", "contradicting", "unknown"],
                        format_func=lambda v: {
                            "all": "All",
                            "supporting": "Supporting",
                            "contradicting": "Contradicting",
                            "unknown": "Unknown",
                        }.get(v, v),
                        key=f"vrf_f_{claim_id}",
                        label_visibility="visible",
                    )
                with _fc2:
                    hc = st.checkbox(
                        ">=70",
                        key=f"vrf_hc_{claim_id}",
                        value=False,
                    )

                sup_f = _vrf_filter_items(supporting, "supporting", fmode, hc)
                con_f = _vrf_filter_items(contradicting, "contradicting", fmode, hc)
                unk_f = _vrf_filter_items(unknown, "unknown", fmode, hc)

                _cs, _cc, _cu = st.columns(3)
                for _col, col_items, col_title, col_fg, col_bg, col_icon, col_type in [
                    (_cs, sup_f, "Supporting", "#3fb950", "rgba(63,185,80,0.06)", "S", "supporting"),
                    (_cc, con_f, "Contradicting", "#f85149", "rgba(248,81,73,0.06)", "C", "contradicting"),
                    (_cu, unk_f, "Unknown", "#8b949e", "rgba(139,148,158,0.06)", "U", "unknown"),
                ]:
                    with _col:
                        st.markdown(
                            _vrf_col_header_html(col_title, len(col_items), col_fg, col_bg, col_icon),
                            unsafe_allow_html=True,
                        )
                        if not col_items:
                            st.markdown(_vrf_empty_state_html(), unsafe_allow_html=True)
                            continue

                        show_more_key = f"vrf_more_{claim_id}_{col_type}"
                        show_more = False
                        hidden_count = max(0, len(col_items) - VRF_EVIDENCE_TOPN)
                        if hidden_count > 0:
                            show_more = st.checkbox(
                                f"Show more (+{hidden_count})",
                                key=show_more_key,
                                value=False,
                            )

                        visible_items = col_items if show_more else col_items[:VRF_EVIDENCE_TOPN]
                        for ev_item in visible_items:
                            st.markdown(
                                _vrf_evidence_card_html(ev_item, col_fg),
                                unsafe_allow_html=True,
                            )

                        if hidden_count > 0 and not show_more:
                            st.caption(f"Showing top {VRF_EVIDENCE_TOPN} of {len(col_items)}")

    if vrf_mode == "engineer":
        st.markdown(
            '<div class="ls-label">System Log (Decision Log)</div>',
            unsafe_allow_html=True,
        )
        if not dec_log:
            st.info("No decision log entries.")
        else:
            for row in dec_log:
                step = _vrf_str(row.get("step"), "N/A")
                stage = _vrf_str(row.get("stage"), "")
                event = _vrf_str(row.get("event"), "")
                level = _vrf_str(row.get("level"), "info").lower()
                msg = _vrf_str(row.get("message"), "")
                ts = _vrf_str(row.get("timestamp"), "")
                src = _vrf_str(row.get("source"), "")

                level_c = "#f85149" if level == "error" else "#d29922" if level == "warning" else "#58a6ff"
                with st.expander(f"[{step}] {stage} / {event}", expanded=False):
                    st.markdown(
                        f"<div style='background:#161b22;border:1px solid #30363d;"
                        f"border-radius:8px;padding:10px 14px;font-size:12px;'>"
                        f"<div style='display:flex;gap:12px;flex-wrap:wrap;margin-bottom:6px;'>"
                        f"<span style='color:{level_c};font-weight:700;"
                        f"text-transform:uppercase;font-size:11px;'>LV {safe_text(level)}</span>"
                        f"<span style='color:#8b949e;'>{safe_text(ts)}</span>"
                        f"<span style='color:#6e7681;'>src: {safe_text(src)}</span></div>"
                        f"<div style='color:#c9d1d9;'>{safe_text(msg)}</div></div>",
                        unsafe_allow_html=True,
                    )
                    detail = row.get("detail") or {}
                    if detail and isinstance(detail, dict):
                        st.json(detail)


def render_profiler_panel(profiler_output: dict[str, Any]) -> None:
    """Render ProfilerAgent decision log and rules fired summary."""
    if not profiler_output:
        st.info("No profiler result yet.")
        return

    score = float(profiler_output.get("risk_score", 0.0) or 0.0)
    label = str(profiler_output.get("risk_label", "unknown"))
    reasons = profiler_output.get("reasons", []) if isinstance(profiler_output.get("reasons"), list) else []
    actions = (
        profiler_output.get("recommended_actions", [])
        if isinstance(profiler_output.get("recommended_actions"), list)
        else []
    )
    rules_fired = profiler_output.get("rules_fired", []) if isinstance(profiler_output.get("rules_fired"), list) else []
    decision_log = profiler_output.get("decision_log", []) if isinstance(profiler_output.get("decision_log"), list) else []

    st.markdown("### Profiler Verdict")
    st.metric("risk_label", label)
    st.metric("risk_score", f"{score:.1f}/100")

    if reasons:
        st.markdown("### Reasons")
        for idx, reason in enumerate(reasons, start=1):
            st.write(f"{idx}. {reason}")

    if actions:
        st.markdown("### Recommended Actions")
        for idx, action in enumerate(actions, start=1):
            st.write(f"{idx}. {action}")

    st.markdown("### Rules Fired")
    if not rules_fired:
        st.info("No rule execution data.")
    else:
        for row in rules_fired:
            if not isinstance(row, dict):
                continue
            rid = str(row.get("rule_id", ""))
            name = str(row.get("rule_name", ""))
            triggered = bool(row.get("triggered", False))
            applied = bool(row.get("applied", False))
            with st.expander(f"{rid} | {name} | triggered={triggered} | applied={applied}", expanded=False):
                st.json(row)

    st.markdown("### Profiler Decision Log")
    if not decision_log:
        st.info("No decision log.")
        return
    for row in decision_log:
        if not isinstance(row, dict):
            continue
        step = row.get("step", "")
        event = row.get("event", "")
        stage = row.get("stage", "")
        with st.expander(f"step {step}: {stage}/{event}", expanded=False):
            st.json(row)







