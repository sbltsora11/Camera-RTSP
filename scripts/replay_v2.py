"""Replay local videos on decoded timestamps; no camera, database or notifications."""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import math
from pathlib import Path

import cv2

from camera_guard.domain.types import FramePacket
from camera_guard.inference.pose import PoseDetector
from camera_guard.rules.activity import ActivityRules
from camera_guard.rules.v2 import VIDEO_REPLAY_FPS, V2Pipeline


def replay(videos: list[Path], output: Path, model: Path, rgb_right: bool = False) -> dict:
    if not videos or any(not p.is_file() for p in videos) or len({p.stem for p in videos}) != len(videos):
        raise ValueError("Expected existing videos with unique names")
    output.mkdir(parents=True, exist_ok=False)
    detector = PoseDetector(model)
    reports = []
    for video in videos:
        capture = cv2.VideoCapture(str(video))
        try:
            fps = capture.get(cv2.CAP_PROP_FPS)
            if not capture.isOpened() or not math.isfinite(fps) or fps <= 0:
                raise ValueError("Cannot read constant-FPS video")
            sample_fps = min(fps, VIDEO_REPLAY_FPS)
            pipeline = V2Pipeline(video.stem, {"source_freshness_waived": True}, fps=max(1, round(sample_fps)))
            counters, identities, events = Counter(), set(), []
            sequence = 0
            first_timestamp, last_timestamp, next_sample = None, None, 0.
            with (output / f"{video.stem}.jsonl").open("w", encoding="utf-8") as stream:
                while True:
                    ok, image = capture.read()
                    if not ok:
                        break
                    index = sequence
                    sequence += 1
                    timestamp = capture.get(cv2.CAP_PROP_POS_MSEC) / 1000
                    if not math.isfinite(timestamp) or timestamp < 0 or (last_timestamp is not None and timestamp < last_timestamp):
                        raise ValueError("Decoder did not provide increasing video timestamps")
                    if timestamp == last_timestamp:
                        counters["duplicate_timestamps"] += 1
                        continue
                    last_timestamp = timestamp
                    if first_timestamp is None:
                        first_timestamp = timestamp
                    sample_time = timestamp - first_timestamp
                    if sample_time + 1e-6 < next_sample:
                        continue
                    next_sample = (math.floor((sample_time + 1e-6) * VIDEO_REPLAY_FPS) + 1) / VIDEO_REPLAY_FPS
                    if rgb_right:
                        if image.shape[:2] != (240, 640):
                            raise ValueError("RGB-right only supports confirmed 640x240 depth/RGB samples")
                        image = image[:, 320:].copy()
                    frame = FramePacket(video.stem, index, datetime.now(timezone.utc), sample_time, image)
                    poses = detector.estimate(frame, .1)
                    rows = pipeline.update(frame, poses, [])
                    counters["frames"] += 1
                    counters["poses"] += len(poses)
                    counters["unknown_frames"] += int(not rows or all(row["state"] == "UNKNOWN" for row in rows))
                    for row in rows:
                        counters[row["state"]] += 1
                        identities.add(row["track_ref"])
                        for kind in row["events"]:
                            events.append({"time": sample_time, "kind": kind, "track_ref": row["track_ref"]})
                    stream.write(json.dumps({"sample_time": sample_time, "frame_id": index, "tracks": rows}) + "\n")
            if sequence > 1 and last_timestamp == first_timestamp:
                raise ValueError("Decoder did not provide increasing video timestamps")
            reports.append({"video": video.name, "video_sha256": hashlib.sha256(video.read_bytes()).hexdigest(),
                            "video_fps": fps, "sample_fps": sample_fps, "time_source": "decoded_POS_MSEC",
                            "counts": dict(counters), "track_fragments": len(identities), "events": events})
        finally:
            capture.release()
    report = {"scope": "development replay; no ground-truth accuracy acceptance", "rule_version": ActivityRules.version,
              "model_sha256": detector.path_hash, "reports": reports,
              "id_switches": "not_measured_without_identity_labels", "accuracy": "not_measured_without_event_labels"}
    (output / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("videos", nargs="+", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--pose-model", type=Path, default=Path("models/weights/rtmo-s.onnx"))
    parser.add_argument("--rgb-right", action="store_true")
    args = parser.parse_args()
    print(json.dumps(replay(args.videos, args.output, args.pose_model, args.rgb_right)))


if __name__ == "__main__":
    main()
