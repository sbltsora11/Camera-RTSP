from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
import json
import time

import cv2
import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

from camera_guard.app import CameraGuard
from camera_guard.api.app import create_app
from camera_guard.api.auth import password_hash
from camera_guard.config import ConfigError, ConfigStore, v2_settings
from camera_guard.domain.types import Detection, FramePacket, PersonPose
from camera_guard.notifications.telegram import Telegram
from camera_guard.inference.pose_worker import PoseWorkerError


def config_file(tmp_path):
    config = tmp_path / "config.yaml"
    config.write_text((Path(__file__).parents[1] / "config/config.example.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    return config


def test_upgrade_defaults_and_invalid_v2_settings(tmp_path):
    store = ConfigStore(config_file(tmp_path))
    camera = store.snapshot()[1]["cameras"][0]
    assert not v2_settings(camera)["enabled"]
    for settings in [{"v2": []}, {"v2": {"enabled": 1}}, {"v2": {"other": True}},
                     {"v2": {"inactivity_seconds": float("nan")}}, {"person_present_enabled": "false"}]:
        with pytest.raises(ConfigError):
            store.update_camera(1, settings)


def test_dashboard_contains_every_javascript_control_and_accessible_v2_labels():
    import re
    web = Path(__file__).parents[1] / "src/camera_guard/web"
    javascript = (web / "static/js/app.js").read_text(encoding="utf-8")
    html = (web / "templates/dashboard.html").read_text(encoding="utf-8")
    ids = set(re.findall(r'id="([^"]+)"', html))
    assert set(re.findall(r"\$\('([^']+)'\)", javascript)).issubset(ids)
    assert "Ngồi yên, ngủ và nằm nghỉ không tự tạo cảnh báo" in html
    assert 'id="setting-source-waiver" type="checkbox"' in html


@pytest.mark.parametrize("standalone", [True, False], ids=["standalone", "integrated"])
def test_mp4_demo_replays_and_keeps_events_out_of_outbox(tmp_path, monkeypatch, standalone):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RTSP_URL", "rtsp://unused")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "unused")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "unused")
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("demo-test-password"))
    config = config_file(tmp_path)
    ConfigStore(config).update_camera(1, {"confidence": .39 if standalone else .5, "confirm_frames": 2 if standalone else 3})
    video = tmp_path / "demo.mp4"
    writer = cv2.VideoWriter(str(video), cv2.VideoWriter_fourcc(*"mp4v"), 30, (100, 100))
    assert writer.isOpened()
    try:
        for index in range(13):
            writer.write(np.full((100, 100, 3), 25 if index < 12 else 0, np.uint8))
    finally:
        writer.release()

    def update(_, frame, poses, roi):
        assert roi == []
        return [{"track_ref": "demo-track", "bbox": [1, 1, 80, 90], "state": "CONFIRMED",
                 "events": ["suspected_fall", "suspected_inactivity"] if frame.sequence == 1 else []}]

    preview_count = 1
    confidences = []

    def detect(image, confidence):
        confidences.append(confidence)
        return [Detection(1, 1, 80, 90, .4)] if confidence <= .4 and image.mean() > 10 else []

    def estimate(frame, _):
        return [PersonPose((1, 1, 80, 90), .9 if preview_count else .2,
                           np.zeros((17, 2)), np.zeros(17), frame.sequence, frame.received_mono, frame.captured_at)]

    monkeypatch.setattr("camera_guard.app.V2Pipeline.update", update)
    monkeypatch.setattr("camera_guard.app.PersonDetector",
                        lambda *args: SimpleNamespace(backend="DirectML", detect=detect))
    monkeypatch.setattr("camera_guard.app.PoseWorker", lambda _: SimpleNamespace(
        estimate=estimate, path_hash="demo-hash", backend="test", close=lambda: None))
    app = create_app(config, demo=standalone)
    api = "/api/v1" if standalone else "/demo/api/v1"
    playback = f"{api}/demo" if standalone else api
    endpoint = f"{playback}/play"
    upload_endpoint = f"{playback}/video"
    local = dict(base_url="http://127.0.0.1", client=("127.0.0.1", 12345))
    mp4 = video.read_bytes()
    with TestClient(app, **local) as client:
        assert client.post(endpoint).status_code == 401
        assert client.put(upload_endpoint, content=mp4).status_code == 401
        csrf = client.post("/api/v1/auth/login", json={"password": "demo-test-password"}).json()["csrf"]
        assert client.cookies.get("guard_demo_session" if standalone else "guard_session")
        response = client.get("/" if standalone else "/demo")
        response.raise_for_status()
        html = response.text
        guard = app.state.guard if standalone else app.state.demo_guard
        assert guard.reader is None and not guard.telegram.configured
        camera_reader = app.state.guard.reader
        if not standalone:
            assert camera_reader is not None and not app.state.guard.stop.is_set()
            assert client.get("/api/v1/status").status_code == 200
        assert 'id="demo-play"' in html and 'id="demo-file"' in html
        assert client.post(endpoint).status_code == 403
        assert client.put(upload_endpoint, content=mp4).status_code == 403
        headers = {"X-CSRF-Token": csrf}
        upload_headers = headers | {"Content-Type": "video/mp4"}
        if standalone:
            assert client.post("/api/v1/notifications/telegram/test", headers=headers).status_code == 403
        else:
            assert client.post(f"{api}/notifications/telegram/test", headers=headers).status_code == 404
        assert client.get(f"{api}/status").json()["demo_state"] == "empty"
        assert client.post(endpoint, headers=headers).status_code == 409
        assert client.put(upload_endpoint, headers=headers, content=mp4).status_code == 415
        assert client.put(upload_endpoint, headers=upload_headers, content=mp4).status_code == 200
        assert client.get(f"{api}/status").json()["demo_state"] == "ready"
        assert guard.demo_video == tmp_path / "data/demo/upload.mp4"
        assert client.put(upload_endpoint, headers=upload_headers, content=b"invalid").status_code == 422
        with monkeypatch.context() as limited:
            limited.setattr("camera_guard.api.app.DEMO_UPLOAD_LIMIT", len(mp4) - 1)
            assert client.put(upload_endpoint, headers=upload_headers, content=mp4).status_code == 413
            assert client.put(upload_endpoint, headers=upload_headers, content=iter([mp4])).status_code == 413
        assert guard.demo_video.read_bytes() == mp4
        assert not (guard.data_dir / ".upload.tmp").exists()

        def save_settings(fields):
            settings_url = "/api/v1/settings"
            revision = client.get(settings_url).json()["revision"]
            client.put(settings_url, json={"revision": revision, "camera": fields}, headers=headers).raise_for_status()

        if not standalone:
            save_settings({"confidence": .39, "confirm_frames": 2, "absence_seconds": 50})

        for replay in range(2):
            person_enabled = standalone or replay == 0
            if not person_enabled:
                save_settings({"person_present_enabled": False})
            saved_config = config.read_bytes()
            confidences.clear()
            assert client.post(endpoint, headers=headers).status_code == 200
            assert client.post(endpoint, headers=headers).status_code == 409
            assert client.put(upload_endpoint, headers=upload_headers, content=mp4).status_code == 409
            deadline = time.monotonic() + 4
            while guard.status()["demo_state"] == "playing" and time.monotonic() < deadline:
                time.sleep(.02)
            assert guard.status()["demo_state"] == "finished"
            assert guard.status()["v2"]["processed_frames"] == 7
            preview = client.get(f"{api}/cameras/c6n/preview.jpg")
            assert preview.headers["content-type"] == "image/jpeg"
            assert preview.headers["X-Person-Count"] == str(preview_count)
            preview_count = 0
            items = client.get(f"{api}/events?status=demo").json()["items"]
            people = [item for item in items if item["kind"] == "person_present"]
            assert len(items) == 3 + replay * (3 if standalone else 2)
            assert len(people) == (replay + 1 if standalone else 1)
            assert confidences == ([.39] * 3 if person_enabled else [])
            assert config.read_bytes() == saved_config
            if not standalone:
                assert client.get("/api/v1/events?status=demo").json()["items"] == []
                assert all(client.get(f"/api/v1/events/{item['id']}").status_code == 404 for item in items)
                assert app.state.guard.reader is camera_reader and not app.state.guard.stop.is_set()
            assert guard.store.next_outbox() is None
            person_url = f"{api}/events/{people[0]['id']}"
            assert client.get(f"{person_url}/photo").headers["content-type"] == "image/jpeg"
            fall = next(item for item in items if item["kind"] == "suspected_fall")
            event_url = f"{api}/events/{fall['id']}"
            assert client.get(f"{event_url}/photo").headers["content-type"] == "image/jpeg"
            clip_url = f"{event_url}/clip"
            deadline = time.monotonic() + 5
            clip = client.get(clip_url)
            while clip.status_code == 409 and time.monotonic() < deadline:
                time.sleep(.05)
                clip = client.get(clip_url)
            assert clip.status_code == 200 and clip.headers["content-type"] == "video/mp4"

        assert client.put(upload_endpoint, headers=upload_headers, content=mp4).status_code == 200
        assert client.get(f"{api}/status").json()["demo_state"] == "ready"
        assert client.get(f"{api}/cameras/c6n/preview.jpg").status_code == 503
    with TestClient(create_app(config, demo=standalone), **local) as restarted:
        restarted.post("/api/v1/auth/login", json={"password": "demo-test-password"}).raise_for_status()
        assert restarted.get(f"{api}/status").json()["demo_state"] == "ready"
        assert len(restarted.get(f"{api}/events?status=demo").json()["items"]) == (6 if standalone else 5)
    assert (tmp_path / "data/events.sqlite3").exists() != standalone


def test_v2_photo_event_is_queued_before_clip_and_pose_failure_preserves_v1(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    guard = CameraGuard(config_file(tmp_path))
    guard.update_settings(1, {"v2": {"enabled": True, "fall_enabled": True, "source_freshness_waived": True}})
    guard.v2_attempted_revision = guard.config.revision
    person = PersonPose((1, 1, 80, 90), .9, np.full((17, 2), 30.), np.full(17, .9),
                        1, 0., datetime.now(timezone.utc))
    guard.pose_detector = SimpleNamespace(estimate=lambda *_: [person], path_hash="model-hash", backend="DirectML", close=lambda: None)
    guard.detector = SimpleNamespace(backend="DirectML")
    guard.v2_pipeline = SimpleNamespace(reset_reason="startup", generation=0, reset=lambda *_: None,
                                       rules=SimpleNamespace(version="geometry-1"),
                                       update=lambda *_: [{"track_ref": "c6n:session:1", "bbox": [1, 1, 80, 90], "events": ["suspected_fall"]}])
    queued = []

    def request(event_id, *_):
        event = guard.store.event(event_id)
        assert event["send_status"] == "pending" and Path(event["photo_path"]).is_file()
        assert event["clip_status"] == "pending"
        queued.append(event_id)
        return False

    monkeypatch.setattr(guard.clips, "request", request)
    import time
    frame = FramePacket("c6n", 1, datetime.now(timezone.utc), time.monotonic(), np.ones((100, 100, 3), np.uint8))
    try:
        assert guard._process_v2(frame) == [person]
        assert len(queued) == 1
        assert guard.v2_processed_frames == 1 and guard.v2_skipped_frames == 0
        event = guard.store.event(queued[0])
        photo = cv2.imread(event["photo_path"])
        assert photo[30, 30].max() > 100
        assert event["kind"] == "suspected_fall" and event["clip_status"] == "failed"
        assert event["model_version"] == "rtmo-s:model-hash"
        assert guard.store.state("presence_active", "0") == "0"
        original = guard.detector

        def fail(*_):
            raise RuntimeError("device lost")

        guard.pose_detector.estimate = fail
        guard._next_pose_mono = 0
        guard._process_v2(frame)
        assert guard.v2_error == "V2: RuntimeError" and guard.detector is original
        assert guard.pose_detector is None
        assert len(queued) == 1
        guard.set_monitoring(False)
        assert guard.store.event(queued[0])["send_status"] == "cancelled"
    finally:
        guard.shutdown()


def test_clip_feedback_auth_path_containment_and_independent_switches(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RTSP_URL", raising=False)
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("v2-test-password"))
    monkeypatch.setattr(Telegram, "send", lambda *_: None)
    monkeypatch.setattr(Telegram, "send_text", lambda *_: None)
    app = create_app(config_file(tmp_path))
    with TestClient(app) as client:
        assert client.get("/api/v1/events/fall/clip").status_code == 401
        csrf = client.post("/api/v1/auth/login", json={"password": "v2-test-password"}).json()["csrf"]
        headers = {"X-CSRF-Token": csrf}
        guard = app.state.guard
        now = datetime.now(timezone.utc).isoformat()
        guard.store.create_event("fall", "c6n", now, kind="suspected_fall", clip_pending=True)
        assert client.get("/api/v1/events/fall/clip").status_code == 409
        outside = tmp_path / "outside.mp4"
        outside.write_bytes(b"private")
        guard.store.set_clip("fall", "ready", str(outside))
        assert client.get("/api/v1/events/fall/clip").status_code == 410
        media = guard.data_dir / "clips/fall.mp4"
        media.parent.mkdir(parents=True, exist_ok=True)
        media.write_bytes(b"clip")
        guard.store.set_clip("fall", "ready", str(media), partial=True)
        assert client.get("/api/v1/events/fall/clip").content == b"clip"
        download = client.get("/api/v1/events/fall/clip?download=true")
        assert download.content == b"clip"
        assert download.headers["content-disposition"] == 'attachment; filename="fall.mp4"'
        item = client.get("/api/v1/events/fall").json()
        assert item["has_clip"] and item["clip_partial"] and "clip_path" not in item
        assert client.put("/api/v1/events/fall/feedback", json={"verdict": "correct"}).status_code == 403
        assert client.put("/api/v1/events/fall/feedback", json={"verdict": "invalid"}, headers=headers).status_code == 422
        assert client.put("/api/v1/events/fall/feedback", json={"verdict": "false_alarm"}, headers=headers).status_code == 200
        assert client.get("/api/v1/events?kind=suspected_fall").json()["total"] == 1
        assert client.get("/api/v1/events?kind=wrong").status_code == 422
        data = client.get("/api/v1/settings").json()
        assert not data["camera"]["v2"]["enabled"]
        assert client.put("/api/v1/settings", json={"revision": data["revision"], "camera": {"person_present_enabled": False}}, headers=headers).status_code == 200
        data = client.get("/api/v1/settings").json()
        assert not data["camera"]["person_present_enabled"] and not data["camera"]["v2"]["enabled"]


def test_replay_keeps_video_time_and_never_sends(tmp_path, monkeypatch):
    import scripts.replay_v2 as replay
    source = tmp_path / "sample.mp4"
    source.touch()

    class Capture:
        index = 0
        def __init__(self, *_): pass
        def get(self, key): return 30. if key == replay.cv2.CAP_PROP_FPS else (self.index - 1) / 30 * 1000
        def isOpened(self): return True
        def read(self):
            self.index += 1
            return self.index <= 31, np.zeros((240, 640, 3), np.uint8)
        def release(self): pass

    monkeypatch.setattr(replay.cv2, "VideoCapture", Capture)
    monkeypatch.setattr(replay, "PoseDetector", lambda *_: SimpleNamespace(path_hash="test", estimate=lambda *_: []))
    report = replay.replay([source], tmp_path / "replay", Path("model"), True)
    assert report["reports"][0]["counts"]["frames"] == 16
    rows = [json.loads(line) for line in (tmp_path / "replay/sample.jsonl").read_text().splitlines()]
    assert [row["sample_time"] for row in rows] == pytest.approx([i / 15 for i in range(16)])
    # A duplicate PTS is skipped, without manufacturing elapsed time or a sample.
    monkeypatch.setattr(Capture, "get", lambda self, key: 30. if key == replay.cv2.CAP_PROP_FPS else max(0, self.index - 2) / 30 * 1000)
    report = replay.replay([source], tmp_path / "duplicate-clock", Path("model"), True)
    assert report["reports"][0]["counts"]["duplicate_timestamps"] == 1
    rows = [json.loads(line) for line in (tmp_path / "duplicate-clock/sample.jsonl").read_text().splitlines()]
    assert [row["sample_time"] for row in rows] == pytest.approx([i / 15 for i in range(15)])
    monkeypatch.setattr(Capture, "get", lambda self, key: 30. if key == replay.cv2.CAP_PROP_FPS else (0. if self.index == 10 else (self.index - 1) / 30 * 1000))
    with pytest.raises(ValueError, match="increasing video timestamps"):
        replay.replay([source], tmp_path / "backward-clock", Path("model"), True)
    monkeypatch.setattr(Capture, "get", lambda self, key: 30. if key == replay.cv2.CAP_PROP_FPS else 0.)
    with pytest.raises(ValueError, match="increasing video timestamps"):
        replay.replay([source], tmp_path / "invalid-clock", Path("model"), True)


def test_live_diagnostic_rejects_invalid_duration_before_opening_camera(tmp_path):
    from scripts.check_v2_live import run
    for seconds in [0, -1, 259201, float("nan")]:
        with pytest.raises(ValueError):
            run(tmp_path / "missing", tmp_path / "output", seconds)
    assert not (tmp_path / "output").exists()


def test_native_pose_failure_is_visible_in_status_without_stopping_web(tmp_path, monkeypatch):
    import time
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("RTSP_URL", raising=False)
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("v2-worker-failure"))
    monkeypatch.setattr(Telegram, "send_text", lambda *_: None)
    app = create_app(config_file(tmp_path))
    closed = []

    def crash(*_):
        raise PoseWorkerError("Pose worker stopped (exit code 87); V1 remains available")

    with TestClient(app) as client:
        assert client.post("/api/v1/auth/login", json={"password": "v2-worker-failure"}).status_code == 200
        guard = app.state.guard
        guard.update_settings(1, {"v2": {"enabled": True, "source_freshness_waived": True}})
        guard.v2_attempted_revision = guard.config.revision
        guard.pose_detector = SimpleNamespace(estimate=crash, backend="DirectML", close=lambda: closed.append(True))
        guard.v2_pipeline = SimpleNamespace(reset=lambda *_: None)
        frame = FramePacket("c6n", 1, datetime.now(timezone.utc), time.monotonic(), np.zeros((100, 100, 3), np.uint8))
        guard._process_v2(frame)
        response = client.get("/api/v1/status")
        assert response.status_code == 200
        assert "exit code 87" in response.json()["v2"]["error"]
        assert response.json()["v2"]["quality"] == "UNKNOWN"
        assert client.get("/").status_code == 200
        assert closed == [True]


@pytest.mark.parametrize("seconds", [.02, 259200])
def test_live_diagnostic_uses_isolated_store_stubs_delivery_and_releases_original_lock(tmp_path, monkeypatch, seconds):
    import scripts.check_v2_live as diagnostic
    import time
    monkeypatch.chdir(tmp_path)
    config = config_file(tmp_path)
    sent = []

    class Guard:
        reader = None
        def __init__(self, config_path):
            settings = yaml.safe_load(config_path.read_text())
            assert settings["storage"]["directory"] != "data"
            assert settings["cameras"][0]["v2"]["enabled"]
            self.telegram = SimpleNamespace(send=lambda *_: pytest.fail("Real send"), send_text=lambda *_: pytest.fail("Real send"))
            def wait(_):
                assert (tmp_path / "output/status.jsonl").read_text().strip()
                (tmp_path / "output/STOP").touch()
            self.stop = SimpleNamespace(wait=wait)
        def start(self):
            self.telegram.send(b"test", "test")
            self.telegram.send_text("test")
        def status(self): return {"state": "monitoring", "v2": {"enabled": True}}
        def shutdown(self): sent.append("closed")

    monkeypatch.setattr(diagnostic, "CameraGuard", Guard)
    monkeypatch.setattr(diagnostic, "gpu_sample", lambda: None)
    monkeypatch.setattr(diagnostic, "process_sample", lambda _: None)
    report = diagnostic.run(config, tmp_path / "output", seconds)
    assert report["simulated_sends"] == 2 and sent == ["closed"]
    assert report["status"] == "stopped"
    assert report["delivery_simulated"]
    assert (tmp_path / "output/status.jsonl").read_text().strip()
    lock = diagnostic.InstanceLock(Path("data/.instance.lock"))
    lock.acquire()
    lock.release()
