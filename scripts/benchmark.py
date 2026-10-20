"""Measure inference speed for a local C6N video without sending alerts."""
from __future__ import annotations

import argparse
import statistics
import time
from pathlib import Path

import cv2

from camera_guard.inference.person import PersonDetector

parser = argparse.ArgumentParser()
parser.add_argument("video", type=Path, help="Video hoặc ảnh lặp lại để đo sơ bộ")
parser.add_argument("model", type=Path)
parser.add_argument("--cpu", action="store_true")
parser.add_argument("--frames", type=int, default=300)
args = parser.parse_args()
capture = cv2.VideoCapture(str(args.video))
still = cv2.imread(str(args.video)) if args.video.suffix.lower() in (".jpg", ".jpeg", ".png") else None
if still is None and not capture.isOpened():
    raise SystemExit("Không mở được video/ảnh")
detector = PersonDetector(args.model, args.model)
if args.cpu:
    detector.session = detector._session(args.model, gpu=False)
samples = []
while len(samples) < args.frames + 5:
    if still is not None:
        frame = still
    else:
        ok, frame = capture.read()
        if not ok:
            break
    start = time.perf_counter()
    detector.detect(frame, 0.5)
    samples.append(time.perf_counter() - start)
samples = samples[5:]
if not samples:
    raise SystemExit("Video không có frame")
ordered = sorted(samples)
print(f"Backend: {detector.backend}; frames: {len(samples)}; FPS: {1/statistics.mean(samples):.2f}; p95: {ordered[int(.95*(len(ordered)-1))]*1000:.1f} ms")
