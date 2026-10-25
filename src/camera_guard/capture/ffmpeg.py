from __future__ import annotations

import json
import logging
import subprocess
import threading
import time
from datetime import datetime, timezone

import numpy as np

from camera_guard.capture.buffer import LatestFrame
from camera_guard.domain.types import FramePacket

LOG = logging.getLogger(__name__)
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class CameraReader:
    def __init__(self, camera_id: str, url: str, buffer: LatestFrame, stop: threading.Event):
        self.camera_id, self.url, self.buffer, self.stop = camera_id, url, buffer, stop
        self.connected = False
        self.last_frame: datetime | None = None
        self.error: str | None = None
        self.sequence = 0
        self.stream_id = 0
        self.process: subprocess.Popen | None = None

    def _dimensions(self) -> tuple[int, int]:
        result = subprocess.run(["ffprobe", "-v", "error", "-rtsp_transport", "tcp", "-select_streams", "v:0", "-show_entries", "stream=width,height", "-of", "json", self.url], capture_output=True, timeout=15, creationflags=NO_WINDOW)
        data = json.loads(result.stdout)
        stream = data["streams"][0]
        return int(stream["width"]), int(stream["height"])

    def run(self) -> None:
        backoff = 1
        while not self.stop.is_set():
            started = time.monotonic()
            try:
                width, height = self._dimensions()
                if width <= 0 or height <= 0 or width * height > 16_000_000:
                    raise ValueError("Kích thước luồng không hợp lệ")
                # Do not let timestamp jumps manufacture repeated frames that look fresh.
                command = ["ffmpeg", "-nostdin", "-loglevel", "error", "-rtsp_transport", "tcp", "-i", self.url, "-an", "-sn", "-fps_mode", "passthrough", "-f", "rawvideo", "-pix_fmt", "bgr24", "pipe:1"]
                self.process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, bufsize=width * height * 3, creationflags=NO_WINDOW)
                self.stream_id += 1
                threading.Thread(target=self._drain_stderr, args=(self.process,), daemon=True).start()
                frame_bytes = width * height * 3
                last_read = time.monotonic()
                def watchdog(proc: subprocess.Popen):
                    while proc.poll() is None and not self.stop.is_set():
                        if time.monotonic() - last_read > 10:
                            proc.kill()
                            break
                        time.sleep(1)
                threading.Thread(target=watchdog, args=(self.process,), daemon=True).start()
                while not self.stop.is_set():
                    raw = self.process.stdout.read(frame_bytes)
                    if len(raw) != frame_bytes:
                        break
                    last_read = time.monotonic()
                    self.sequence += 1
                    now = datetime.now(timezone.utc)
                    self.buffer.put(FramePacket(self.camera_id, self.sequence, now, last_read, np.frombuffer(raw, dtype=np.uint8).reshape(height, width, 3).copy(), self.stream_id))
                    self.last_frame = now
                    self.connected = True
                    self.error = None
                if time.monotonic() - started > 30:
                    backoff = 1
            except Exception as exc:
                self.error = f"Không đọc được camera: {type(exc).__name__}"
                LOG.warning(self.error)
            finally:
                self.connected = False
                if self.process and self.process.poll() is None:
                    self.process.kill()
                if self.process:
                    try:
                        self.process.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        pass
                self.process = None
            self.stop.wait(backoff)
            backoff = min(30, backoff * 2)

    def _drain_stderr(self, process: subprocess.Popen) -> None:
        try:
            while process.stderr and process.stderr.readline():
                pass  # FFmpeg can echo credential-bearing URLs, so discard stderr.
        except OSError:
            pass

    def shutdown(self) -> None:
        if self.process and self.process.poll() is None:
            self.process.kill()
