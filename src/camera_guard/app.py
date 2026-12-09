from __future__ import annotations

import logging
import math
import os
import threading
import time
import uuid
from collections import deque
from contextlib import ExitStack
from datetime import datetime, timezone
from dataclasses import replace
from pathlib import Path

import cv2
import numpy as np

from camera_guard.capture.buffer import LatestFrame
from camera_guard.capture.ffmpeg import CameraReader
from camera_guard.config import ConfigStore, load_env, v2_settings
from camera_guard.domain.types import Detection, FramePacket, PersonPose
from camera_guard.inference.pose_worker import PoseWorker, PoseWorkerError
from camera_guard.rules.v2 import VIDEO_REPLAY_FPS, V2_FPS, V2Pipeline, distinct_poses
from camera_guard.inference.person import PersonDetector
from camera_guard.notifications.telegram import Telegram
from camera_guard.notifications.worker import DeliveryWorker
from camera_guard.rules.presence import Presence
from camera_guard.rules.roi import crop_roi, in_roi
from camera_guard.rules.schedule import active as schedule_active
from camera_guard.storage.photos import POSE_PREVIEW_THRESHOLD, draw_poses, render_photo, save_photo
from camera_guard.storage.sqlite import Store
from camera_guard.storage.instance_lock import InstanceLock
from camera_guard.storage.clips import ClipRecorder

LOG = logging.getLogger(__name__)


def validate_demo_video(path: Path) -> None:
    with path.open("rb") as file:
        if file.read(8)[4:] != b"ftyp":
            raise ValueError("Tệp tải lên phải là video MP4")
    capture = cv2.VideoCapture(str(path), cv2.CAP_FFMPEG)
    try:
        pixels = capture.get(cv2.CAP_PROP_FRAME_WIDTH) * capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
        if not capture.isOpened() or not 0 < pixels <= 16_000_000 or not capture.read()[0]:
            raise ValueError("Không đọc được video MP4 hoặc độ phân giải quá lớn")
    finally:
        capture.release()


