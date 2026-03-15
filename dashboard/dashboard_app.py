import os
import sys
from pathlib import Path
from typing import Any

# Ensure project root is importable when running via Streamlit.
ROOT = Path(__file__).resolve().parents[1]  # lifeshield-ai/
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Streamlit may load the entry file as module name "app", which can shadow app package.
if "app" in sys.modules and not hasattr(sys.modules["app"], "__path__"):
    del sys.modules["app"]

import base64
from urllib.parse import urlparse

import requests
import streamlit as st

from app.agents.url_utils import extract_urls
from app.core.config import get_settings
from app.models.schemas import AnalyzeRequest
from app.services.analyze_flow import analyze_payload
from app.utils.pii_redact import redact_pii
from dashboard.components import (
    render_actions,
    render_audit_panel,
    render_details,
    render_embedding_anomaly_card,
    render_memory_panel,
    render_profiler_panel,
    render_sentinel_signal_cards,
    render_summary,
    render_tracker_panel,
    render_verifier_panel,
)
from dashboard.i18n import LANG_ZH_TW, set_lang, t
from dashboard.trends import load_trends, match_trends, top_trends

DEFAULT_MODE = os.getenv("DASHBOARD_MODE", "direct").strip().lower()
DEFAULT_MODE = DEFAULT_MODE if DEFAULT_MODE in {"direct", "api"} else "direct"
DEFAULT_API_URL = os.getenv("DASHBOARD_API_URL", "http://127.0.0.1:8000/analyze").strip()
DEFAULT_API_TIMEOUT = 60
DEFAULT_UI_MODE = "senior"


def _first_url(text: str) -> str | None:
    urls = extract_urls(text or "")
    return urls[0] if urls else None


def _redact_value(value: Any) -> Any:
    if isinstance(value, str):
        return redact_pii(value)
    if isinstance(value, list):
        return [_redact_value(item) for item in value]
    if isinstance(value, dict):
        return {str(k): _redact_value(v) for k, v in value.items()}
    return value


def _run_direct(payload: AnalyzeRequest) -> dict[str, Any]:
    result = analyze_payload(payload)
    if hasattr(result, "model_dump"):
        return result.model_dump()  # type: ignore[no-any-return]
    return dict(result)


def _run_api(payload: AnalyzeRequest, endpoint: str, timeout_sec: int) -> dict[str, Any]:
    body: dict[str, Any] = {
        "text": payload.text,
        "source": payload.source,
    }
    if payload.url:
        body["url"] = str(payload.url)
    if payload.image_base64:
        body["image_base64"] = payload.image_base64
    response = requests.post(endpoint, json=body, timeout=max(5, int(timeout_sec)))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError(t("error.analyze_failed"))
    return data


def _run_tracker_direct(text: str, locale: str) -> dict[str, Any]:
    from app.agents.tracker.agent import TrackerAgent
    output = TrackerAgent().run(text, locale=locale)
    if hasattr(output, "model_dump"):
        return output.model_dump()
    return dict(output)


def _run_tracker_api(text: str, locale: str, api_endpoint: str, timeout_sec: int) -> dict[str, Any]:
    parsed = urlparse(api_endpoint)
    tracker_url = f"{parsed.scheme}://{parsed.netloc}/api/tracker/run"
    body = {"text": text, "locale": locale}
    response = requests.post(tracker_url, json=body, timeout=max(5, int(timeout_sec)))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Tracker API returned invalid payload")
    return data


def _run_verifier_direct(text: str, locale: str) -> dict[str, Any]:
    from app.agents.verifier.agent import VerifierAgent

    output = VerifierAgent().run(text, locale=locale)
    if hasattr(output, "model_dump"):
        return output.model_dump()
    return dict(output)


def _verifier_error_payload(
    *,
    mode: str,
    path: str,
    text: str,
    options: tuple[tuple[str, str], ...],
    status_code: int | None,
    error_detail: str,
) -> dict[str, Any]:
    opts = {str(k): str(v) for k, v in options}
    locale = opts.get("locale", "")
    status_text = str(status_code) if status_code is not None else "n/a"
    reason = f"Verifier API fallback payload ({path}, status={status_text})."
    if error_detail:
        reason = f"{reason} {error_detail}"
    return {
        "verdict": {"label": "unknown", "confidence": 0.0},
        "reasons": [reason],
        "claims": [],
        "evidence_chain": [],
        "reasoning_steps": [],
        "raw_sources_summary": {
            "source_hits": {"cofacts": 0, "npa165": 0, "rag": 0},
            "total_evidence": 0,
        },
        "decision_log": [
            {
                "step": "verifier_api",
                "stage": "api",
                "event": "fallback_payload",
                "level": "warning",
                "message": reason,
                "source": mode,
                "detail": {
                    "path": path,
                    "status_code": status_code,
                    "locale": locale,
                    "text_len": len(text or ""),
                },
            }
        ],
    }


