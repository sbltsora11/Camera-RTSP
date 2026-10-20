"""Compare source checkpoint and ONNX detections on the same local images.

Requires the separate export environment with ultralytics and onnxruntime.
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
from ultralytics import YOLO


def iou(a, b):
    x1, y1 = np.maximum(a[:2], b[:2])
    x2, y2 = np.minimum(a[2:4], b[2:4])
    overlap = max(0, x2 - x1) * max(0, y2 - y1)
    area_a = max(0, a[2] - a[0]) * max(0, a[3] - a[1])
    area_b = max(0, b[2] - b[0]) * max(0, b[3] - b[1])
    return overlap / max(1, area_a + area_b - overlap)

parser = argparse.ArgumentParser()
parser.add_argument("variant", choices=("yolo26s", "yolo26n"))
parser.add_argument("images", nargs="+", type=Path)
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
pt = YOLO(str(root / "models" / "weights" / f"{args.variant}.pt"))
onnx = YOLO(str(root / "models" / "weights" / f"{args.variant}.onnx"))

for image in args.images:
    if not image.is_file():
        raise SystemExit(f"Không thấy ảnh: {image}")
    originals = pt.predict(source=str(image), imgsz=640, conf=.25, verbose=False, device="cpu")[0].boxes
    exported = onnx.predict(source=str(image), imgsz=640, conf=.25, verbose=False, device="cpu")[0].boxes
    a, b = originals.data.cpu().numpy(), exported.data.cpu().numpy()
    if a.shape != b.shape:
        raise SystemExit(f"{image}: số detection khác: {a.shape[0]} / {b.shape[0]}")
    if a.size:
        unmatched = list(range(len(b)))
        min_iou, max_score = 1., 0.
        for source in a:
            same_class = [j for j in unmatched if b[j, 5] == source[5]]
            if not same_class:
                raise SystemExit(f"{image}: lớp detection khác")
            j = max(same_class, key=lambda k: iou(source, b[k]))
            unmatched.remove(j)
            min_iou = min(min_iou, float(iou(source, b[j])))
            max_score = max(max_score, float(abs(source[4] - b[j, 4])))
        if min_iou < .9 or max_score > .25:
            raise SystemExit(f"{image}: khác vượt ngưỡng: IoU {min_iou:.3f}, score {max_score:.4f}")
        print(f"{image.name}: {a.shape[0]} detections, min IoU {min_iou:.3f}, max score error {max_score:.4f}")
    else:
        print(f"{image.name}: hai model đều không phát hiện")
