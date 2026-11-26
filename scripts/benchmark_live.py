"""Bounded live V1 diagnostic: one reader, no events, photos or Telegram messages."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import subprocess
import threading
import time
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from camera_guard.capture.buffer import LatestFrame
from camera_guard.capture.ffmpeg import CameraReader, NO_WINDOW
from camera_guard.config import ConfigStore, load_env
from camera_guard.inference.person import PersonDetector
from camera_guard.inference.pose import PoseDetector
from camera_guard.domain.types import Detection
from camera_guard.rules.roi import crop_roi, in_roi
from camera_guard.storage.instance_lock import InstanceLock


def timing(values: list[float]) -> dict:
    return {"count": len(values), "p50_ms": float(np.percentile(values, 50)) * 1000 if values else None,
            "p95_ms": float(np.percentile(values, 95)) * 1000 if values else None,
            "max_ms": max(values) * 1000 if values else None}


def gpu_sample() -> str | None:
    try:
        result = subprocess.run(["nvidia-smi", "--query-gpu=utilization.gpu,memory.used", "--format=csv,noheader,nounits"],
                                capture_output=True, text=True, timeout=3, creationflags=NO_WINDOW)
        return result.stdout.strip() if result.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def process_sample(pid: int) -> dict | None:
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    class Memory(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)] + [
            (name, ctypes.c_size_t) for name in ("peak_rss", "rss", "peak_paged", "paged", "peak_nonpaged", "nonpaged", "commit", "peak_commit")]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.K32GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Memory), wintypes.DWORD]
    handle = kernel.OpenProcess(0x410, False, pid)
    if not handle:
        return None
    try:
        counters = Memory()
        counters.cb = ctypes.sizeof(counters)
        if not kernel.K32GetProcessMemoryInfo(handle, ctypes.byref(counters), counters.cb):
            return None
        return {"pid": pid, "rss_mib": counters.rss / 1024**2, "commit_mib": counters.commit / 1024**2}
    finally:
        kernel.CloseHandle(handle)


def run(config: Path, output: Path, seconds: float, pose_model: Path | None = None, *, profile: bool = True) -> dict:
    if not math.isfinite(seconds) or not 0 < seconds <= 3600:
        raise ValueError("Duration must be between 0 and 3600 seconds")
    load_env(Path.cwd() / ".env")
    _, settings = ConfigStore(config).snapshot()
    camera, model = settings["cameras"][0], settings["model"]
    url = os.getenv(camera.get("rtsp_env", "RTSP_URL"), "")
    if not url:
        raise ValueError("RTSP is not configured")
    lock = InstanceLock(Path(settings["storage"]["directory"]) / ".instance.lock")
    lock.acquire()
    stop = threading.Event()
    reader = None
    thread = None
    try:
        output.mkdir(parents=True, exist_ok=False)
        detector = (PoseDetector(pose_model, profile_prefix=output / "pose-profile" if profile else None) if pose_model is not None else
                    PersonDetector(Path(model["primary"]), Path(model["fallback"]), int(model.get("input_size", 640))))
        buffer = LatestFrame()
        reader = CameraReader(camera["id"], url, buffer, stop)
        thread = threading.Thread(target=reader.run, daemon=True)
        thread.start()
        started, cpu_start = time.monotonic(), time.process_time()
        sequence, last_inference, previous_sample, last_report = -1, 0.0, None, -10.0
        receive_latency, inference_latency, gaps = [], [], []
        stats = {"status": "running", "started_at_utc": datetime.now(timezone.utc).isoformat(), "planned_seconds": seconds,
                 "roi": camera.get("roi", []), "confidence": float(camera["confidence"]), "processed_frames": 0,
                 "frames_with_person_in_roi": 0, "stale_frames": 0, "inference_errors": 0,
                 "first_frame_seconds": None, "ffmpeg_restart_requested": False, "ffmpeg_recovery_seconds": None,
                 "scope": "reader + full-image pose + ROI count" if pose_model is not None else "reader + ROI + detector only; no presence rules, storage, web or Telegram",
                 "pose_model": str(pose_model) if pose_model is not None else None,
                 "pose_model_sha256": hashlib.sha256(pose_model.read_bytes()).hexdigest() if pose_model is not None else None,
                 "pose_input_region": "full_frame" if pose_model is not None else None,
                 "sample_clock": "frame.received_mono; local FFmpeg receive time, not camera capture time",
                 "source_latency_ms": None,
                 "profiling_enabled": pose_model is not None and profile}
        old_process, restart_at = None, None

        def report(status: str) -> dict:
            elapsed = time.monotonic() - started
            stats.update(status=status, elapsed_seconds=elapsed, received_frames=reader.sequence,
                         backend=detector.backend, reader_error=reader.error, processed_fps=stats["processed_frames"] / max(elapsed, .001),
                         python_cpu_core_percent=100 * (time.process_time() - cpu_start) / max(elapsed, .001),
                         receive_to_result=timing(receive_latency), inference=timing(inference_latency), sample_gaps=timing(gaps))
            temporary = output / "summary.tmp"
            temporary.write_text(json.dumps(stats, indent=2), encoding="utf-8")
            temporary.replace(output / "summary.json")
            return stats

        with (output / "samples.jsonl").open("w", encoding="utf-8") as samples, (output / "resources.jsonl").open("w", encoding="utf-8") as resources:
            report("running")
            while time.monotonic() - started < seconds and not (output / "STOP").exists():
                now = time.monotonic()
                if now - started - last_report >= 10:
                    resources.write(json.dumps({"elapsed_seconds": now - started, "gpu_utilization_percent_memory_mib": gpu_sample(),
                                                "python": process_sample(os.getpid()),
                                                "ffmpeg": process_sample(reader.process.pid) if reader.process else None}) + "\n")
                    resources.flush()
                    report("running")
                    last_report = now - started
                # Restart only the FFmpeg child owned by this diagnostic, once after 30 seconds.
                if not stats["ffmpeg_restart_requested"] and now - started >= 30 and reader.process and reader.connected:
                    old_process, restart_at = reader.process, now
                    reader.shutdown()
                    stats["ffmpeg_restart_requested"] = True
                frame = buffer.after(sequence, timeout=.25)
                if frame is None:
                    continue
                sequence = frame.sequence
                now = time.monotonic()
                if stats["first_frame_seconds"] is None:
                    stats["first_frame_seconds"] = now - started
                if restart_at is not None and stats["ffmpeg_recovery_seconds"] is None and reader.process is not None and reader.process is not old_process and frame.received_mono > restart_at:
                    stats["ffmpeg_recovery_seconds"] = now - restart_at
                if now - frame.received_mono > 2:
                    stats["stale_frames"] += 1
                    continue
                fps = 5 if detector.backend == "DirectML" else 2
                if pose_model is None and now - last_inference < 1 / fps:
                    continue
                last_inference = now
                try:
                    if pose_model is not None:
                        poses = detector.estimate(frame, float(camera["confidence"]))
                        detections = [Detection(*pose.bbox, pose.detection_score) for pose in poses]
                    else:
                        image, left, top = crop_roi(frame.image, camera.get("roi", []))
                        detections = [replace(d, x1=d.x1 + left, x2=d.x2 + left, y1=d.y1 + top, y2=d.y2 + top)
                                      for d in detector.detect(image, float(camera["confidence"]))]
                    valid = [d for d in detections if in_roi(d, frame.image.shape[1], frame.image.shape[0], camera.get("roi", []))]
                except Exception as exc:
                    stats["inference_errors"] += 1
                    stats["last_inference_error"] = type(exc).__name__
                    continue
                finished = time.monotonic()
                receive_latency.append(finished - frame.received_mono)
                inference_latency.append(finished - now)
                if previous_sample is not None:
                    gaps.append(frame.received_mono - previous_sample)
                previous_sample = frame.received_mono
                stats["processed_frames"] += 1
                stats["frames_with_person_in_roi"] += bool(valid)
                samples.write(json.dumps({"elapsed_seconds": now - started, "sequence": sequence, "received_at_utc": frame.captured_at.isoformat(),
                                          "sample_time": frame.received_mono - started,
                                          "receive_to_result_ms": (finished - frame.received_mono) * 1000,
                                          "inference_ms": (finished - now) * 1000, "persons_in_roi": len(valid), "backend": detector.backend}) + "\n")
                samples.flush()
            if pose_model is not None and profile:
                stats["profile"] = detector.session.end_profiling()
            return report("stopped" if (output / "STOP").exists() else "completed")
    finally:
        stop.set()
        if reader:
            reader.shutdown()
        if thread:
            thread.join(timeout=20)
        lock.release()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=Path("config/config.yaml"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--seconds", type=float, default=3600)
    parser.add_argument("--pose-model", type=Path, help="Measure full-image RTMO throughput without V1 FPS throttle")
    parser.add_argument("--no-profile", action="store_true", help="Disable pose operator profiling for memory measurements")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args.config, args.output, args.seconds, args.pose_model, profile=not args.no_profile)), flush=True)
    except Exception as exc:
        # Camera URLs and credentials must not appear in exception output.
        parser.exit(1, f"Diagnostic failed: {type(exc).__name__}\n")


if __name__ == "__main__":
    main()