@st.cache_data(ttl=300, show_spinner=False)
def _run_verifier_api_cached(
    *,
    mode: str,
    path: str,
    text: str,
    options: tuple[tuple[str, str], ...],
    api_endpoint: str,
    timeout_sec: int,
) -> dict[str, Any]:
    parsed = urlparse(api_endpoint)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return _verifier_error_payload(
            mode=mode,
            path=path,
            text=text,
            options=options,
            status_code=None,
            error_detail="Invalid API endpoint.",
        )

    opts = {str(k): str(v) for k, v in options}
    body: dict[str, Any] = {"text": text}
    if opts.get("locale"):
        body["locale"] = opts["locale"]

    timeout = max(5, int(timeout_sec))
    url = f"{parsed.scheme}://{parsed.netloc}{path}"

    try:
        response = requests.post(url, json=body, timeout=timeout)
    except requests.exceptions.RequestException as exc:
        status_code = getattr(getattr(exc, "response", None), "status_code", None)
        return _verifier_error_payload(
            mode=mode,
            path=path,
            text=text,
            options=options,
            status_code=status_code,
            error_detail=str(exc),
        )

    if response.status_code == 404:
        return {"_verifier_api_state": "not_found", "_verifier_path": path}

    try:
        response.raise_for_status()
    except requests.exceptions.HTTPError as exc:
        status_code = exc.response.status_code if exc.response is not None else response.status_code
        return _verifier_error_payload(
            mode=mode,
            path=path,
            text=text,
            options=options,
            status_code=status_code,
            error_detail=str(exc),
        )

    try:
        data = response.json()
    except ValueError as exc:
        return _verifier_error_payload(
            mode=mode,
            path=path,
            text=text,
            options=options,
            status_code=response.status_code,
            error_detail=f"Invalid JSON payload: {exc}",
        )

    if not isinstance(data, dict):
        return _verifier_error_payload(
            mode=mode,
            path=path,
            text=text,
            options=options,
            status_code=response.status_code,
            error_detail="Verifier API returned non-dict payload.",
        )
    return data


def _run_verifier_api(text: str, locale: str, api_endpoint: str, timeout_sec: int) -> dict[str, Any]:
    options = (("locale", locale),)
    for path in ("/api/verifier/verify", "/api/verifier/run"):
        payload = _run_verifier_api_cached(
            mode="api",
            path=path,
            text=text,
            options=options,
            api_endpoint=api_endpoint,
            timeout_sec=timeout_sec,
        )
        if payload.get("_verifier_api_state") == "not_found":
            continue
        return payload if isinstance(payload, dict) else _verifier_error_payload(
            mode="api",
            path=path,
            text=text,
            options=options,
            status_code=None,
            error_detail="Unexpected non-dict response.",
        )

    return _verifier_error_payload(
        mode="api",
        path="/api/verifier/run",
        text=text,
        options=options,
        status_code=404,
        error_detail="Both /api/verifier/verify and /api/verifier/run returned 404.",
    )


def _run_profiler_direct(text: str, session_id: str, user_id: str = "") -> dict[str, Any]:
    from app.agents.profiler import ProfilerAgent

    output = ProfilerAgent().run_structured(
        text=text,
        session_id=session_id or None,
        user_id=user_id or None,
    )
    if hasattr(output, "model_dump"):
        return output.model_dump()
    return dict(output)


def _run_profiler_api(
    text: str,
    session_id: str,
    user_id: str,
    api_endpoint: str,
    timeout_sec: int,
) -> dict[str, Any]:
    parsed = urlparse(api_endpoint)
    profiler_url = f"{parsed.scheme}://{parsed.netloc}/api/profiler/run"
    body: dict[str, Any] = {"text": text}
    if session_id:
        body["session_id"] = session_id
    if user_id:
        body["user_id"] = user_id
    response = requests.post(profiler_url, json=body, timeout=max(5, int(timeout_sec)))
    response.raise_for_status()
    data = response.json()
    if not isinstance(data, dict):
        raise ValueError("Profiler API returned invalid payload")
    return data


