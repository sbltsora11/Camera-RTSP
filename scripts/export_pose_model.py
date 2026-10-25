"""Export RTMO-s in .venv-rtmo-export; preserve the upstream ONNX and V1 files."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path


CHECKPOINT_SHA256 = "dac2bf749bbfb51e69ca577ca0327dff4433e3be9a56b782f0b7ef94fb45247e"


def configure_size(config, size: int):
    if size not in (480, 640):
        raise ValueError("RTMO export size must be 480 or 640")
    config.model["test_cfg"]["input_size"] = (size, size)
    for transform in config.test_dataloader["dataset"]["pipeline"]:
        if transform["type"] == "BottomupResize":
            transform["input_size"] = (size, size)
    return config


def export(image: Path, output: Path, deploy_config: Path, size: int = 640) -> dict:
    import mmpose
    import mmdeploy
    import onnx
    import onnxruntime as ort
    import torch
    from mmengine import Config
    from mmdeploy.apis import torch2onnx

    checkpoint = Path("models/weights/rtmo-s.pth")
    if not image.is_file() or not deploy_config.is_file():
        raise ValueError("Existing image and deployment config are required")
    with checkpoint.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != CHECKPOINT_SHA256:
            raise ValueError("RTMO checkpoint checksum mismatch")
    model_config = Path(mmpose.__file__).parent / ".mim/configs/body_2d_keypoint/rtmo/body7/rtmo-s_8xb32-600e_body7-640x640.py"
    model = configure_size(Config.fromfile(str(model_config)), size)
    deploy = Config.fromfile(str(deploy_config))
    # Static batch=1 avoids MMDeploy 1.3.1/PyTorch 2.1 dynamic NMS index type errors.
    deploy.onnx_config.dynamic_axes = {}
    deploy.onnx_config.input_shape = [size, size]
    deploy.onnx_config.optimize = False
    output.mkdir(parents=True, exist_ok=False)
    deploy.dump(str(output / "deployment.py"))
    model.dump(str(output / "model.py"))
    torch2onnx(str(image.resolve()), str(output.resolve()), "rtmo-s-local.onnx", deploy,
               model, str(checkpoint.resolve()), device="cpu")
    target = output / "rtmo-s-local.onnx"
    onnx.checker.check_model(onnx.load(str(target)), full_check=True)
    session = ort.InferenceSession(str(target), providers=["CPUExecutionProvider"])
    if session.get_inputs()[0].shape != [1, 3, size, size]:
        raise ValueError("Unexpected local ONNX input shape")
    with target.open("rb") as stream:
        checksum = hashlib.file_digest(stream, "sha256").hexdigest()
    manifest = {"file": str(target), "sha256": checksum, "checkpoint_sha256": CHECKPOINT_SHA256,
                "torch": torch.__version__, "mmpose": mmpose.__version__, "mmdeploy": mmdeploy.__version__,
                "input_shape": [1, 3, size, size], "opset": 11, "optimize": False,
                "checker": "passed_full_check", "parity": "not_yet_checked"}
    (output / "export.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("image", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--size", type=int, choices=(480, 640), default=640)
    parser.add_argument("--deploy-config", type=Path, default=Path("data/m1-source/mmdeploy/configs/mmpose/pose-detection_rtmo_onnxruntime_dynamic.py"))
    args = parser.parse_args()
    print(json.dumps(export(args.image, args.output, args.deploy_config, args.size)), flush=True)


if __name__ == "__main__":
    main()
