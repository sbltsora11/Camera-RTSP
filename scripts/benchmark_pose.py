"""Offline RTMO-s/YOLO V1 comparison and CPU/DirectML parity; never send alerts."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import time

import cv2
import numpy as np

from camera_guard.domain.types import FramePacket
from camera_guard.inference.person import PersonDetector
from camera_guard.inference.pose import PoseDetector


def iou(a, b) -> float:
    overlap = np.maximum(0, np.minimum(a[2:], b[2:]) - np.maximum(a[:2], b[:2]))
    intersection = float(np.prod(overlap))
    return intersection / max(1e-9, (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - intersection)


def parity(gpu, cpu) -> dict:
    unmatched = list(range(len(cpu)))
    matches, errors, scores = [], [], []
    for pose in gpu:
        if not unmatched:
            break
        index = max(unmatched, key=lambda j: iou(pose.bbox, cpu[j].bbox))
        overlap = iou(pose.bbox, cpu[index].bbox)
        if overlap < .5:
            continue
        reference = cpu[index]
        unmatched.remove(index)
        matches.append(overlap)
        visible = (pose.keypoint_scores >= .3) & (reference.keypoint_scores >= .3)
        errors.extend(np.linalg.norm(pose.keypoints[visible] - reference.keypoints[visible], axis=1).tolist())
        scores.append(abs(pose.detection_score - reference.detection_score))
    return {"matches": len(matches), "unmatched_gpu": len(gpu) - len(matches), "unmatched_cpu": len(unmatched),
            "min_bbox_iou": min(matches) if matches else None, "keypoint_errors_px": errors,
            "max_detection_score_error": max(scores) if scores else None}


def latency(values) -> dict:
    return {"frames": len(values), "fps": len(values) / sum(values),
            "p50_ms": float(np.percentile(values, 50)) * 1000, "p95_ms": float(np.percentile(values, 95)) * 1000}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--pose-model", type=Path, default=Path("models/weights/rtmo-s.onnx"))
    parser.add_argument("--rgb-right", action="store_true", help="Only for confirmed 640x240 depth/RGB sample clips")
    args = parser.parse_args()
    if not 1 <= args.frames <= 10000 or any(not p.is_file() for p in args.videos) or len({p.stem for p in args.videos}) != len(args.videos):
        parser.error("Provide existing local files with unique stems and 1..10000 frames")
    args.output.mkdir(parents=True, exist_ok=False)
    gpu = PoseDetector(args.pose_model, profile_prefix=args.output / "directml")
    cpu = PoseDetector(args.pose_model, gpu=False)
    yolo = PersonDetector(Path("models/weights/yolo26s.onnx"), Path("models/weights/yolo26n.onnx"))
    warmup = FramePacket("offline", 0, datetime.now(timezone.utc), 0., np.zeros((640, 640, 3), np.uint8))
    for _ in range(5):
        gpu.estimate(warmup)
        cpu.estimate(warmup)
        yolo.detect(warmup.image, .5)
    results = []
    try:
        for video in args.videos:
            still = cv2.imread(str(video)) if video.suffix.lower() in (".jpg", ".jpeg", ".png") else None
            capture = cv2.VideoCapture() if still is not None else cv2.VideoCapture(str(video))
            if still is None and not capture.isOpened():
                raise ValueError(f"Cannot open: {video.name}")
            count = 1 if still is not None else int(capture.get(cv2.CAP_PROP_FRAME_COUNT))
            fps = 1. if still is not None else capture.get(cv2.CAP_PROP_FPS)
            if count <= 0 or fps <= 0:
                raise ValueError("Expected local media with frame count and FPS")
            indices = np.unique(np.linspace(0, count - 1, min(count, args.frames), dtype=int))
            timings = {name: [] for name in ("rtmo_directml", "rtmo_cpu", "yolo_v1")}
            rows, errors = [], []
            try:
                with (args.output / f"{video.stem}-poses.jsonl").open("w", encoding="utf-8") as output:
                    for index in indices:
                        if still is not None:
                            image = still.copy()
                        else:
                            capture.set(cv2.CAP_PROP_POS_FRAMES, int(index))
                            ok, image = capture.read()
                            if not ok:
                                raise ValueError("Cannot decode a selected frame")
                        if args.rgb_right:
                            if image.shape[:2] != (240, 640):
                                raise ValueError("--rgb-right requires 640x240 depth/RGB clips")
                            image = image[:, 320:].copy()
                        frame = FramePacket("offline", int(index), datetime.now(timezone.utc), float(index / fps), image)
                        start = time.perf_counter()
                        poses = gpu.estimate(frame)
                        timings["rtmo_directml"].append(time.perf_counter() - start)
                        start = time.perf_counter()
                        references = cpu.estimate(frame)
                        timings["rtmo_cpu"].append(time.perf_counter() - start)
                        start = time.perf_counter()
                        people = yolo.detect(image, .5)
                        timings["yolo_v1"].append(time.perf_counter() - start)
                        comparison = parity(poses, references)
                        errors.extend(comparison.pop("keypoint_errors_px"))
                        rows.append({"frame": int(index), "sample_time": frame.received_mono, "rtmo_people": len(poses),
                                     "yolo_people": len(people), "parity": comparison})
                        output.write(json.dumps(rows[-1] | {"poses": [{"bbox": p.bbox, "detection_score": p.detection_score,
                                                                      "keypoints": p.keypoints.tolist(), "keypoint_scores": p.keypoint_scores.tolist()} for p in poses]}) + "\n")
                        if index in (indices[0], indices[len(indices) // 2], indices[-1]):
                            for pose in poses:
                                x1, y1, x2, y2 = map(round, pose.bbox)
                                cv2.rectangle(image, (x1, y1), (x2, y2), (0, 255, 0), 1)
                                for (x, y), score in zip(pose.keypoints, pose.keypoint_scores):
                                    if score >= .3 and 0 <= x < image.shape[1] and 0 <= y < image.shape[0]:
                                        cv2.circle(image, (round(x), round(y)), 2, (0, 0, 255), -1)
                            if not cv2.imwrite(str(args.output / f"{video.stem}-{index}.jpg"), image):
                                raise OSError("Cannot save pose preview")
            finally:
                capture.release()
            overlaps = [row["parity"]["min_bbox_iou"] for row in rows if row["parity"]["min_bbox_iou"] is not None]
            scores = [row["parity"]["max_detection_score_error"] for row in rows if row["parity"]["max_detection_score_error"] is not None]
            result = {"file": str(video), "frames": len(rows), "confidence": .5, "input_size": gpu.size,
                      "rtmo_backend": gpu.backend, "yolo_backend": yolo.backend,
                      "timing": {name: latency(values) for name, values in timings.items()},
                      "rtmo_frames_with_person": sum(row["rtmo_people"] > 0 for row in rows),
                      "yolo_frames_with_person": sum(row["yolo_people"] > 0 for row in rows),
                      "unmatched_gpu": sum(row["parity"]["unmatched_gpu"] for row in rows),
                      "unmatched_cpu": sum(row["parity"]["unmatched_cpu"] for row in rows),
                      "min_bbox_iou": min(overlaps) if overlaps else None,
                      "max_detection_score_error": max(scores) if scores else None,
                      "keypoint_error_p95_px": float(np.percentile(errors, 95)) if errors else None}
            results.append(result)
            print(json.dumps(result), flush=True)
    finally:
        profile = gpu.session.end_profiling()
        events = json.loads(Path(profile).read_text(encoding="utf-8"))
        providers = Counter(e.get("args", {}).get("provider") for e in events if e.get("args", {}).get("provider"))
        cpu_ops = Counter(e["args"].get("op_name") for e in events if e.get("args", {}).get("provider") == "CPUExecutionProvider")
        (args.output / "results.json").write_text(json.dumps({"videos": results, "profile": profile,
                                                               "provider_events": dict(providers), "cpu_ops": dict(cpu_ops)}, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