def _analyze(
    mode: str,
    api_endpoint: str,
    api_timeout_sec: int,
    text: str,
    url: str,
    image_file: Any,
) -> tuple[dict[str, Any], str, dict[str, Any]]:
    working_text = (text or "").strip()
    working_url = (url or "").strip() or None
    source = "image" if image_file is not None else "text"
    image_base64 = ""
    if image_file is not None:
        try:
            image_bytes = image_file.getvalue()
            image_base64 = base64.b64encode(image_bytes).decode("utf-8")
        except Exception:
            image_base64 = ""

    if not working_url:
        working_url = _first_url(working_text)

    if not working_text and working_url:
        working_text = t("analysis.url_only_fallback").format(url=working_url)

    if not working_text and not image_base64:
        raise ValueError(t("error.empty_input"))

    payload = AnalyzeRequest(text=working_text, url=working_url, source=source, image_base64=image_base64 or None)
    result = _run_api(payload, api_endpoint, api_timeout_sec) if mode == "api" else _run_direct(payload)
    return result, working_text, {}


def _render_radar_hint(query_text: str) -> None:
    st.markdown(f"### {t('radar.title')}")
    st.markdown(f"**{t('radar.latest_tips')}**")

    trends = load_trends()
    if trends:
        for idx, item in enumerate(top_trends(trends, top_n=3), start=1):
            st.write(f"{idx}. {item.get('title', '')}")
            st.caption(f"{t('radar.updated')}: {item.get('updated_at', '')}")
    else:
        st.write(f"- {t('radar.placeholder.1')}")
        st.write(f"- {t('radar.placeholder.2')}")
        st.write(f"- {t('radar.placeholder.3')}")

    st.markdown(f"**{t('radar.similar_title')}**")
    matched = match_trends(query_text, trends, top_k=3) if trends else []
    if not matched:
        st.info(t("radar.no_match"))
        return

    for item in matched:
        st.write(f"- {item.get('title', '')} ({t('radar.score')}: {float(item.get('score', 0.0)):.2f})")
        keywords = item.get("matched_keywords", []) if isinstance(item.get("matched_keywords"), list) else []
        if keywords:
            chips = " ".join(f"`{str(word).strip()}`" for word in keywords if str(word).strip())
            st.markdown(f"{t('radar.matched_keywords')}: {chips}")
        links = item.get("source_links", []) if isinstance(item.get("source_links"), list) else []
        if links:
            st.markdown(f"{t('radar.links')}:")
            for link in links[:2]:
                st.markdown(f"- {link}")


