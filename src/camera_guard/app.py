from __future__ import annotations

import logging
import os
import threading
import time
import uuid
from datetime import datetime, timezone
from dataclasses import replace
from pathlib import Path

import cv2

from camera_guard.capture.buffer import LatestFrame
from camera_guard.capture.ffmpeg import CameraReader
from camera_guard.config import ConfigStore, load_env
from camera_guard.inference.person import PersonDetector
from camera_guard.notifications.telegram import Telegram
from camera_guard.notifications.worker import DeliveryWorker
from camera_guard.rules.presence import Presence
from camera_guard.rules.roi import crop_roi, in_roi
from camera_guard.rules.schedule import active as schedule_active
from camera_guard.storage.photos import render_photo, save_photo
from camera_guard.storage.sqlite import Store
from camera_guard.storage.instance_lock import InstanceLock

LOG = logging.getLogger(__name__)


class CameraGuard:
    def __init__(self, config_path: Path):
        self.root = Path.cwd().resolve()
        load_env(self.root / ".env")
        self.config = ConfigStore(config_path)
        _, settings = self.config.snapshot()
        self.camera = settings["cameras"][0]
        self.data_dir = (self.root / settings["storage"]["directory"]).resolve()
        self.store = Store(self.data_dir / "events.sqlite3")
        self.store.bind_sessions_to_password(os.getenv("WEB_ADMIN_PASSWORD_HASH", ""))
        self.instance_lock = InstanceLock(self.data_dir / ".instance.lock")
        self.stop = threading.Event()
        self.control_lock = threading.RLock()
        self.buffer = LatestFrame()
        self.preview_lock = threading.Lock()
        self.preview: bytes | None = None
        self.preview_at: datetime | None = None
        self.detector: PersonDetector | None = None
        self.detector_error: str | None = None
        self.camera_error: str | None = None
        self.reader: CameraReader | None = None
        self.threads: list[threading.Thread] = []
        self.presence = Presence(int(self.camera["confirm_frames"]), float(self.camera["absence_seconds"]), active=self.store.state("presence_active", "0") == "1")
        self.telegram = Telegram(os.getenv("TELEGRAM_BOT_TOKEN", ""), os.getenv("TELEGRAM_CHAT_ID", ""))
        self.delivery = DeliveryWorker(self.store, self.telegram, self.stop, self.control_lock, lambda: self.camera["name"])
        self.last_inference: datetime | None = None
        self.fps = 0.0
        self._last_inference_mono = 0.0
        self._last_camera_frame_mono = time.monotonic()

    def start(self) -> None:
        self.instance_lock.acquire()
        _, settings = self.config.snapshot()
        model = settings["model"]
        try:
            self.detector = PersonDetector(self.root / model["primary"], self.root / model["fallback"], int(model["input_size"]))
        except Exception as exc:
            self.detector_error = f"Không nạp được model: {type(exc).__name__}"
            LOG.exception(self.detector_error)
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

    def _thread(self, target, name: str) -> None:
        thread = threading.Thread(target=target, name=name, daemon=True)
        thread.start()
        self.threads.append(thread)

    def shutdown(self) -> None:
        self.stop.set()
        if self.reader:
            self.reader.shutdown()
        for thread in self.threads:
            thread.join(timeout=4)
        self.store.close()
        self.instance_lock.release()

    def _process(self) -> None:
        last_seq = -1
        last_preview_mono = 0.0
        while not self.stop.is_set():
            frame = self.buffer.after(last_seq, timeout=1)
            if frame is None:
                self.presence.gap()
                continue
            last_seq = frame.sequence
            age = time.monotonic() - frame.received_mono
            if age > 2:
                self.presence.gap()
                continue
            now_mono = time.monotonic()
            if now_mono - last_preview_mono >= 1:
                self._set_preview(frame.image, frame.captured_at)
                last_preview_mono = now_mono
            if not self.detector:
                continue
            fps_goal = 5 if self.detector.backend == "DirectML" else 2
            if now_mono - self._last_inference_mono < 1 / fps_goal:
                continue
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
                    if self.store.state("manual_enabled", "1") != "1" or not schedule_active(datetime.now(timezone.utc), camera.get("schedule", [])):
                        self.presence.reset()
                        self.store.finish_presence()
                        continue
                    action = self.presence.observe(frame.sequence, bool(valid), now_mono)
                    if action == "started":
                        event_id = uuid.uuid4().hex
                        photo = render_photo(frame.image, valid)
                        path = save_photo(self.data_dir / "snapshots", camera["id"], frame.captured_at.date().isoformat(), event_id, photo)
                        self.store.create_event(event_id, camera["id"], frame.captured_at.isoformat(), str(path))
                    elif action == "ended":
                        self.store.finish_presence()
                self.detector_error = None
            except Exception as exc:
                self.detector_error = f"Lỗi nhận diện: {type(exc).__name__}"
                LOG.exception(self.detector_error)
                self.presence.gap()

    def _set_preview(self, image, captured_at: datetime) -> None:
        height, width = image.shape[:2]
        if max(height, width) > 1280:
            scale = 1280 / max(height, width)
            image = cv2.resize(image, (round(width * scale), round(height * scale)))
        ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 80])
        if ok:
            with self.preview_lock:
                self.preview = encoded.tobytes()
                self.preview_at = captured_at

    def _retention(self) -> None:
        while not self.stop.is_set():
            try:
                _, settings = self.config.snapshot()
                storage = settings["storage"]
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

    def list_events(self, page: int, start: str | None, end: str | None, status: str | None) -> dict:
        result = self.store.list_events(20, (page - 1) * 20, start, end, status)
        for item in result["items"]:
            item.pop("photo_path", None)
        return result | {"page": page}

    def get_event(self, event_id: str) -> dict | None:
        item = self.store.event(event_id)
        if item:
            item["has_photo"] = bool(item.pop("photo_path"))
        return item

    def get_photo_path(self, event_id: str) -> Path | None:
        item = self.store.event(event_id)
        if not item or not item["photo_path"]:
            return None
        path = Path(item["photo_path"]).resolve()
        if not path.is_relative_to((self.data_dir / "snapshots").resolve()):
            return None
        return path if path.is_file() else None

    def public_settings(self) -> dict:
        revision, config = self.config.snapshot()
        camera = config["cameras"][0]
        allowed = ("id", "name", "confidence", "confirm_frames", "absence_seconds", "roi", "schedule")
        return {"revision": revision, "camera": {key: camera[key] for key in allowed}, "telegram_configured": self.telegram.configured}

    def test_telegram(self) -> None:
        self.telegram.test()

    def update_settings(self, revision: int, fields: dict) -> int:
        with self.control_lock:
            new_revision = self.config.update_camera(revision, fields)
            _, settings = self.config.snapshot()
            self.camera = settings["cameras"][0]
            self.presence = Presence(int(self.camera["confirm_frames"]), float(self.camera["absence_seconds"]))
            self.store.finish_presence()
            return new_revision

    def status(self) -> dict:
        _, settings = self.config.snapshot()
        camera = settings["cameras"][0]
        enabled = self.store.state("manual_enabled", "1") == "1"
        in_schedule = schedule_active(datetime.now(timezone.utc), camera.get("schedule", []))
        last_frame = self.reader.last_frame if self.reader else None
        fresh = bool(last_frame and (datetime.now(timezone.utc) - last_frame).total_seconds() <= 2)
        state = "paused" if not enabled else "outside_schedule" if not in_schedule else "camera_offline" if not fresh else "model_error" if not self.detector or self.detector_error else "monitoring"
        inference_fresh = bool(self.last_inference and (datetime.now(timezone.utc) - self.last_inference).total_seconds() <= 2)
        return {"camera_id": camera["id"], "camera_name": camera["name"], "state": state, "manual_enabled": enabled, "in_schedule": in_schedule, "camera_connected": fresh, "camera_error": self.reader.error if self.reader and self.reader.error else self.camera_error, "last_frame_at": last_frame.isoformat() if last_frame else None, "preview_at": self.preview_at.isoformat() if self.preview_at else None, "last_inference_at": self.last_inference.isoformat() if self.last_inference else None, "backend": self.detector.backend if self.detector else "unavailable", "fps": round(self.fps, 1) if inference_fresh else 0.0, "model_error": self.detector_error, "telegram_configured": self.telegram.configured, "telegram_error": self.delivery.error}
