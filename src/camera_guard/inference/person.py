from __future__ import annotations

from pathlib import Path
import cv2
import numpy as np

from camera_guard.domain.types import Detection


class PersonDetector:
    def __init__(self, primary: Path, fallback: Path, size: int = 640):
        import onnxruntime as ort
        self.ort = ort
        self.size = size
        self.fallback_path = fallback
        self.primary_path = primary
        self.backend = "unavailable"
        try:
            self.session = self._session(primary, gpu=True)
        except Exception:
            if not fallback.exists():
                raise
            self.session = self._session(fallback, gpu=False)

    def _session(self, path: Path, gpu: bool):
        if not path.exists():
            if gpu and self.fallback_path.exists():
                return self._session(self.fallback_path, False)
            raise FileNotFoundError(f"Thiếu model: {path}")
        options = self.ort.SessionOptions()
        options.execution_mode = self.ort.ExecutionMode.ORT_SEQUENTIAL
        options.enable_mem_pattern = False
        if gpu and "DmlExecutionProvider" not in self.ort.get_available_providers() and self.fallback_path.exists():
            return self._session(self.fallback_path, gpu=False)
        providers = ["DmlExecutionProvider", "CPUExecutionProvider"] if gpu else ["CPUExecutionProvider"]
        session = self.ort.InferenceSession(str(path), sess_options=options, providers=providers)
        self.backend = "DirectML" if "DmlExecutionProvider" in session.get_providers() else "CPU"
        return session

    def detect(self, image: np.ndarray, confidence: float) -> list[Detection]:
        height, width = image.shape[:2]
        scale = min(self.size / width, self.size / height)
        new_w, new_h = max(1, round(width * scale)), max(1, round(height * scale))
        resized = cv2.resize(image, (new_w, new_h))
        canvas = np.full((self.size, self.size, 3), 114, dtype=np.uint8)
        left, top = (self.size - new_w) // 2, (self.size - new_h) // 2
        canvas[top:top + new_h, left:left + new_w] = resized
        tensor = np.ascontiguousarray(canvas[:, :, ::-1].transpose(2, 0, 1)[None], dtype=np.float32) / 255
        try:
            output = self.session.run(None, {self.session.get_inputs()[0].name: tensor})[0]
        except Exception:
            if self.backend == "DirectML":
                self.session = self._session(self.fallback_path, gpu=False)
                output = self.session.run(None, {self.session.get_inputs()[0].name: tensor})[0]
            else:
                raise
        if output.shape != (1, 300, 6):
            raise ValueError(f"Schema đầu ra ONNX không đúng: {output.shape}")
        found = []
        for row in output[0]:
            if not np.isfinite(row).all():
                continue
            x1, y1, x2, y2, score, klass = row
            if int(klass) != 0 or float(score) < confidence:
                continue
            detection = Detection(max(0, min(width, (float(x1) - left) / scale)), max(0, min(height, (float(y1) - top) / scale)), max(0, min(width, (float(x2) - left) / scale)), max(0, min(height, (float(y2) - top) / scale)), float(score))
            if detection.x2 > detection.x1 and detection.y2 > detection.y1:
                found.append(detection)
        return found