def main() -> None:
    set_lang(LANG_ZH_TW)

    if "input_text" not in st.session_state:
        st.session_state["input_text"] = ""
    if "input_url" not in st.session_state:
        st.session_state["input_url"] = ""
    if "dashboard_mode" not in st.session_state:
        st.session_state["dashboard_mode"] = DEFAULT_MODE
    if "ui_mode" not in st.session_state:
        st.session_state["ui_mode"] = DEFAULT_UI_MODE
    if "api_timeout_sec" not in st.session_state:
        st.session_state["api_timeout_sec"] = DEFAULT_API_TIMEOUT
    if "show_advanced" not in st.session_state:
        st.session_state["show_advanced"] = False
    if "tracker_result" not in st.session_state:
        st.session_state["tracker_result"] = None
    if "tracker_locale" not in st.session_state:
        st.session_state["tracker_locale"] = "zh-TW"
    if "verifier_result" not in st.session_state:
        st.session_state["verifier_result"] = None
    if "verifier_locale" not in st.session_state:
        st.session_state["verifier_locale"] = "zh-TW"
    if "profiler_result" not in st.session_state:
        st.session_state["profiler_result"] = None
    if "profiler_session_id" not in st.session_state:
        st.session_state["profiler_session_id"] = ""
    if "profiler_user_id" not in st.session_state:
        st.session_state["profiler_user_id"] = ""

    st.set_page_config(page_title=t("app.page_title"), layout="wide")

    st.markdown(
        """
<style>
/* ??????????????????????????????????????????????
   LIFESHIELD-AI  繚  Dark Cyber Theme
   ?????????????????????????????????????????????? */

/* ?? Token palette ?? */
:root {
    --bg-base:        #0d1117;
    --bg-surface:     #161b22;
    --bg-raised:      #21262d;
    --border:         #30363d;
    --border-hover:   #58a6ff;
    --accent:         #58a6ff;
    --accent-dim:     rgba(88,166,255,0.18);
    --text-primary:   #e6edf3;
    --text-secondary: #8b949e;
    --text-muted:     #6e7681;
    --risk-high:      #f85149;
    --risk-high-bg:   rgba(248,81,73,0.10);
    --risk-high-glow: rgba(248,81,73,0.28);
    --risk-med:       #d29922;
    --risk-med-bg:    rgba(210,153,34,0.10);
    --risk-med-glow:  rgba(210,153,34,0.28);
    --risk-low:       #3fb950;
    --risk-low-bg:    rgba(63,185,80,0.10);
    --risk-low-glow:  rgba(63,185,80,0.28);
}

/* ?? Base background ?? */
html, body,
[data-testid="stAppViewContainer"],
section[data-testid="stMain"],
section[data-testid="stMain"] > div {
    background-color: var(--bg-base) !important;
}
[data-testid="stHeader"] {
    background-color: var(--bg-base) !important;
    border-bottom: 1px solid var(--border) !important;
}

/* ?? Global text ?? */
body, p, div, span, li,
.stMarkdown, .stMarkdown p { color: var(--text-primary) !important; }
h1, h2, h3, h4 { color: var(--text-primary) !important; }
.stCaption, [data-testid="stCaptionContainer"] p { color: var(--text-muted) !important; }

/* ?? Sidebar ?? */
section[data-testid="stSidebar"] {
    background-color: var(--bg-surface) !important;
    border-right: 1px solid var(--border) !important;
}
section[data-testid="stSidebar"] * { color: var(--text-primary) !important; }
section[data-testid="stSidebar"] label { color: var(--text-secondary) !important; font-size: 13px !important; }
section[data-testid="stSidebar"] h2 { color: var(--text-primary) !important; font-weight: 700 !important; }

/* ?? Hero block ?? */
.ls-hero {
    background: linear-gradient(135deg, var(--bg-surface) 0%, var(--bg-raised) 100%);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 28px 32px;
    margin-bottom: 24px;
    position: relative;
    overflow: hidden;
}
.ls-hero::after {
    content: '';
    position: absolute;
    top: -80px; right: -80px;
    width: 260px; height: 260px;
    background: radial-gradient(circle, var(--accent-dim) 0%, transparent 70%);
    border-radius: 50%;
    pointer-events: none;
}
.ls-hero-title {
    font-size: 26px;
    font-weight: 800;
    background: linear-gradient(90deg, #58a6ff 0%, #79c0ff 55%, #a5d6ff 100%);
    -webkit-background-clip: text;
    -webkit-text-fill-color: transparent;
    letter-spacing: -0.3px;
    margin: 0 0 6px;
}
.ls-hero-sub { font-size: 14px; color: var(--text-secondary) !important; margin: 0; }

/* ?? Sidebar brand badge ?? */
.sb-brand {
    background: linear-gradient(135deg, #1f6feb 0%, #388bfd 100%);
    border-radius: 10px;
    padding: 14px 16px;
    margin-bottom: 18px;
    text-align: center;
}
.sb-brand-title { font-size: 15px; font-weight: 800; color: #fff !important; letter-spacing: 0.5px; }
.sb-brand-sub   { font-size: 11px; color: rgba(255,255,255,0.72) !important; margin-top: 2px; }
.sb-divider     { border-top: 1px solid var(--border); margin: 14px 0; }

/* ?? Section label ?? */
.ls-label {
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 1.8px;
    text-transform: uppercase;
    color: var(--accent) !important;
    margin: 22px 0 10px;
}

/* ?? Guide cards ?? */
.guide-card {
    background: var(--bg-surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 20px 14px;
    text-align: center;
    transition: border-color 0.2s, box-shadow 0.2s;
    height: 100%;
}
.guide-card:hover {
    border-color: var(--accent);
    box-shadow: 0 0 0 3px var(--accent-dim);
}
.guide-icon { font-size: 26px; }
.guide-num  {
    font-size: 11px; font-weight: 700; letter-spacing: 1.5px;
    color: var(--accent) !important; margin: 6px 0 4px;
}
.guide-text { font-size: 13px; color: var(--text-secondary) !important; line-height: 1.55; }

/* ?? Inputs ?? */
.stTextArea textarea, .stTextInput input {
    background: var(--bg-raised) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px !important;
    color: var(--text-primary) !important;
    font-size: 14px !important;
}
.stTextArea textarea:focus, .stTextInput input:focus {
    border-color: var(--accent) !important;
    box-shadow: 0 0 0 3px var(--accent-dim) !important;
}
.stTextArea label, .stTextInput label { color: var(--text-secondary) !important; font-size: 13px !important; }
.stSelectbox > div > div {
    background: var(--bg-raised) !important;
    border-color: var(--border) !important;
    color: var(--text-primary) !important;
    border-radius: 10px !important;
}
.stSelectbox label { color: var(--text-secondary) !important; font-size: 13px !important; }
[data-testid="stFileUploader"] {
    background: var(--bg-raised) !important;
    border: 1px dashed var(--border) !important;
    border-radius: 10px !important;
}
[data-testid="stFileUploader"] * { color: var(--text-secondary) !important; }

/* ?? Primary button ?? */
.stButton > button[kind="primary"] {
    background: linear-gradient(135deg, #1f6feb 0%, #388bfd 100%) !important;
    border: none !important;
    border-radius: 10px !important;
    color: #fff !important;
    font-weight: 600 !important;
    font-size: 15px !important;
    padding: 12px !important;
    box-shadow: 0 4px 14px rgba(31,111,235,0.40) !important;
    transition: box-shadow 0.2s !important;
}
.stButton > button[kind="primary"]:hover {
    box-shadow: 0 6px 22px rgba(31,111,235,0.58) !important;
}
.stButton > button:not([kind="primary"]) {
    background: var(--bg-raised) !important;
    border: 1px solid var(--border) !important;
    color: var(--text-primary) !important;
    border-radius: 10px !important;
}

/* ?? Tabs ?? */
.stTabs [data-baseweb="tab-list"] {
    background: var(--bg-surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: 12px !important;
    padding: 5px !important;
    gap: 4px !important;
}
.stTabs [data-baseweb="tab"] {
    border-radius: 8px !important;
    color: var(--text-secondary) !important;
    font-weight: 600 !important;
    font-size: 14px !important;
}
.stTabs [aria-selected="true"] {
    background: var(--bg-raised) !important;
    color: var(--text-primary) !important;
    border: 1px solid var(--border) !important;
}

/* ?? Risk badge ?? */
.risk-badge {
    border-radius: 14px;
    padding: 28px 32px;
    font-size: 36px;
    font-weight: 800;
    text-align: center;
    margin: 12px 0 8px;
    letter-spacing: 0.5px;
}
.risk-high   { background: var(--risk-high-bg); border: 1px solid var(--risk-high);
               color: var(--risk-high) !important; box-shadow: 0 0 32px var(--risk-high-glow); }
.risk-medium { background: var(--risk-med-bg);  border: 1px solid var(--risk-med);
               color: var(--risk-med)  !important; box-shadow: 0 0 32px var(--risk-med-glow);  }
.risk-low    { background: var(--risk-low-bg);  border: 1px solid var(--risk-low);
               color: var(--risk-low)  !important; box-shadow: 0 0 32px var(--risk-low-glow);  }

/* ?? Action items ?? */
.action-item {
    background: var(--bg-surface);
    border: 1px solid var(--border);
    border-left: 3px solid var(--accent);
    border-radius: 0 10px 10px 0;
    padding: 12px 16px;
    margin: 8px 0;
    font-size: 14px;
    color: var(--text-primary) !important;
    line-height: 1.6;
}
.action-num { font-weight: 700; color: var(--accent) !important; margin-right: 8px; }

/* ?? Expanders ?? */
[data-testid="stExpander"] {
    background: var(--bg-surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: 10px !important;
}
[data-testid="stExpander"] summary { color: var(--text-primary) !important; }

/* ?? Metrics ?? */
[data-testid="stMetric"] {
    background: var(--bg-surface) !important;
    border: 1px solid var(--border) !important;
    border-radius: 12px !important;
    padding: 16px !important;
}
[data-testid="stMetricLabel"] { color: var(--text-secondary) !important; }
[data-testid="stMetricValue"] { color: var(--text-primary) !important; }

/* ?? Code blocks ?? */
.stCode, pre { background: var(--bg-raised) !important; border: 1px solid var(--border) !important; border-radius: 8px !important; }

/* ?? Alerts ?? */
[data-testid="stAlert"] { background: var(--bg-surface) !important; border-radius: 10px !important; }

/* ?? Dataframe ?? */
[data-testid="stDataFrame"] { background: var(--bg-surface) !important; border-radius: 10px !important; }

/* ?? Scrollbar ?? */
::-webkit-scrollbar { width: 6px; height: 6px; }
::-webkit-scrollbar-track { background: var(--bg-base); }
::-webkit-scrollbar-thumb { background: var(--border); border-radius: 3px; }
::-webkit-scrollbar-thumb:hover { background: var(--text-muted); }

/* ?? Divider ?? */
hr { border-color: var(--border) !important; }
</style>
""",
        unsafe_allow_html=True,
    )

    # ?? Hero header ??
    st.markdown(
        f"""<div class="ls-hero">
<div class="ls-hero-title">🔎 {t("app.title")}</div>
<div class="ls-hero-sub">{t("app.subtitle")}</div>
</div>""",
        unsafe_allow_html=True,
    )

    settings = get_settings()
    audit_path = settings.resolved_audit_log_path
    memory_path = settings.resolved_memory_store_path
    api_endpoint = DEFAULT_API_URL
    audit_limit = 20
    memory_limit = 20

    with st.sidebar:
        st.markdown(
            f"""<div class="sb-brand">
<div class="sb-brand-title">🛡️ LifeShield AI</div>
<div class="sb-brand-sub">Fraud Detection Platform</div>
</div>""",
            unsafe_allow_html=True,
        )
        st.markdown(f'<div class="ls-label">{t("sidebar.header")}</div>', unsafe_allow_html=True)
        st.selectbox(
            t("sidebar.ui_mode"),
            options=["senior", "radar", "pro"],
            key="ui_mode",
            format_func=lambda value: t(f"ui_mode.option.{value}"),
        )
        st.selectbox(
            t("sidebar.mode"),
            options=["direct", "api"],
            key="dashboard_mode",
            format_func=lambda value: t(f"mode.{value}"),
        )
        st.checkbox(t("sidebar.advanced_toggle"), key="show_advanced")

        if st.session_state.get("show_advanced", False):
            with st.expander(t("sidebar.advanced_header"), expanded=False):
                api_endpoint = st.text_input(
                    t("sidebar.api_endpoint"),
                    value=DEFAULT_API_URL,
                    disabled=(st.session_state.get("dashboard_mode") != "api"),
                )
                st.session_state["api_timeout_sec"] = int(
                    st.slider(
                        t("sidebar.api_timeout"),
                        min_value=10,
                        max_value=120,
                        value=int(st.session_state.get("api_timeout_sec", DEFAULT_API_TIMEOUT)),
                        step=5,
                        disabled=(st.session_state.get("dashboard_mode") != "api"),
                    )
                )
                audit_limit = int(st.slider(t("sidebar.audit_rows"), min_value=5, max_value=100, value=20, step=5))
                memory_limit = int(st.slider(t("sidebar.memory_rows"), min_value=5, max_value=100, value=20, step=5))
        st.markdown('<div class="sb-divider"></div>', unsafe_allow_html=True)
        st.caption(t("sidebar.caption"))

    st.markdown(f'<div class="ls-label">{t("guide.title")}</div>', unsafe_allow_html=True)
    _g1, _g2, _g3 = st.columns(3)
    for _col, _icon, _num, _text in [
        (_g1, "1", "STEP 1", t("guide.step1")),
        (_g2, "2", "STEP 2", t("guide.step2")),
        (_g3, "3", "STEP 3", t("guide.step3")),
    ]:
        with _col:
            st.markdown(
                f"""<div class="guide-card">
<div class="guide-icon">{_icon}</div>
<div class="guide-num">{_num}</div>
<div class="guide-text">{_text}</div>
</div>""",
                unsafe_allow_html=True,
            )
    _col_left, _col_right = st.columns([3, 2], gap="medium")
    with _col_left:
        st.text_area(t("input.text_label"), key="input_text", height=180, placeholder=t("input.text_placeholder"))
    with _col_right:
        st.text_input(t("input.url_label"), key="input_url", placeholder=t("input.url_placeholder"))
        image_file = st.file_uploader(
            t("input.image_label"),
            type=["png", "jpg", "jpeg", "webp"],
            key="uploaded_image",
        )

    if st.button(t("button.analyze"), type="primary", use_container_width=True):
        st.session_state["analysis_error_kind"] = ""
        st.session_state["analysis_error_message"] = ""
        try:
            with st.spinner(t("status.analyzing")):
                result, submitted_text, ocr_debug = _analyze(
                    mode=str(st.session_state.get("dashboard_mode", DEFAULT_MODE)),
                    api_endpoint=api_endpoint,
                    api_timeout_sec=int(st.session_state.get("api_timeout_sec", DEFAULT_API_TIMEOUT)),
                    text=str(st.session_state.get("input_text", "")),
                    url=str(st.session_state.get("input_url", "")),
                    image_file=image_file,
                )
            st.session_state["analysis_result"] = result
            st.session_state["analysis_input_text"] = submitted_text
            st.session_state["submitted_preview"] = redact_pii(submitted_text)
            st.session_state["ocr_debug"] = ocr_debug
            st.success(t("status.completed"))
        except requests.exceptions.Timeout:
            st.session_state["analysis_error_kind"] = "timeout"
            st.error(t("error.api_timeout"))
        except requests.exceptions.RequestException as exc:
            st.session_state["analysis_error_kind"] = "api"
            st.error(f"{t('error.api_failed')} ({exc})")
        except Exception as exc:
            st.session_state["analysis_error_kind"] = "general"
            st.error(f"{t('error.analyze_failed')}: {exc}")

    if (
        str(st.session_state.get("dashboard_mode", DEFAULT_MODE)) == "api"
        and str(st.session_state.get("analysis_error_kind", "")) in {"timeout", "api"}
    ):
        if st.button(t("button.switch_direct"), use_container_width=True):
            st.session_state["dashboard_mode"] = "direct"
            st.rerun()

    st.markdown('<div class="ls-label">🔎 分析結果說明</div>', unsafe_allow_html=True)
    tabs = st.tabs([t("tabs.analysis"), t("tabs.tracker"), "Verifier", "Profiler", t("tabs.audit"), t("tabs.memory")])
    result = st.session_state.get("analysis_result")

    with tabs[0]:
        if not isinstance(result, dict):
            st.info(t("analysis.empty"))
        else:
            ui_mode = str(st.session_state.get("ui_mode", DEFAULT_UI_MODE))
            render_summary(result=result, ui_mode=ui_mode)
            render_actions(result=result, ui_mode=ui_mode)
            render_sentinel_signal_cards(result=result)
            render_embedding_anomaly_card(result=result)
            if ui_mode == "radar":
                query_text = str(st.session_state.get("analysis_input_text", st.session_state.get("input_text", "")))
                _render_radar_hint(query_text)
            render_details(
                result=result,
                submitted_preview=str(st.session_state.get("submitted_preview", "")),
                ocr_debug=st.session_state.get("ocr_debug", {}),
                audit_path=audit_path,
                ui_mode=ui_mode,
            )
            if ui_mode == "pro":
                st.markdown(f"### {t('pro.title')}")
                with st.expander(t("pro.raw_result"), expanded=False):
                    st.json(_redact_value(result))

    # ?? Tracker tab ???????????????????????????????????????????????????????????
    with tabs[1]:
        tracker_text = str(st.session_state.get("input_text", "")).strip()

        # ?? Input preview + locale selector ??
        _tc_left, _tc_right = st.columns([4, 1], gap="small")
        with _tc_left:
            st.markdown(f'<div class="ls-label">{t("tracker.input_preview")}</div>', unsafe_allow_html=True)
            st.markdown(
                f"<div style='background:#161b22;border:1px solid #30363d;border-radius:8px;"
                f"padding:10px 14px;font-size:13px;color:#8b949e;min-height:36px;"
                f"word-break:break-all;'>"
                f"{redact_pii(tracker_text[:200]) if tracker_text else '<span style=\"color:#6e7681;\">尚未輸入追蹤文字</span>'}"
                f"</div>",
                unsafe_allow_html=True,
            )
        with _tc_right:
            st.markdown(f'<div class="ls-label">{t("tracker.locale_label")}</div>', unsafe_allow_html=True)
            st.selectbox(
                t("tracker.locale_label"),
                options=["zh-TW", "en-US"],
                key="tracker_locale",
                label_visibility="collapsed",
            )

        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)

        # ?? Run button ??
        if st.button(t("tracker.run_button"), type="primary", use_container_width=True):
            if not tracker_text:
                st.warning(t("tracker.empty"))
            else:
                try:
                    with st.spinner(t("tracker.running")):
                        locale_val = str(st.session_state.get("tracker_locale", "zh-TW"))
                        mode_val = str(st.session_state.get("dashboard_mode", DEFAULT_MODE))
                        if mode_val == "api":
                            tracker_data = _run_tracker_api(
                                text=tracker_text,
                                locale=locale_val,
                                api_endpoint=api_endpoint,
                                timeout_sec=int(st.session_state.get("api_timeout_sec", DEFAULT_API_TIMEOUT)),
                            )
                        else:
                            tracker_data = _run_tracker_direct(
                                text=tracker_text,
                                locale=locale_val,
                            )
                    st.session_state["tracker_result"] = tracker_data
                    st.success(t("tracker.completed"))
                except requests.exceptions.Timeout:
                    st.error(t("error.api_timeout"))
                except requests.exceptions.RequestException as exc:
                    st.error(f"{t('error.api_failed')} ({exc})")
                except Exception as exc:
                    st.error(f"Tracker failed: {exc}")

        # ?? Results ??
        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        tracker_result = st.session_state.get("tracker_result")
        if not isinstance(tracker_result, dict):
            st.info(t("tracker.no_result"))
        else:
            render_tracker_panel(tracker_result)

    with tabs[2]:
        verifier_text = str(st.session_state.get("input_text", "")).strip()
        _vc_left, _vc_right = st.columns([4, 1], gap="small")
        with _vc_left:
            st.markdown('<div class="ls-label">Verifier input</div>', unsafe_allow_html=True)
            st.markdown(
                f"<div style='background:#161b22;border:1px solid #30363d;border-radius:8px;"
                f"padding:10px 14px;font-size:13px;color:#8b949e;min-height:36px;word-break:break-all;'>"
                f"{redact_pii(verifier_text[:220]) if verifier_text else 'No text yet'}"
                f"</div>",
                unsafe_allow_html=True,
            )
        with _vc_right:
            st.markdown('<div class="ls-label">locale</div>', unsafe_allow_html=True)
            st.selectbox(
                "locale",
                options=["zh-TW", "en-US"],
                key="verifier_locale",
                label_visibility="collapsed",
            )

        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        if st.button("Run Verifier", type="primary", use_container_width=True):
            if not verifier_text:
                st.warning("Please enter text first.")
            else:
                try:
                    with st.spinner("Running verifier..."):
                        locale_val = str(st.session_state.get("verifier_locale", "zh-TW"))
                        mode_val = str(st.session_state.get("dashboard_mode", DEFAULT_MODE))
                        if mode_val == "api":
                            verifier_data = _run_verifier_api(
                                text=verifier_text,
                                locale=locale_val,
                                api_endpoint=api_endpoint,
                                timeout_sec=int(st.session_state.get("api_timeout_sec", DEFAULT_API_TIMEOUT)),
                            )
                        else:
                            verifier_data = _run_verifier_direct(
                                text=verifier_text,
                                locale=locale_val,
                            )
                    st.session_state["verifier_result"] = verifier_data
                    st.success("Verifier completed.")
                except requests.exceptions.Timeout:
                    st.error(t("error.api_timeout"))
                except requests.exceptions.RequestException as exc:
                    st.error(f"{t('error.api_failed')} ({exc})")
                except Exception as exc:
                    st.error(f"Verifier failed: {exc}")

        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        verifier_result = st.session_state.get("verifier_result")
        if not isinstance(verifier_result, dict):
            st.info("No verifier result yet.")
        else:
            render_verifier_panel(verifier_result)

    with tabs[3]:
        profiler_text = str(st.session_state.get("input_text", "")).strip()
        _pc_left, _pc_right = st.columns([4, 2], gap="small")
        with _pc_left:
            st.markdown('<div class="ls-label">Profiler input</div>', unsafe_allow_html=True)
            st.markdown(
                f"<div style='background:#161b22;border:1px solid #30363d;border-radius:8px;"
                f"padding:10px 14px;font-size:13px;color:#8b949e;min-height:36px;word-break:break-all;'>"
                f"{redact_pii(profiler_text[:220]) if profiler_text else 'No text yet'}"
                f"</div>",
                unsafe_allow_html=True,
            )
        with _pc_right:
            st.markdown('<div class="ls-label">Session/User</div>', unsafe_allow_html=True)
            st.text_input("session_id", key="profiler_session_id")
            st.text_input("user_id", key="profiler_user_id")

        st.markdown("<div style='height:8px'></div>", unsafe_allow_html=True)
        if st.button("Run Profiler", type="primary", use_container_width=True):
            if not profiler_text:
                st.warning("Please enter text first.")
            else:
                try:
                    with st.spinner("Running profiler..."):
                        mode_val = str(st.session_state.get("dashboard_mode", DEFAULT_MODE))
                        session_id = str(st.session_state.get("profiler_session_id", "")).strip()
                        user_id = str(st.session_state.get("profiler_user_id", "")).strip()
                        if mode_val == "api":
                            profiler_data = _run_profiler_api(
                                text=profiler_text,
                                session_id=session_id,
                                user_id=user_id,
                                api_endpoint=api_endpoint,
                                timeout_sec=int(st.session_state.get("api_timeout_sec", DEFAULT_API_TIMEOUT)),
                            )
                        else:
                            profiler_data = _run_profiler_direct(
                                text=profiler_text,
                                session_id=session_id,
                                user_id=user_id,
                            )
                    st.session_state["profiler_result"] = profiler_data
                    st.success("Profiler completed.")
                except requests.exceptions.Timeout:
                    st.error(t("error.api_timeout"))
                except requests.exceptions.RequestException as exc:
                    st.error(f"{t('error.api_failed')} ({exc})")
                except Exception as exc:
                    st.error(f"Profiler failed: {exc}")

        st.markdown("<div style='height:4px'></div>", unsafe_allow_html=True)
        profiler_result = st.session_state.get("profiler_result")
        if not isinstance(profiler_result, dict):
            st.info("No profiler result yet.")
        else:
            render_profiler_panel(profiler_result)

    with tabs[4]:
        st.caption(f"{t('source.label')}: {audit_path}")
        render_audit_panel(audit_path=audit_path, limit=audit_limit)

    with tabs[5]:
        st.caption(f"{t('source.label')}: {memory_path}")
        render_memory_panel(memory_path=memory_path, limit=memory_limit)


if __name__ == "__main__":
    main()