class CameraGuard:
    def __init__(self, config_path: Path, *, demo: bool = False, demo_video: Path | None = None):
        self.root = Path.cwd().resolve()
        load_env(self.root / ".env")
        self.config = ConfigStore(config_path)
        self.demo = demo or demo_video is not None
        self.demo_uploading = False
        if self.demo:
            camera = self.config.data["cameras"][0]
            camera.update(name="Video demo", roi=[], schedule=[])
            camera["v2"] = v2_settings(camera) | dict(
                enabled=True, fall_enabled=True, inactivity_enabled=True, source_freshness_waived=True
            )
        _, settings = self.config.snapshot()
        self.camera = settings["cameras"][0]
        self.data_dir = (self.root / settings["storage"]["directory"]).resolve()
        if self.demo:
            self.data_dir /= "demo"
        self.instance_lock = InstanceLock(self.data_dir / ".instance.lock")
        self.stop = threading.Event()
        self.control_lock = threading.RLock()
        self.buffer = LatestFrame()
        self.preview_lock = threading.Lock()
        self.preview: bytes | None = None
        self.preview_at: datetime | None = None
        self.preview_people: int | None = None
        self.detector: PersonDetector | None = None
        self.detector_error: str | None = None
        self.camera_error: str | None = None
        self.reader: CameraReader | None = None
        self.threads: list[threading.Thread] = []
        self.telegram = Telegram("", "") if self.demo else Telegram(os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_CHAT_ID", ""))
        self.last_inference: datetime | None = None
        self.fps = 0.0
        self._last_inference_mono = 0.0
        self._next_inference_mono = 0.0
        self._last_camera_frame_mono = time.monotonic()
        self.pose_detector = None
        self.v2_pipeline = None
        self.v2_error = None
        self.v2_rows = []
        self.v2_attempted_revision = None
        self._next_pose_mono = 0.
        self.v2_fps = 0.
        self.v2_last_sample = None
        self.v2_first_sample = None
        self.v2_processed_frames = 0
        self.v2_skipped_frames = 0
        self.v2_last_sequence = None
        self.v2_latencies = deque(maxlen=300)
        with ExitStack() as cleanup:
            if self.demo:
                self.instance_lock.acquire()
                cleanup.callback(self.instance_lock.release)
                uploaded = self.data_dir / "upload.mp4"
                if demo_video is None and uploaded.is_file():
                    demo_video = uploaded
            self.demo_video = demo_video
            self.demo_state = "ready" if demo_video else "empty"
            self.store = Store(self.data_dir / "events.sqlite3")
            cleanup.callback(self.store.close)
            self.store.bind_sessions_to_password(os.getenv("WEB_ADMIN_PASSWORD_HASH", ""))
            self.presence = Presence(int(self.camera["confirm_frames"]), float(self.camera["absence_seconds"]), active=self.store.state("presence_active", "0") == "1")
            self.delivery = DeliveryWorker(self.store, self.telegram, self.stop, self.control_lock, lambda: self.camera["name"])
            self.clips = ClipRecorder(self.data_dir / "clips", self.store)
            cleanup.pop_all()

    def start(self) -> None:
        if not self.demo:
            self.instance_lock.acquire()
        self.store.recover_clips()
        self.clips.start()
        if self.demo:
            self._thread(self._retention, "retention")
            return
        _, settings = self.config.snapshot()
        self._load_person_detector(settings["model"])
        url = os.getenv(self.camera.get("rtsp_env", "RTSP_URL"), "")
        if url:
            self.reader = CameraReader(self.camera["id"], url, self.buffer, self.stop)
            self._thread(self.reader.run, "camera-reader")
        else:
            self.camera_error = "Chưa cấu hình RTSP_URL"
        self._thread(self._process, "inference")
        self._thread(self.delivery.run, "telegram")
        self._thread(self._retention, "retention")
        self._thread(self._watch_schedule, "schedule")

    def _load_person_detector(self, model: dict) -> None:
        try:
            self.detector = PersonDetector(self.root / model["primary"], self.root / model["fallback"], int(model["input_size"]))
            self.detector_error = None
        except Exception as exc:
            self.detector_error = f"Không nạp được model: {type(exc).__name__}"
            LOG.exception(self.detector_error)

    def _thread(self, target, name: str) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        self.threads.append(thread)

    def shutdown(self) -> None:
        self.stop.set()
        if self.reader:
            self.reader.shutdown()
        for thread in self.threads:
            thread.join(timeout=25 if self.demo else 4)
        if self.pose_detector is not None:
            self.pose_detector.close()
        self.clips.close()
        self.store.close()
        self.instance_lock.release()

    def play_demo(self, camera_settings: dict | None = None) -> bool:
        with self.control_lock:
            if not self.demo_video or self.demo_uploading or self.demo_state == "playing" or self.stop.is_set():
                return False
            self.demo_state = "playing"
            self.camera_error = self.v2_error = self.detector_error = None
            if camera_settings is None:
                camera_settings = self.camera
            self.presence = Presence(int(camera_settings["confirm_frames"]), float(camera_settings["absence_seconds"]))
            self.store.finish_presence()
            self._reset_v2("demo_replay")
            self._next_pose_mono = 0.
            self.v2_first_sample = self.v2_last_sequence = None
            self.v2_processed_frames = self.v2_skipped_frames = 0
            self.v2_latencies.clear()
            with self.preview_lock:
                self.preview = self.preview_at = self.preview_people = None
            self.threads = [thread for thread in self.threads if thread.is_alive()]
            self._thread(lambda: self._play_demo(camera_settings), "demo-video")
            return True

    def replace_demo_video(self, temporary: Path) -> None:
        with self.control_lock:
            self.demo_video = temporary.replace(self.data_dir / "upload.mp4")
            self.demo_state = "ready"
            self.camera_error = self.v2_error = None
            self._reset_v2("demo_upload")
            with self.preview_lock:
                self.preview = self.preview_at = self.preview_people = None

    def _play_demo(self, camera_settings: dict) -> None:
        capture = cv2.VideoCapture()
        state = "finished"
        try:
            if not capture.open(str(self.demo_video), cv2.CAP_FFMPEG):
                raise ValueError("Không mở được video MP4")
            revision, settings = self.config.snapshot()
            person_enabled = camera_settings.get("person_present_enabled", True)
            confidence = float(camera_settings["confidence"])
            if person_enabled and self.detector is None:
                self._load_person_detector(settings["model"])
            if self.pose_detector is None:
                if not self._load_pose(revision, settings["model"], self.camera["id"], v2_settings(self.camera)):
                    return
            first, last, sequence, decoded = None, None, 0, 0
            next_sample = next_person_sample = 0.
            while not self.stop.is_set():
                ok, image = capture.read()
                if not ok:
                    break
                decoded += 1
                pts = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
                if not np.isfinite(pts) or pts < 0 or (last is not None and pts < last):
                    raise ValueError("Video có mốc thời gian không hợp lệ")
                if pts == last:
                    continue
                last = pts
                if first is None:
                    first, start = pts, time.monotonic()
                sample_time = pts - first
                deadline = start + sample_time
                if self.stop.wait(max(0., deadline - time.monotonic())):
                    return
                sequence += 1
                sample_person = person_enabled and self.detector is not None and sample_time + 1e-6 >= next_person_sample
                sample_pose = sample_time + 1e-6 >= next_sample
                if not (sample_person or sample_pose):
                    continue
                frame = FramePacket(self.camera["id"], sequence, datetime.now(timezone.utc), deadline, image)
                if sample_person:
                    fps = 5 if self.detector.backend == "DirectML" else 2
                    next_person_sample = (math.floor((sample_time + 1e-6) * fps) + 1) / fps
                    try:
                        detections = self.detector.detect(image, confidence)
                        with self.control_lock:
                            self._record_presence(frame, detections, deadline)
                        self.detector_error = None
                    except Exception as exc:
                        self.detector_error = f"Lỗi nhận diện: {type(exc).__name__}"
                        LOG.exception(self.detector_error)
                        self.presence.gap()
                if not sample_pose:
                    continue
                next_sample = (math.floor((sample_time + 1e-6) * VIDEO_REPLAY_FPS) + 1) / VIDEO_REPLAY_FPS
                poses = self._process_v2(frame)
                if self.v2_error:
                    raise ValueError("Không phân tích được tư thế trong video")
                rows = self.v2_rows if self.v2_last_sample == deadline else ()
                if poses is not None or sequence == 1:
                    self._set_preview(image, frame.captured_at, poses, rows)
            if sequence == 0:
                raise ValueError("Video không có khung hình đọc được")
            if decoded > 1 and sequence == 1:
                raise ValueError("Video không có mốc thời gian tăng dần")
        except Exception as exc:
            self.camera_error = str(exc) if isinstance(exc, ValueError) else "Không phát được video demo"
            state = "error"
            LOG.warning("Demo: %s", type(exc).__name__)
        finally:
            capture.release()
            with self.control_lock:
                self.presence.reset()
                self.store.finish_presence()
                self.clips.reset(partial=False)
                self.demo_state = state

    def _process(self) -> None:
        last_seq = -1
        last_preview_mono = 0.0
        while not self.stop.is_set():
            frame = self.buffer.after(last_seq, timeout=1)
            if frame is None:
                self.presence.gap()
                self._reset_v2("camera_gap")
                continue
            last_seq = frame.sequence
            age = time.monotonic() - frame.received_mono
            if age > 2:
                self.presence.gap()
                self._reset_v2("stale_frame")
                continue
            poses = self._process_v2(frame)
            now_mono = time.monotonic()
            if now_mono - frame.received_mono > 2:
                self.presence.gap()
                continue
            if poses is not None or now_mono - last_preview_mono >= 1:
                with self.control_lock:
                    rows = self.v2_rows if self.v2_last_sample == frame.received_mono else ()
                    self._set_preview(frame.image, frame.captured_at, poses or (), rows)
                last_preview_mono = now_mono
            if not self.detector:
                continue
            fps_goal = 5 if self.detector.backend == "DirectML" else 2
            if now_mono < self._next_inference_mono:
                continue
            self._next_inference_mono = max(self._next_inference_mono + 1 / fps_goal, now_mono)
            try:
                revision, settings = self.config.snapshot()
                camera = settings["cameras"][0]
                image, left, top = crop_roi(frame.image, camera.get("roi", []))
                detections = [replace(item, x1=item.x1 + left, x2=item.x2 + left, y1=item.y1 + top, y2=item.y2 + top)
                              for item in self.detector.detect(image, float(camera["confidence"]))]
                valid = [item for item in detections if in_roi(item, frame.image.shape[1], frame.image.shape[0], camera.get("roi", []))]
                self.last_inference = frame.captured_at
                self.fps = 1 / max(0.001, now_mono - self._last_inference_mono) if self._last_inference_mono else 0
                self._last_inference_mono = now_mono
                with self.control_lock:
                    if revision != self.config.revision:
                        continue
                    if time.monotonic() - frame.received_mono > 2:
                        self.presence.gap()
                        continue
                    if self.store.state("manual_enabled", "1") != "1" or not schedule_active(datetime.now(timezone.utc), camera.get("schedule", [])):
                        self.presence.reset()
                        self.store.finish_presence()
                        continue
                    if not camera.get("person_present_enabled", True):
                        self.presence.reset()
                        self.store.finish_presence()
                        continue
                    self._record_presence(frame, valid, now_mono)
                self.detector_error = None
            except Exception as exc:
                self.detector_error = f"Lỗi nhận diện: {type(exc).__name__}"
                LOG.exception(self.detector_error)
                self.presence.gap()

    def _record_presence(self, frame: FramePacket, detections: list[Detection], now_mono: float) -> None:
        action = self.presence.observe(frame.sequence, bool(detections), now_mono)
        if action == "started":
            event_id = uuid.uuid4().hex
            photo = render_photo(frame.image, detections)
            path = save_photo(self.data_dir / "snapshots", frame.camera_id, frame.captured_at.date().isoformat(), event_id, photo)
            self.store.create_event(event_id, frame.camera_id, frame.captured_at.isoformat(), str(path), notify=not self.demo)
        elif action == "ended":
            self.store.finish_presence()

    def _reset_v2(self, reason):
        with self.control_lock:
            if self.v2_pipeline:
                self.v2_pipeline.reset(reason)
            self.v2_rows = []
            self.v2_last_sample = None
            self.clips.reset()

    def _load_pose(self, revision, model, camera_id, config) -> bool:
        self.v2_attempted_revision = revision
        detector = PoseWorker(self.root / model.get("pose", "models/weights/rtmo-s.onnx"))
        with self.control_lock:
            if revision != self.config.revision or self.stop.is_set():
                detector.close()
                return False
            self.pose_detector = detector
            self.v2_pipeline = V2Pipeline(camera_id, config, fps=VIDEO_REPLAY_FPS if self.demo else V2_FPS)
            return True

    def _process_v2(self, frame) -> list[PersonPose] | None:
        revision, settings = self.config.snapshot()
        camera = settings["cameras"][0]
        config = v2_settings(camera)
        if not config["enabled"]:
            return
        if not self.demo:
            now = time.monotonic()
            if now < self._next_pose_mono:
                return
            self._next_pose_mono = max(self._next_pose_mono + 1 / V2_FPS, now)
        if self.store.state("manual_enabled", "1") != "1" or not schedule_active(datetime.now(timezone.utc), camera.get("schedule", [])):
            self._reset_v2("paused_or_outside_schedule")
            return
        try:
            if self.v2_attempted_revision != revision and not self._load_pose(revision, settings["model"], camera["id"], config):
                return
            detector = self.pose_detector
            if detector is None or self.v2_pipeline is None:
                return
            poses = detector.estimate(frame, .1)
            with self.control_lock:
                if revision != self.config.revision or self.store.state("manual_enabled", "1") != "1":
                    return
                if not schedule_active(datetime.now(timezone.utc), camera.get("schedule", [])) or time.monotonic() - frame.received_mono > 2:
                    self._reset_v2("stale_or_outside_schedule")
                    return
                old_generation = self.v2_pipeline.generation
                rows = self.v2_pipeline.update(frame, poses, camera.get("roi", []))
                if self.v2_pipeline.generation != old_generation:
                    self.clips.reset()
                self.clips.add(frame.image, frame.received_mono)
                self.v2_rows = rows
                self.v2_processed_frames += 1
                if self.v2_last_sequence is not None:
                    self.v2_skipped_frames += max(0, frame.sequence - self.v2_last_sequence - 1)
                self.v2_last_sequence = frame.sequence
                if self.v2_first_sample is None:
                    self.v2_first_sample = frame.received_mono
                self.v2_fps = (self.v2_processed_frames - 1) / max(.001, frame.received_mono - self.v2_first_sample)
                self.v2_last_sample = frame.received_mono
                for row in rows:
                    for kind in row["events"]:
                        key = "fall_enabled" if kind == "suspected_fall" else "inactivity_enabled"
                        if not config[key]:
                            continue
                        event_id = uuid.uuid4().hex
                        if not self.demo:
                            self.delivery.track_confirmation(event_id, time.monotonic())
                        photo = render_photo(frame.image, [Detection(*row["bbox"], 1.)],
                                             poses=[pose for pose in poses if pose.bbox == tuple(row["bbox"])], tracks=[row])
                        path = save_photo(self.data_dir / "snapshots", camera["id"], frame.captured_at.date().isoformat(), event_id, photo)
                        self.store.create_event(event_id, camera["id"], frame.captured_at.isoformat(), str(path), kind,
                                                track_ref=row["track_ref"], rule_version=self.v2_pipeline.rules.version,
                                                model_version="rtmo-s:" + detector.path_hash, clip_pending=True,
                                                notify=not self.demo)
                        if not self.clips.request(event_id, frame.received_mono):
                            self.store.set_clip(event_id, "failed")
                self.v2_latencies.append((time.monotonic() - frame.received_mono) * 1000)
            self.v2_error = None
            return poses
        except Exception as exc:
            self.v2_error = f"V2: {exc}" if isinstance(exc, PoseWorkerError) else f"V2: {type(exc).__name__}"
            if self.pose_detector is not None:
                self.pose_detector.close()
            self.pose_detector = None
            self._reset_v2("pose_error")
            LOG.warning(self.v2_error)

    def _set_preview(self, image, captured_at: datetime, poses=None, tracks=()) -> None:
        people = None
        if self.demo and poses is not None:
            poses = distinct_poses(pose for pose in poses if POSE_PREVIEW_THRESHOLD <= pose.detection_score <= 1)
            people = len(poses)
        if poses:
            image = draw_poses(image, poses, tracks=tracks, person_boxes=self.demo)
        height, width = image.shape[:2]
        if max(height, width) > 1280:
            scale = 1280 / max(height, width)
            image = cv2.resize(image, (round(width * scale), round(height * scale)))
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            with self.preview_lock:
                self.preview = encoded.tobytes()
                self.preview_at = captured_at
                self.preview_people = people

    def _retention(self) -> None:
        while not self.stop.is_set():
            try:
                _, settings = self.config.snapshot()
                storage = settings["storage"]
                self.store.prune_clips(self.data_dir / "clips")
                self.store.prune(int(storage["photo_days"]), int(storage["photo_quota_mb"]) * 1024 * 1024, int(storage["event_days"]), self.data_dir / "snapshots")
            except Exception:
                LOG.exception("Không dọn được dữ liệu cũ")
            self.stop.wait(3600)

    def _watch_schedule(self) -> None:
        while not self.stop.is_set():
            try:
                self._check_camera(time.monotonic())
                _, settings = self.config.snapshot()
                camera = settings["cameras"][0]
                if not schedule_active(datetime.now(timezone.utc), camera.get("schedule", [])):
                    with self.control_lock:
                        if self.presence.active or self.store.state("presence_active", "0") == "1":
                            self.presence.reset()
                            self.store.finish_presence()
            except Exception:
                LOG.exception("Không kiểm tra được camera/lịch hoạt động")
            self.stop.wait(1)

    def _check_camera(self, now_mono: float) -> None:
        frame = self.buffer.after(-1, timeout=0)
        with self.control_lock:
            if frame and frame.received_mono > self._last_camera_frame_mono:
                self._last_camera_frame_mono = frame.received_mono
                if self.store.state("camera_offline", "0") == "1":
                    self.store.set_state("camera_offline", "0")
            if now_mono - self._last_camera_frame_mono >= 5 and self.store.state("camera_offline", "0") != "1":
                self.store.create_event(uuid.uuid4().hex, self.camera["id"], datetime.now(timezone.utc).isoformat(), kind="camera_offline")

    def set_monitoring(self, enabled: bool) -> None:
        with self.control_lock:
            self.store.set_monitoring(enabled)
            self.presence.reset()
            self._reset_v2("monitoring_changed")

    def list_events(self, page: int, start: str | None, end: str | None, status: str | None, kind: str | None = None) -> dict:
        result = self.store.list_events(20, (page - 1) * 20, start, end, status, kind)
        for item in result["items"]:
            item.pop("photo_path", None)
        return result | {"page": page}

    def get_event(self, event_id: str) -> dict | None:
        item = self.store.event(event_id)
        if item:
            item["has_photo"] = bool(item.pop("photo_path"))
            item["has_clip"] = bool(item.pop("clip_path"))
        return item

    def get_photo_path(self, event_id: str) -> Path | None:
        item = self.store.event(event_id)
        if not item or not item["photo_path"]:
            return None
        path = Path(item["photo_path"]).resolve()
        if not path.is_relative_to((self.data_dir / "snapshots").resolve()):
            return None
        return path if path.is_file() else None

    def get_clip_path(self, event_id: str) -> Path | None:
        item = self.store.event(event_id)
        if not item or item["clip_status"] != "ready" or not item["clip_path"]:
            return None
        path = Path(item["clip_path"]).resolve()
        return path if path.is_relative_to((self.data_dir / "clips").resolve()) and path.is_file() else None

    def public_settings(self) -> dict:
        revision, config = self.config.snapshot()
        camera = config["cameras"][0]
        allowed = ("id", "name", "confidence", "confirm_frames", "absence_seconds", "roi", "schedule")
        return {"revision": revision, "camera": {key: camera[key] for key in allowed} | {"v2": v2_settings(camera), "person_present_enabled": camera.get("person_present_enabled", True)}, "telegram_configured": self.telegram.configured}

    def test_telegram(self) -> None:
        self.telegram.test()

    def update_settings(self, revision: int, fields: dict) -> int:
        with self.control_lock:
            new_revision = self.config.update_camera(revision, fields)
            _, settings = self.config.snapshot()
            self.camera = settings["cameras"][0]
            self.presence = Presence(int(self.camera["confirm_frames"]), float(self.camera["absence_seconds"]))
            self.store.finish_presence()
            self._reset_v2("configuration_changed")
            if self.pose_detector is not None:
                self.pose_detector.close()
            self.pose_detector = self.v2_pipeline = None
            self.v2_attempted_revision = None
            self.v2_first_sample = None
            self.v2_processed_frames = 0
            self.v2_skipped_frames = 0
            self.v2_last_sequence = None
            self.v2_latencies.clear()
            config = v2_settings(self.camera)
            for kind, enabled in (("person_present", self.camera.get("person_present_enabled", True)),
                                  ("suspected_fall", config["enabled"] and config["fall_enabled"]),
                                  ("suspected_inactivity", config["enabled"] and config["inactivity_enabled"])):
                if not enabled:
                    self.store.cancel_kind(kind)
            return new_revision

    def status(self) -> dict:
        with self.control_lock:
            return self._status()

    def _status(self) -> dict:
        _, settings = self.config.snapshot()
        camera = settings["cameras"][0]
        enabled = self.store.state("manual_enabled", "1") == "1"
        in_schedule = schedule_active(datetime.now(timezone.utc), camera.get("schedule", []))
        last_frame = self.reader.last_frame if self.reader else self.preview_at if self.demo else None
        fresh = bool(last_frame and (datetime.now(timezone.utc) - last_frame).total_seconds() <= 2)
        state = "paused" if not enabled else "outside_schedule" if not in_schedule else "camera_offline" if not fresh else "model_error" if not self.detector or self.detector_error else "monitoring"
        inference_fresh = bool(self.last_inference and (datetime.now(timezone.utc) - self.last_inference).total_seconds() <= 2)
        v2_fresh = self.v2_last_sample is not None and time.monotonic() - self.v2_last_sample <= 2
        v2 = {"enabled": v2_settings(camera)["enabled"], "backend": self.pose_detector.backend if self.pose_detector else "unavailable",
              "fps": round(self.v2_fps, 1) if v2_fresh else 0., "error": self.v2_error,
              "processed_frames": self.v2_processed_frames,
              "skipped_frames": self.v2_skipped_frames,
              "receive_to_result_p95_ms": round(float(np.percentile(self.v2_latencies, 95)), 1) if self.v2_latencies and v2_fresh else None,
              "telegram_confirmation_samples": len(self.delivery.confirmation_latencies_ms),
              "telegram_confirmations_tracked": self.delivery.confirmation_count,
              "telegram_confirmations_acked": self.delivery.confirmation_ack_count,
              "telegram_confirmation_p95_ms": round(float(np.percentile(self.delivery.confirmation_latencies_ms, 95)), 1) if self.delivery.confirmation_latencies_ms else None,
              "quality": "UNKNOWN" if not v2_fresh else "VALID" if any(r.get("quality") == "VALID" and r["state"] != "UNKNOWN" for r in self.v2_rows) else "UNKNOWN",
              "source_freshness": "waived" if v2_settings(camera)["source_freshness_waived"] else "unverified",
              "tracks": self.v2_rows if v2_fresh else []}
        result = {"camera_id": camera["id"], "camera_name": camera["name"], "state": state, "manual_enabled": enabled, "in_schedule": in_schedule, "camera_connected": fresh, "camera_error": self.reader.error if self.reader and self.reader.error else self.camera_error, "last_frame_at": last_frame.isoformat() if last_frame else None, "preview_at": self.preview_at.isoformat() if self.preview_at else None, "last_inference_at": self.last_inference.isoformat() if self.last_inference else None, "backend": self.detector.backend if self.detector else "unavailable", "fps": round(self.fps, 1) if inference_fresh else 0.0, "model_error": self.detector_error, "telegram_configured": self.telegram.configured, "telegram_error": self.delivery.error, "v2": v2}
        if self.demo:
            result["demo_state"] = self.demo_state
            result["demo_uploading"] = self.demo_uploading
            result["state"] = "monitoring" if self.demo_state == "playing" else self.demo_state
        return result
