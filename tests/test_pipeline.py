import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml

from camera_guard.app import CameraGuard
from camera_guard.domain.types import Detection, FramePacket, PersonPose


class FakeDetector:
    backend = "DirectML"

    def detect(self, image, confidence):
        return [Detection(10, 10, 60, 95, .9)] if image[0, 0, 0] else []


def test_frame_to_event_pause_and_resume(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RTSP_URL", raising=False)
    source = Path(__file__).parents[1] / "config" / "config.example.yaml"
    settings = yaml.safe_load(source.read_text(encoding="utf-8"))
    settings["storage"]["directory"] = str(tmp_path / "data")
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump(settings), encoding="utf-8")
    guard = CameraGuard(config)
    guard.detector = FakeDetector()
    thread = threading.Thread(target=guard._process, daemon=True)
    thread.start()
    guard.threads.append(thread)

    def push(sequence: int, person: bool = True):
        image = np.zeros((100, 100, 3), dtype=np.uint8)
        image[0, 0, 0] = int(person)
        guard.buffer.put(FramePacket("c6n", sequence, datetime.now(timezone.utc), time.monotonic(), image))
        time.sleep(.25)

    try:
        for sequence in range(1, 5):
            push(sequence)
        first = guard.store.list_events(20, 0, None, None, None)["items"]
        assert len(first) == 1
        assert Path(first[0]["photo_path"]).is_file()
        guard.set_monitoring(False)
        assert guard.store.event(first[0]["id"])["send_status"] == "cancelled"
        for sequence in range(5, 9):
            push(sequence)
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 1
        guard.set_monitoring(True)
        for sequence in range(9, 12):
            push(sequence)
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 2
    finally:
        guard.shutdown()


