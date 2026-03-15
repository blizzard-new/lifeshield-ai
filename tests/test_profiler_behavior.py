from __future__ import annotations

from pathlib import Path

from app.agents.profiler_engine.behavior_store import BehaviorStore


def test_behavior_escalation(tmp_path: Path) -> None:
    path = tmp_path / "behavior.json"
    store = BehaviorStore(path=path, window_sec=600, decay_window_sec=1800)

    metrics = None
    for idx in range(5):
        metrics = store.update(
            key="session-a",
            text="請先匯款，並提供 OTP",
            url_count=1,
            transfer_or_otp_flag=1,
            now_ts=1000.0 + idx * 20.0,
        )

    assert metrics is not None
    assert metrics.message_count_window >= 5
    assert metrics.escalation_delta > 0.0
    assert metrics.risk_delta > 0.0


def test_behavior_decay(tmp_path: Path) -> None:
    path = tmp_path / "behavior.json"
    store = BehaviorStore(path=path, window_sec=600, decay_window_sec=1800)

    _ = store.update(
        key="session-b",
        text="normal message",
        url_count=0,
        transfer_or_otp_flag=0,
        now_ts=1000.0,
    )
    metrics2 = store.update(
        key="session-b",
        text="normal message",
        url_count=0,
        transfer_or_otp_flag=0,
        now_ts=1000.0 + 4000.0,
    )

    assert metrics2.decay_delta < 0.0
