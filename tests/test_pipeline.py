import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import yaml

from camera_guard.app import CameraGuard
from camera_guard.domain.types import Detection, FramePacket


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