def test_offline_episodes_and_restart(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    source = Path(__file__).parents[1] / "config" / "config.example.yaml"
    config = tmp_path / "config.yaml"
    config.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    guard = CameraGuard(config)
    start = guard._last_camera_frame_mono
    # Health checks are independent of monitoring and schedule gates.
    guard.set_monitoring(False)
    guard.camera["schedule"] = [{"start": "00:00", "end": "00:01", "days": [0]}]
    try:
        guard._check_camera(start + 4.9)
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 0
        guard._check_camera(start + 5)
        guard._check_camera(start + 30)
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 1
    finally:
        guard.shutdown()
    guard = CameraGuard(config)
    start = guard._last_camera_frame_mono
    try:
        guard._check_camera(start + 30)
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 1
        guard.buffer.put(FramePacket("c6n", 1, datetime.now(timezone.utc), start + 31, np.ones((10, 10, 3), dtype=np.uint8)))
        guard._check_camera(start + 31)
        guard._check_camera(start + 35.9)
        assert guard.store.state("camera_offline") == "0"
        guard._check_camera(start + 36)
        guard._check_camera(start + 50)
        events = guard.store.list_events(20, 0, None, None, None)
        assert events["total"] == 2
        assert all(item["kind"] == "camera_offline" and not item["has_photo"] for item in events["items"])
    finally:
        guard.shutdown()


def test_pipeline_maps_roi_boxes_to_full_photo(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    settings = yaml.safe_load((Path(__file__).parents[1] / "config" / "config.example.yaml").read_text(encoding="utf-8"))
    settings["cameras"][0].update(roi=[[.5, .5], [1, .5], [.5, 1]], confirm_frames=1)
    config = tmp_path / "config.yaml"
    config.write_text(yaml.safe_dump(settings), encoding="utf-8")
    guard = CameraGuard(config)
    rendered = []

    class RoiDetector:
        backend = "DirectML"

        def detect(self, image, confidence):
            assert image.shape == (50, 100, 3)
            assert not image[-1, -1].any()
            # First box is inside; second bottom center is outside the triangle.
            return [Detection(0, 0, 20, 10, .9), Detection(80, 30, 100, 49, .9)]

    def render(image, detections):
        rendered.append((image.shape, detections))
        guard.stop.set()
        return b"photo"

    monkeypatch.setattr("camera_guard.app.render_photo", render)
    guard.detector = RoiDetector()
    guard.buffer.put(FramePacket("c6n", 1, datetime.now(timezone.utc), time.monotonic(), np.full((100, 200, 3), 255, dtype=np.uint8)))
    thread = threading.Thread(target=guard._process, daemon=True)
    guard.threads.append(thread)
    thread.start()
    try:
        thread.join(timeout=3)
        assert not thread.is_alive()
        assert rendered == [((100, 200, 3), [Detection(100, 50, 120, 60, .9)])]
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 1
    finally:
        guard.shutdown()


def test_stale_frame_never_reaches_detector_or_creates_event(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    guard = CameraGuard(config)

    class Detector:
        backend = "DirectML"

        def detect(self, *_):
            raise AssertionError("Stale frame must not reach inference")

    def stale_frame(*_, **__):
        guard.stop.set()
        return FramePacket("c6n", 1, datetime.now(timezone.utc), time.monotonic() - 3, np.ones((10, 10, 3), dtype=np.uint8))

    guard.detector = Detector()
    monkeypatch.setattr(guard.buffer, "after", stale_frame)
    try:
        guard._process()
        assert guard.last_inference is None
        assert guard.detector_error is None
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 0
    finally:
        guard.shutdown()


def test_sampling_deadline_does_not_accumulate_frame_rounding_delay(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    guard = CameraGuard(config)
    clock = [100.]
    sequence = [0]
    calls = []
    monkeypatch.setattr("camera_guard.app.time", SimpleNamespace(monotonic=lambda: clock[0]))
    guard.detector = SimpleNamespace(backend="DirectML", detect=lambda *_: calls.append(clock[0]) or [])
    monkeypatch.setattr(guard, "_set_preview", lambda *_: None)

    def next_frame(*_, **__):
        sequence[0] += 1
        if sequence[0] > 150:
            guard.stop.set()
            return None
        clock[0] += [.07, .08, .09][sequence[0] % 3]
        return FramePacket("c6n", sequence[0], datetime.now(timezone.utc), clock[0], np.zeros((10, 10, 3), np.uint8))

    monkeypatch.setattr(guard.buffer, "after", next_frame)
    try:
        guard._process()
        assert 59 <= len(calls) <= 62
    finally:
        guard.shutdown()


def test_slow_pose_model_loading_cannot_send_stale_frame_to_v1(tmp_path, monkeypatch):
    from types import SimpleNamespace
    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    guard = CameraGuard(config)
    clock = [100.]
    monkeypatch.setattr("camera_guard.app.time", SimpleNamespace(monotonic=lambda: clock[0]))
    guard.detector = SimpleNamespace(backend="DirectML", detect=lambda *_: (_ for _ in ()).throw(AssertionError("Stale frame")))
    monkeypatch.setattr(guard, "_set_preview", lambda *_: None)

    def slow_pose(_):
        clock[0] += 3
        guard.stop.set()

    monkeypatch.setattr(guard, "_process_v2", slow_pose)
    guard.buffer.put(FramePacket("c6n", 1, datetime.now(timezone.utc), 100., np.ones((10, 10, 3), np.uint8)))
    try:
        guard._process()
        assert guard.last_inference is None
        assert guard.store.list_events(20, 0, None, None, None)["total"] == 0
    finally:
        guard.shutdown()


def test_preview_uses_same_frame_pose_and_clears_when_person_leaves(tmp_path, monkeypatch):
    import cv2
    from types import SimpleNamespace

    monkeypatch.chdir(tmp_path)
    config = tmp_path / "config.yaml"
    config.write_text((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    guard = CameraGuard(config)
    captured = datetime.now(timezone.utc)
    person = PersonPose((5, 5, 95, 95), .9, np.full((17, 2), 30.), np.full(17, .9), 1, 100., captured)
    clock = [100.]
    sequence = [0]
    previews = []
    original_preview = guard._set_preview
    monkeypatch.setattr("camera_guard.app.time", SimpleNamespace(monotonic=lambda: clock[0]))
    def analyze(frame):
        if frame.sequence == 1:
            guard.v2_last_sample = frame.received_mono
            guard.v2_rows = [{"bbox": list(person.bbox), "state": "CONFIRMED", "quality": "VALID"}]
        # Frame 4 has poses but no matching rule sample: the old box must be omitted.
        return {1: [person], 2: None, 3: [], 4: [person]}[frame.sequence]

    monkeypatch.setattr(guard, "_process_v2", analyze)

    def preview(*args):
        original_preview(*args)
        previews.append(guard.preview)

    def next_frame(*_, **__):
        sequence[0] += 1
        if sequence[0] > 4:
            guard.stop.set()
            return None
        clock[0] += .05
        return FramePacket("c6n", sequence[0], captured, clock[0], np.zeros((100, 100, 3), np.uint8))

    monkeypatch.setattr(guard, "_set_preview", preview)
    monkeypatch.setattr(guard.buffer, "after", next_frame)
    try:
        guard._process()
        assert len(previews) == 3  # Skipped inference must not replace the skeleton with a raw frame.
        first, empty, unmatched = [cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR) for content in previews]
        assert first[30, 30].max() > 100
        assert int(first[70, 95, 2]) > int(first[70, 95, 1]) + 50
        assert not empty.any()
        assert unmatched[30, 30].max() > 100
        assert unmatched[70, 95].max() < 10
        assert guard.preview_at == captured
    finally:
        guard.shutdown()
