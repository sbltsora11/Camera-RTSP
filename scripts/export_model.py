"""Export both YOLO26 variants in an isolated export environment.

Run after installing `pip install -e .[export]` in a separate venv.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

import onnx
from ultralytics import YOLO
import ultralytics

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "models" / "weights"
OUTPUT.mkdir(parents=True, exist_ok=True)
manifest = {"ultralytics": ultralytics.__version__, "format": "onnx", "imgsz": 640, "dynamic": False, "opset": 17, "nms": False, "models": {}}
for variant in ("yolo26s", "yolo26n"):
    source_path = OUTPUT / f"{variant}.pt"
    source = YOLO(str(source_path))
    exported = Path(source.export(format="onnx", imgsz=640, dynamic=False, opset=17, nms=False))
    target = OUTPUT / f"{variant}.onnx"
    if exported.resolve() != target.resolve():
        target.write_bytes(exported.read_bytes())
    model = onnx.load(str(target))
    shape = [dim.dim_value for dim in model.graph.output[0].type.tensor_type.shape.dim]
    if shape != [1, 300, 6]:
        raise RuntimeError(f"Output schema không đúng cho {variant}: {shape}")
    manifest["models"][variant] = {"file": target.relative_to(ROOT).as_posix(), "sha256": hashlib.sha256(target.read_bytes()).hexdigest(), "checkpoint_sha256": hashlib.sha256(source_path.read_bytes()).hexdigest(), "output": shape}
(ROOT / "models" / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print("Đã export. Kiểm tra schema và đối chiếu kết quả trước khi vận hành.")
