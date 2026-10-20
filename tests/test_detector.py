import sys
from pathlib import Path
from types import SimpleNamespace

from camera_guard.inference.person import PersonDetector
import numpy as np
import pytest


def test_cpu_fallback_when_directml_session_fails(tmp_path: Path, monkeypatch):
    primary = tmp_path / "primary.onnx"
    fallback = tmp_path / "fallback.onnx"
    primary.write_bytes(b"model")
    fallback.write_bytes(b"model")

    class FakeSession:
        def __init__(self, path, sess_options, providers):
            if "DmlExecutionProvider" in providers:
                raise RuntimeError("GPU unavailable")
            self.path = path

        def get_providers(self):
            return ["CPUExecutionProvider"]

    fake_ort = SimpleNamespace(
        SessionOptions=lambda: SimpleNamespace(execution_mode=None, enable_mem_pattern=True),
        ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL=0),
        get_available_providers=lambda: ["DmlExecutionProvider", "CPUExecutionProvider"],
        InferenceSession=FakeSession,
    )
    monkeypatch.setitem(sys.modules, "onnxruntime", fake_ort)
    detector = PersonDetector(primary, fallback)
    assert detector.backend == "CPU"
    assert detector.session.path == str(fallback)


@pytest.mark.parametrize("shape", [(2160, 1), (1, 3840)])
def test_thin_roi_does_not_resize_to_zero(shape):
    detector = PersonDetector.__new__(PersonDetector)
    detector.size = 640
    detector.session = SimpleNamespace(
        get_inputs=lambda: [SimpleNamespace(name="images")],
        run=lambda *_: [np.zeros((1, 300, 6), dtype=np.float32)],
    )
    assert detector.detect(np.zeros((*shape, 3), dtype=np.uint8), .5) == []
