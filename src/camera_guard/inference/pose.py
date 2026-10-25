from __future__ import annotations

import math
import hashlib
import threading
from datetime import timezone
from pathlib import Path

import cv2
import numpy as np

from camera_guard.domain.types import FramePacket, PersonPose


COCO_KEYPOINTS = (
    "nose", "left_eye", "right_eye", "left_ear", "right_ear",
    "left_shoulder", "right_shoulder", "left_elbow", "right_elbow",
    "left_wrist", "right_wrist", "left_hip", "right_hip",
    "left_knee", "right_knee", "left_ankle", "right_ankle",
)


class PoseDetector:
    """RTMO-s SDK ONNX, full-image BGR input and original-image coordinates."""

    def __init__(self, path: Path, gpu: bool = True, profile_prefix: Path | None = None):
        import onnxruntime as ort

        if not path.is_file():
            raise FileNotFoundError(path)
        self.path_hash = hashlib.sha256(path.read_bytes()).hexdigest()
        provider = "DmlExecutionProvider" if gpu else "CPUExecutionProvider"
        if provider not in ort.get_available_providers():
            raise RuntimeError(f"Pose provider unavailable: {provider}")
        options = ort.SessionOptions()
        options.execution_mode = ort.ExecutionMode.ORT_SEQUENTIAL
        options.enable_mem_pattern = False
        options.add_free_dimension_override_by_name("batch", 1)
        if profile_prefix is not None:
            profile_prefix.parent.mkdir(parents=True, exist_ok=True)
            options.enable_profiling = True
            options.profile_file_prefix = str(profile_prefix)
        self.session = ort.InferenceSession(str(path), sess_options=options,
                                           providers=[provider, "CPUExecutionProvider"] if gpu else [provider])
        if self.session.get_providers()[0] != provider:
            raise RuntimeError("Pose session did not use the requested provider")
        self.session.disable_fallback()
        inputs = self.session.get_inputs()
        if len(inputs) != 1 or inputs[0].type != "tensor(float)" or inputs[0].shape not in ([1, 3, 480, 480], [1, 3, 640, 640]):
            raise ValueError("Expected RTMO-s float32 input [1,3,S,S], S=480 or 640")
        self.size = inputs[0].shape[2]
        if [output.name for output in self.session.get_outputs()] != ["dets", "keypoints"]:
            raise ValueError("Expected RTMO-s dets/keypoints outputs")
        self.input_name = inputs[0].name
        self.backend = "DirectML" if gpu else "CPU"
        self.lock = threading.Lock()

    def estimate(self, frame: FramePacket, confidence: float = .5) -> list[PersonPose]:
        image = frame.image
        if not math.isfinite(confidence) or not 0 <= confidence <= 1:
            raise ValueError("Pose confidence must be between 0 and 1")
        if not isinstance(image, np.ndarray) or image.dtype != np.uint8 or image.ndim != 3 or image.shape[2] != 3 or not image.size:
            raise ValueError("Pose input must be a nonempty uint8 BGR image")
        if frame.captured_at.utcoffset() is None or not math.isfinite(frame.received_mono):
            raise ValueError("Pose frame needs a timezone-aware timestamp and finite sample time")
        height, width = image.shape[:2]
        scale = min(self.size / width, self.size / height)
        left, top = (self.size - width * scale) / 2, (self.size - height * scale) / 2
        # Match MMPose BottomupResize: centered affine, BGR 0..255, no RGB/255 conversion.
        matrix = np.array([[scale, 0, left], [0, scale, top]], dtype=np.float32)
        padded = cv2.warpAffine(image, matrix, (self.size, self.size), borderValue=(114, 114, 114))
        tensor = np.ascontiguousarray(padded.transpose(2, 0, 1)[None], dtype=np.float32)
        with self.lock:
            dets, points = self.session.run(["dets", "keypoints"], {self.input_name: tensor})
        if dets.ndim != 3 or dets.shape[0] != 1 or dets.shape[2] != 5 or points.shape != (1, dets.shape[1], 17, 3):
            raise ValueError("Invalid RTMO-s output shapes")
        poses = []
        for detection, keypoints in zip(dets[0], points[0]):
            if not np.isfinite(detection).all() or not np.isfinite(keypoints).all():
                continue
            score = float(detection[4])
            if score <= 0 or score < confidence or score > 1 or np.any((keypoints[:, 2] < 0) | (keypoints[:, 2] > 1)):
                continue
            box = (detection[:4].astype(np.float64) - [left, top, left, top]) / scale
            box = np.clip(box, [0, 0, 0, 0], [width, height, width, height])
            if box[2] <= box[0] or box[3] <= box[1]:
                continue
            xy = (keypoints[:, :2].astype(np.float64) - [left, top]) / scale
            # Keep out-of-frame keypoints for the M2 quality mask; never fabricate coordinates.
            poses.append(PersonPose(tuple(float(v) for v in box), score, xy, keypoints[:, 2].copy(),
                                    frame.sequence, frame.received_mono, frame.captured_at.astimezone(timezone.utc)))
        return poses
