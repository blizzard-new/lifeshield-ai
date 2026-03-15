from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from hashlib import sha1
from pathlib import Path
from typing import Any

from app.agents.profiler_engine.schemas import BehaviorMetrics


def _now_iso_from_ts(ts: float) -> str:
    return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()


def _norm(text: str) -> str:
    return " ".join((text or "").split()).strip().lower()


def _hash(text: str) -> str:
    return sha1(_norm(text).encode("utf-8")).hexdigest()


class BehaviorStore:
    def __init__(
        self,
        path: str | Path,
        window_sec: int = 600,
        decay_window_sec: int = 1800,
        max_history: int = 120,
    ) -> None:
        self.path = Path(path)
        self.window_sec = max(60, int(window_sec))
        self.decay_window_sec = max(300, int(decay_window_sec))
        self.max_history = max(20, int(max_history))
        self._lock = threading.Lock()
        self._state: dict[str, Any] | None = None

    def update(
        self,
        *,
        key: str,
        text: str,
        url_count: int,
        transfer_or_otp_flag: int,
        now_ts: float | None = None,
    ) -> BehaviorMetrics:
        now = float(now_ts if now_ts is not None else time.time())
        state_key = str(key or "anon").strip() or "anon"
        signature = _hash(text)

        with self._lock:
            payload = self._load_state()
            row = payload.get(state_key, {})
            if not isinstance(row, dict):
                row = {}
            history = row.get("history", [])
            if not isinstance(history, list):
                history = []

            last_seen = float(row.get("last_seen", 0.0) or 0.0)
            decay_delta = 0.0
            if last_seen > 0:
                elapsed = now - last_seen
                if elapsed >= self.decay_window_sec:
                    steps = int(elapsed // self.decay_window_sec)
                    decay_delta = -min(20.0, float(steps * 5))

            history.append(
                {
                    "ts": now,
                    "text_sig": signature,
                    "url_count": int(max(0, url_count)),
                    "transfer_or_otp": int(1 if transfer_or_otp_flag else 0),
                }
            )
            min_keep_ts = now - max(self.decay_window_sec * 3, self.window_sec * 2)
            trimmed = [item for item in history if isinstance(item, dict) and float(item.get("ts", 0.0) or 0.0) >= min_keep_ts]
            if len(trimmed) > self.max_history:
                trimmed = trimmed[-self.max_history :]

            window_rows = [item for item in trimmed if float(item.get("ts", 0.0) or 0.0) >= (now - self.window_sec)]
            message_count_window = len(window_rows)
            link_count_window = sum(int(item.get("url_count", 0) or 0) for item in window_rows)
            transfer_otp_count_window = sum(int(item.get("transfer_or_otp", 0) or 0) for item in window_rows)

            repeat_ratio = 0.0
            if message_count_window > 0:
                freq: dict[str, int] = {}
                for item in window_rows:
                    sig = str(item.get("text_sig", "")).strip()
                    if not sig:
                        continue
                    freq[sig] = freq.get(sig, 0) + 1
                if freq:
                    repeat_ratio = max(freq.values()) / max(1, message_count_window)

            escalation_delta = 0.0
            if message_count_window >= 5:
                escalation_delta += 10.0
            if message_count_window >= 3 and repeat_ratio >= 0.6:
                escalation_delta += 10.0
            if link_count_window >= 4:
                escalation_delta += 8.0
            if transfer_otp_count_window >= 2:
                escalation_delta += 15.0
            escalation_delta = min(35.0, escalation_delta)

            risk_delta = round(escalation_delta + decay_delta, 4)

            payload[state_key] = {
                "last_seen": now,
                "history": trimmed,
            }
            self._save_state(payload)

        return BehaviorMetrics(
            key=state_key,
            message_count_window=message_count_window,
            repeat_ratio=round(repeat_ratio, 4),
            link_count_window=link_count_window,
            transfer_otp_count_window=transfer_otp_count_window,
            escalation_delta=round(escalation_delta, 4),
            decay_delta=round(decay_delta, 4),
            risk_delta=risk_delta,
            history_size=len(trimmed),
            last_seen_at=_now_iso_from_ts(now),
        )

    def _load_state(self) -> dict[str, Any]:
        if self._state is not None:
            return self._state
        if not self.path.exists():
            self._state = {}
            return self._state
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        self._state = payload
        return self._state

    def _save_state(self, payload: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        tmp_path.replace(self.path)
        self._state = payload
