from __future__ import annotations

from collections import deque
from pathlib import Path
import threading
import time
import subprocess

import cv2
import numpy as np

from camera_guard.capture.ffmpeg import NO_WINDOW


class ClipRecorder:
    """Bounded JPEG ring and a single encoder; never opens a camera."""

    pre_seconds = 5
    post_seconds = 40

    def __init__(self, root: Path, store):
        self.root, self.store = root, store
        self.ring = deque()
        self.jobs = {}
        self.lock = threading.Lock()
        self.stop = threading.Event()
        self.last_time = -float("inf")
        self.thread = None

    def start(self):
        self.thread = threading.Thread(target=self.run, name="clips", daemon=True)
        self.thread.start()

    def add(self, image, sample_time: float):
        if sample_time - self.last_time < .19:
            return
        self.last_time = sample_time
        height, width = image.shape[:2]
        scale = min(640 / width, 360 / height)
        image = cv2.resize(image, (max(2, round(width * scale) // 2 * 2), max(2, round(height * scale) // 2 * 2)))
        ok, data = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if not ok:
            return
        item = sample_time, data.tobytes()
        with self.lock:
            self.ring.append(item)
            while self.ring and (sample_time - self.ring[0][0] > self.pre_seconds or len(self.ring) > 30 or sum(len(x[1]) for x in self.ring) > 8 * 1024**2):
                self.ring.popleft()
            for job in self.jobs.values():
                if job["deadline"] == 0 or sample_time > job["end"]:
                    continue
                if len(job["frames"]) < 250 and sum(len(x[1]) for x in job["frames"]) + len(item[1]) <= 32 * 1024**2:
                    job["frames"].append(item)
                else:
                    job["partial"] = True

    def request(self, event_id: str, sample_time: float) -> bool:
        with self.lock:
            if len(self.jobs) >= 2 or not self.ring:
                return False
            self.jobs[event_id] = {"frames": list(self.ring), "end": sample_time + self.post_seconds,
                                   "partial": sample_time - self.ring[0][0] < self.pre_seconds - .5,
                                   "deadline": time.monotonic() + self.post_seconds + .5}
            return True

    def reset(self, *, partial: bool = True):
        with self.lock:
            self.ring.clear()
            for job in self.jobs.values():
                job["partial"] = job["partial"] or partial
                job["deadline"] = 0
        self.last_time = -float("inf")

    def run(self):
        while True:
            ready = None
            with self.lock:
                for event_id, job in self.jobs.items():
                    if self.stop.is_set() or time.monotonic() >= job["deadline"]:
                        ready = event_id, job
                        del self.jobs[event_id]
                        break
            if ready:
                self.encode(*ready)
            elif self.stop.is_set():
                return
            else:
                self.stop.wait(.1)

    def encode(self, event_id, job):
        temporary = self.root / f"{event_id}.tmp.mp4"
        final = self.root / f"{event_id}.mp4"
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            frames = job["frames"]
            if len(frames) < 2:
                raise ValueError("Too few clip frames")
            image = cv2.imdecode(np.frombuffer(frames[0][1], np.uint8), cv2.IMREAD_COLOR)
            if image is None:
                raise ValueError("Invalid clip frame")
            height, width = image.shape[:2]
            index = 0
            jpeg_frames = []
            for timestamp in np.arange(frames[0][0], frames[-1][0] + .01, .2):
                while index + 1 < len(frames) and frames[index + 1][0] <= timestamp:
                    index += 1
                jpeg_frames.append(frames[index][1])
            subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-f", "image2pipe", "-vcodec", "mjpeg",
                            "-r", "5", "-i", "pipe:0", "-vf", f"scale={width}:{height}", "-an", "-c:v", "libx264",
                            "-threads", "2", "-preset", "ultrafast", "-crf", "28", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(temporary)],
                           input=b"".join(jpeg_frames), capture_output=True, timeout=20, check=True, creationflags=NO_WINDOW)
            if temporary.stat().st_size < 100:
                raise OSError("Empty clip")
            temporary.replace(final)
            partial = job["partial"] or self.stop.is_set() or frames[-1][0] < job["end"] - .5 or any(b[0] - a[0] > .5 for a, b in zip(frames, frames[1:]))
            self.store.set_clip(event_id, "ready", str(final), partial)
            self.store.prune_clips(self.root)
        except Exception:
            self.store.set_clip(event_id, "failed")
        finally:
            temporary.unlink(missing_ok=True)

    def close(self):
        self.stop.set()
        if self.thread:
            self.thread.join()
