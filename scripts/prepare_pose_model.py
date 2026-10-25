"""Download and verify the official, pre-exported RTMO-s ONNX SDK (no V1 changes)."""
from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path
import zipfile

import httpx


ROOT = Path(__file__).resolve().parents[1]
URL = "https://download.openmmlab.com/mmpose/v1/projects/rtmo/onnx_sdk/rtmo-s_8xb32-600e_body7-640x640-dac2bf74_20231211.zip"
ARCHIVE_SHA256 = "3da7ad88b209f9da8be87ba5c325610639af04de3b5c8a96649b98cd9e2848a2"
MODEL_SHA256 = "d0703d40d19f3921da51ae725402d5fdae4d2478c7442072d3101bd396f370d8"


def install(archive: bytes, directory: Path) -> dict:
    if hashlib.sha256(archive).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("RTMO SDK archive checksum mismatch")
    with zipfile.ZipFile(io.BytesIO(archive)) as sdk:
        model = sdk.read("end2end.onnx")
        if hashlib.sha256(model).hexdigest() != MODEL_SHA256:
            raise ValueError("RTMO ONNX checksum mismatch")
        metadata = {name: json.loads(sdk.read(name)) for name in ("detail.json", "pipeline.json", "deploy.json")}
    directory.mkdir(parents=True, exist_ok=True)
    files = {"rtmo-s.onnx": model, **{f"rtmo-s.{name}": json.dumps(data, indent=2).encode() for name, data in metadata.items()}}
    for name, content in files.items():
        path = directory / name
        if path.exists() and path.read_bytes() != content:
            raise ValueError(f"Refusing to replace a different file: {name}")
    for name, content in files.items():
        path = directory / name
        if not path.exists():
            temporary = path.with_suffix(path.suffix + ".partial")
            temporary.write_bytes(content)
            temporary.replace(path)
    return metadata["detail.json"]


def main() -> None:
    response = httpx.get(URL, follow_redirects=True, timeout=60)
    response.raise_for_status()
    detail = install(response.content, ROOT / "models/weights")
    manifest = {
        "model": "RTMO-s", "status": "experimental_v2_disabled_by_default", "source_url": URL,
        "archive_sha256": ARCHIVE_SHA256, "file": "models/weights/rtmo-s.onnx", "sha256": MODEL_SHA256,
        "source_checkpoint": "rtmo-s_8xb32-600e_body7-640x640-dac2bf74_20231211.pth",
        "license": "Apache-2.0 (MMPose repository); training datasets have separate terms",
        "license_url": "https://github.com/open-mmlab/mmpose/blob/v1.3.2/LICENSE",
        "export": detail, "artifact_kind": "upstream_preexported", "validation_record": "models/pose-validation.json",
        "input": {"name": "input", "shape": [1, 3, 640, 640], "dtype": "float32", "color": "BGR", "range": [0, 255]},
        "outputs": {"dets": [1, "N", 5], "keypoints": [1, "N", 17, 3]},
        "runtime": "onnxruntime-directml==1.24.4", "alerts_enabled": False,
    }
    (ROOT / "models/pose-manifest.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print("RTMO-s SDK verified and prepared; V1 unchanged; V2 alerts disabled.")


if __name__ == "__main__":
    main()
