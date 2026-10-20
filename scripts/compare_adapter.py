"""Check our ONNX person adapter against Ultralytics on local images."""
from __future__ import annotations

import argparse
from pathlib import Path

import cv2
from ultralytics import YOLO

from camera_guard.inference.person import PersonDetector

parser = argparse.ArgumentParser()
parser.add_argument("variant", choices=("yolo26s", "yolo26n"))
parser.add_argument("images", nargs="+", type=Path)
args = parser.parse_args()
model_path = Path(__file__).resolve().parents[1] / "models" / "weights" / f"{args.variant}.onnx"
reference = YOLO(str(model_path))
adapter = PersonDetector(model_path, model_path)
for path in args.images:
    image = cv2.imread(str(path))
    if image is None:
        raise SystemExit(f"Không mở được {path}")
    ours = adapter.detect(image, .25)
    result = reference.predict(source=str(path), imgsz=640, conf=.25, verbose=False, device="cpu")[0]
    expected = [box for box in result.boxes if int(box.cls[0]) == 0]
    if len(ours) != len(expected):
        raise SystemExit(f"{path}: số người khác {len(ours)} / {len(expected)}")
    remaining = list(ours)
    max_error = 0.
    for box in expected:
        xyxy = box.xyxy[0].cpu().numpy()
        match = min(remaining, key=lambda item: max(abs(a-b) for a,b in zip((item.x1,item.y1,item.x2,item.y2),xyxy)))
        remaining.remove(match)
        max_error = max(max_error, max(abs(a-b) for a,b in zip((match.x1,match.y1,match.x2,match.y2),xyxy)))
    if max_error > 3:
        raise SystemExit(f"{path}: lỗi tọa độ {max_error:.2f}px")
    print(f"{path.name}: {len(ours)} người, lỗi tọa độ tối đa {max_error:.2f}px")
