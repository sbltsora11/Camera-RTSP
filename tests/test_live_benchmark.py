from pathlib import Path
import json
import os
import time
from types import SimpleNamespace
from datetime import datetime, timezone

import numpy as np
import pytest

from camera_guard.domain.types import FramePacket
from scripts.benchmark_live import process_sample, run, timing


def test_timing_uses_milliseconds_and_handles_no_frames():
    assert timing([]) == {"count": 0, "p50_ms": None, "p95_ms": None, "max_ms": None}
    result = timing([.01, .02, .03])
    assert result["count"] == 3
    assert result["p50_ms"] == pytest.approx(20)
    assert result["p95_ms"] == pytest.approx(29)


@pytest.mark.parametrize("seconds", [0, -1, 3601, float("nan"), float("inf")])
def test_invalid_duration_does_not_create_output_or_open_camera(tmp_path: Path, seconds):
    with pytest.raises(ValueError):
        run(tmp_path / "missing.yaml", tmp_path / "output", seconds)
    assert not (tmp_path / "output").exists()


@pytest.mark.skipif(os.name != "nt", reason="Windows process counters")
def test_process_memory_counters():
    result = process_sample(os.getpid())
    assert result["pid"] == os.getpid()
    assert result["rss_mib"] > 0
    assert result["commit_mib"] > 0


@pytest.mark.parametrize("use_pose", [False, True])
@pytest.mark.parametrize("profile", [False, True])
def test_short_run_writes_metrics_and_releases_reader_and_lock(tmp_path, monkeypatch, use_pose, profile):
    import scripts.benchmark_live as live
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RTSP_URL", "test-only")
    config = tmp_path / "config.yaml"
    config.write_text((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    monkeypatch.setattr(live, "gpu_sample", lambda: None)
    closed = []

    class Detector:
        backend = "DirectML"

        def __init__(self, *_, **kwargs):
            if use_pose:
                assert kwargs["profile_prefix"] == (tmp_path / "output/pose-profile" if profile else None)
            self.session = SimpleNamespace(end_profiling=lambda: "test-profile.json" if profile else pytest.fail("Profiling disabled"))

        def detect(self, *_):
            return []

        def estimate(self, frame, confidence):
            assert frame.image.shape == (100, 100, 3)
            return []

    class Reader:
        process = None
        connected = True
        error = None
        sequence = 0

        def __init__(self, camera, url, buffer, stop):
            self.buffer, self.stop = buffer, stop

        def run(self):
            while not self.stop.is_set():
                self.sequence += 1
                self.buffer.put(FramePacket("c6n", self.sequence, datetime.now(timezone.utc), time.monotonic(), np.zeros((100, 100, 3), dtype=np.uint8)))
                self.stop.wait(.01)

        def shutdown(self):
            closed.append(True)

    monkeypatch.setattr(live, "CameraReader", Reader)
    monkeypatch.setattr(live, "PersonDetector", Detector)
    monkeypatch.setattr(live, "PoseDetector", Detector)
    if use_pose:
        monkeypatch.setattr(live, "crop_roi", lambda *_: pytest.fail("Pose must infer the full frame"))
    output = tmp_path / "output"
    model = tmp_path / "pose.onnx"
    model.write_bytes(b"test model")
    result = run(config, output, .08, model if use_pose else None, profile=profile)
    assert result["status"] == "completed"
    assert result["processed_frames"] >= 1
    assert result["inference_errors"] == 0
    assert result["profiling_enabled"] == (use_pose and profile)
    assert result["source_latency_ms"] is None
    if use_pose:
        import hashlib
        assert result["pose_model_sha256"] == hashlib.sha256(model.read_bytes()).hexdigest()
        assert result["pose_input_region"] == "full_frame"
    rows = [json.loads(line) for line in (output / "samples.jsonl").read_text().splitlines()]
    gaps = [b["sample_time"] - a["sample_time"] for a, b in zip(rows, rows[1:])]
    assert result["sample_gaps"] == timing(gaps)
    if use_pose and profile:
        assert result["profile"] == "test-profile.json"
    else:
        assert "profile" not in result
    assert closed
    assert json.loads((output / "summary.json").read_text())["status"] == "completed"
    assert not (tmp_path / "data/events.sqlite3").exists()
    lock = live.InstanceLock(tmp_path / "data/.instance.lock")
    lock.acquire()
    lock.release()
