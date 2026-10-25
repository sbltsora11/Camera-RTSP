"""Compare original PyTorch RTMO-s with ONNX on the same full-color frames."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys

import cv2
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from camera_guard.domain.types import FramePacket, PersonPose
from camera_guard.inference.pose import PoseDetector
from scripts.benchmark_pose import parity
from scripts.export_pose_model import CHECKPOINT_SHA256, configure_size


def meets_parity(rows: list[dict]) -> bool:
    return bool(rows) and all(
        r["unmatched_gpu"] == r["unmatched_cpu"] == 0
        and (r["min_bbox_iou"] is None or r["min_bbox_iou"] >= .99)
        and (r["max_detection_score_error"] is None or r["max_detection_score_error"] <= .001)
        and all(error <= .1 for error in r["keypoint_errors_px"])
        for r in rows)


def main() -> None:
    import torch
    import mmpose
    from mmengine import Config
    from mmpose.apis import init_model, inference_bottomup

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("media", nargs="+", type=Path)
    parser.add_argument("--onnx", nargs="+", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--rgb-right", action="store_true")
    parser.add_argument("--frames", type=int, default=30)
    parser.add_argument("--size", type=int, choices=(480, 640), default=640)
    args = parser.parse_args()
    if args.frames < 1 or any(not p.is_file() for p in (*args.media, *args.onnx)):
        parser.error("Existing media/model files and positive frame count are required")
    args.output.mkdir(parents=True, exist_ok=False)
    torch.set_num_threads(4)
    checkpoint = ROOT / "models/weights/rtmo-s.pth"
    with checkpoint.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != CHECKPOINT_SHA256:
            raise ValueError("RTMO checkpoint checksum mismatch")
    config = Path(mmpose.__file__).parent / ".mim/configs/body_2d_keypoint/rtmo/body7/rtmo-s_8xb32-600e_body7-640x640.py"
    source = init_model(configure_size(Config.fromfile(str(config)), args.size), str(checkpoint), device="cpu")
    models = [(p, PoseDetector(p, gpu=False)) for p in args.onnx]
    results = []
    for path in args.media:
        still = cv2.imread(str(path)) if path.suffix.lower() in (".jpg", ".png", ".jpeg") else None
        cap = cv2.VideoCapture() if still is not None else cv2.VideoCapture(str(path))
        count = 1 if still is not None else int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
        fps = 1 if still is not None else cap.get(cv2.CAP_PROP_FPS)
        if count < 1 or fps <= 0:
            raise ValueError("Cannot read media metadata")
        comparisons = [[] for _ in models]
        reference_people = 0
        try:
            for index in np.unique(np.linspace(0, count - 1, min(count, args.frames), dtype=int)):
                if still is not None:
                    image = still.copy()
                else:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, int(index))
                    ok, image = cap.read()
                    if not ok:
                        raise ValueError("Cannot decode selected frame")
                if args.rgb_right:
                    if image.shape[:2] != (240, 640):
                        raise ValueError("RGB-right requires 640x240 sample media")
                    image = image[:, 320:].copy()
                frame = FramePacket("offline", int(index), datetime.now(timezone.utc), float(index / fps), image)
                instances = inference_bottomup(source, image)[0].pred_instances
                references = []
                for box, score, xy, scores in zip(instances.bboxes, instances.bbox_scores, instances.keypoints, instances.keypoint_scores):
                    if score < .5:
                        continue
                    box = np.clip(box, [0, 0, 0, 0], [image.shape[1], image.shape[0], image.shape[1], image.shape[0]])
                    if box[2] <= box[0] or box[3] <= box[1]:
                        continue
                    references.append(PersonPose(tuple(box), float(score), xy, scores, int(index), frame.received_mono, frame.captured_at))
                reference_people += len(references)
                for rows, (_, model) in zip(comparisons, models):
                    rows.append(parity(model.estimate(frame), references))
        finally:
            cap.release()
        for (model_path, _), rows in zip(models, comparisons):
            errors = [e for row in rows for e in row["keypoint_errors_px"]]
            overlaps = [r["min_bbox_iou"] for r in rows if r["min_bbox_iou"] is not None]
            scores = [r["max_detection_score_error"] for r in rows if r["max_detection_score_error"] is not None]
            result = {"media": path.name, "onnx": str(model_path), "frames": len(rows), "reference_people": reference_people,
                      "unmatched_onnx": sum(r["unmatched_gpu"] for r in rows), "unmatched_pytorch": sum(r["unmatched_cpu"] for r in rows),
                      "min_bbox_iou": min(overlaps) if overlaps else None, "max_detection_score_error": max(scores) if scores else None,
                      "keypoint_error_max_px": max(errors) if errors else None,
                      "keypoint_error_p95_px": float(np.percentile(errors, 95)) if errors else None,
                      "pass": meets_parity(rows)}
            results.append(result)
            print(json.dumps(result), flush=True)
            (args.output / "progress.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    summary = {"scope": "numerical PyTorch/ONNX parity, not labeled real-world accuracy", "confidence": .5,
               "criteria": {"bbox_iou_min": .99, "score_error_max": .001, "visible_keypoint_error_max_px": .1, "unmatched": 0},
               "checkpoint_sha256": CHECKPOINT_SHA256,
               "models": {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p, _ in models},
               "results": results, "pass": all(r["pass"] for r in results)}
    (args.output / "results.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    if not summary["pass"]:
        raise SystemExit("PyTorch/ONNX parity failed; see results.json")


if __name__ == "__main__":
    main()
