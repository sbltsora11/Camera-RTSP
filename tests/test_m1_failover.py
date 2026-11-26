"""M1 fault injection: pose failures must leave the V1 alert path usable."""
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from camera_guard.app import CameraGuard
from camera_guard.domain.types import Detection, FramePacket
from camera_guard.inference.pose_worker import PoseWorkerError


@pytest.mark.parametrize("phase,error", [
    ("load", FileNotFoundError("missing model")),
    ("load", PoseWorkerError("Pose model initialization failed")),
    ("inference", RuntimeError("DirectML device removed")),
    ("inference", MemoryError("VRAM allocation failed")),
    ("inference", PoseWorkerError("Pose worker stopped (exit code 87)")),
])
def test_pose_fault_keeps_v1_creating_events(tmp_path, monkeypatch, phase, error):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RTSP_URL", raising=False)
    config = tmp_path / "config.yaml"
    source = Path(__file__).parents[1] / "config/config.example.yaml"
    config.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    guard = CameraGuard(config)
    guard.update_settings(1, {"v2": {"enabled": True, "fall_enabled": True,
                                    "inactivity_enabled": True, "source_freshness_waived": True}})
    clock, sequence = [100.], [0]
    closed, loads, detections = [], [], []
    monkeypatch.setattr("camera_guard.app.time", SimpleNamespace(monotonic=lambda: clock[0]))
    monkeypatch.setattr("camera_guard.app.schedule_active", lambda *_: True)
    monkeypatch.setattr(guard, "_set_preview", lambda *_: None)

    def detect(*_):
        detections.append(sequence[0])
        return [Detection(10, 10, 60, 95, .9)]

    original = SimpleNamespace(backend="DirectML", detect=detect)
    guard.detector = original

    def estimate(*_):
        raise error

    def load(*_):
        loads.append(True)
        if phase == "load":
            raise error
        return SimpleNamespace(estimate=estimate, backend="DirectML", close=lambda: closed.append(True))

    monkeypatch.setattr("camera_guard.app.PoseWorker", load)

    def next_frame(*_, **__):
        sequence[0] += 1
        if sequence[0] > 12:
            guard.stop.set()
            return None
        clock[0] += .25
        return FramePacket("c6n", sequence[0], datetime.now(timezone.utc), clock[0],
                           np.ones((100, 100, 3), dtype=np.uint8))

    monkeypatch.setattr(guard.buffer, "after", next_frame)
    try:
        guard._process()
        events = guard.store.list_events(20, 0, None, None, None)
        assert events["total"] == 1
        event = events["items"][0]
        assert event["kind"] == "person_present" and event["send_status"] == "pending"
        assert Path(event["photo_path"]).is_file()
        assert guard.detector is original and guard.detector_error is None
        assert len(detections) == 12 and len(loads) == 1
        assert guard.pose_detector is None and guard.v2_error is not None
        assert guard.status()["v2"]["quality"] == "UNKNOWN"
        assert guard.status()["v2"]["tracks"] == []
        assert closed == ([True] if phase == "inference" else [])
    finally:
        guard.shutdown()
