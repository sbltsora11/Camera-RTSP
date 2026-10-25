from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace
import hashlib
import io
import json
import sys
import threading
import time
import zipfile

import numpy as np
import pytest

from camera_guard.domain.types import FramePacket
from camera_guard.inference.pose import COCO_KEYPOINTS, PoseDetector
from scripts import prepare_pose_model


def detector_for(dets, keypoints):
    detector = PoseDetector.__new__(PoseDetector)
    detector.input_name = "input"
    detector.size = 640
    detector.lock = threading.Lock()
    detector.session = SimpleNamespace(run=lambda *_: [dets, keypoints])
    return detector


def packet(image=None):
    return FramePacket("c6n", 17, datetime(2026, 10, 22, 12, tzinfo=timezone(timedelta(hours=7))),
                       42.5, np.full((640, 1280, 3), [10, 20, 30], dtype=np.uint8) if image is None else image)


def test_affine_bgr_and_coordinate_mapping_preserve_metadata():
    dets = np.array([[[64, 224, 320, 480, .8]]], dtype=np.float32)
    points = np.full((1, 1, 17, 3), [128, 256, .9], dtype=np.float32)
    detector = detector_for(dets, points)

    def inference(names, feeds):
        assert names == ["dets", "keypoints"]
        tensor = feeds["input"]
        assert tensor.dtype == np.float32 and tensor.flags.c_contiguous
        assert tensor.shape == (1, 3, 640, 640)
        np.testing.assert_array_equal(tensor[0, :, 200, 200], [10, 20, 30])
        np.testing.assert_array_equal(tensor[0, :, 0, 0], [114, 114, 114])
        return dets, points

    detector.session.run = inference
    pose, = detector.estimate(packet())
    assert pose.bbox == pytest.approx((128, 128, 640, 640))
    np.testing.assert_allclose(pose.keypoints, np.full((17, 2), [256, 192]))
    assert pose.detection_score == pytest.approx(.8)
    assert pose.keypoint_scores[0] == pytest.approx(.9)
    assert pose.frame_id == 17 and pose.sample_time == 42.5
    assert pose.captured_at_utc == datetime(2026, 10, 22, 5, tzinfo=timezone.utc)
    assert COCO_KEYPOINTS[5:7] == ("left_shoulder", "right_shoulder")


def test_multiple_people_and_invalid_rows_are_not_fabricated():
    dets = np.array([[[1, 1, 300, 300, .8], [10, 10, 200, 200, .7], [0, 0, 0, 0, 0], [1, 1, 300, 300, .9]]], dtype=np.float32)
    points = np.full((1, 4, 17, 3), [100, 200, .6], dtype=np.float32)
    points[0, 0, 0, :2] = [-10, 800]
    points[0, 3, 0, 0] = np.nan
    poses = detector_for(dets, points).estimate(packet(np.zeros((640, 640, 3), dtype=np.uint8)))
    assert len(poses) == 2
    np.testing.assert_array_equal(poses[0].keypoints[0], [-10, 800])
    empty = detector_for(np.empty((1, 0, 5)), np.empty((1, 0, 17, 3)))
    assert empty.estimate(packet()) == []


@pytest.mark.parametrize("image", [np.zeros((0, 1, 3), dtype=np.uint8), np.zeros((2, 2), dtype=np.uint8), np.zeros((2, 2, 3), dtype=np.float32)])
def test_invalid_images_fail_before_inference(image):
    with pytest.raises(ValueError):
        detector_for(None, None).estimate(packet(image))


def test_wrong_output_schema_and_confidence_fail():
    detector = detector_for(np.zeros((1, 1, 6)), np.zeros((1, 1, 17, 3)))
    with pytest.raises(ValueError, match="shapes"):
        detector.estimate(packet())
    for confidence in (-1, 2, float("nan")):
        with pytest.raises(ValueError, match="confidence"):
            detector.estimate(packet(), confidence)


def test_gpu_failure_propagates_instead_of_fabricating_pose():
    detector = detector_for(None, None)
    def failed(*_):
        raise RuntimeError("GPU device removed")
    detector.session.run = failed
    with pytest.raises(RuntimeError, match="GPU device removed"):
        detector.estimate(packet())


def test_directml_run_is_serialized_across_threads():
    detector = detector_for(None, None)
    active, maximum = 0, 0
    def inference(*_):
        nonlocal active, maximum
        active += 1
        maximum = max(maximum, active)
        time.sleep(.02)
        active -= 1
        return np.empty((1, 0, 5)), np.empty((1, 0, 17, 3))
    detector.session.run = inference
    threads = [threading.Thread(target=detector.estimate, args=(packet(),)) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=2)
        assert not thread.is_alive()
    assert maximum == 1


def test_directml_session_options_and_no_silent_cpu_fallback(tmp_path, monkeypatch):
    model = tmp_path / "pose.onnx"
    model.write_bytes(b"model")
    options = SimpleNamespace(add_free_dimension_override_by_name=lambda *args: None)
    provider = ["DmlExecutionProvider"]
    session = SimpleNamespace(get_providers=lambda: provider, disable_fallback=lambda: None,
                              get_inputs=lambda: [SimpleNamespace(name="input", type="tensor(float)", shape=[1, 3, 640, 640])],
                              get_outputs=lambda: [SimpleNamespace(name=n) for n in ("dets", "keypoints")])
    fake = SimpleNamespace(SessionOptions=lambda: options, ExecutionMode=SimpleNamespace(ORT_SEQUENTIAL=1),
                           get_available_providers=lambda: ["DmlExecutionProvider", "CPUExecutionProvider"],
                           InferenceSession=lambda *args, **kwargs: session)
    monkeypatch.setitem(sys.modules, "onnxruntime", fake)
    assert PoseDetector(model).backend == "DirectML"
    assert options.execution_mode == 1 and options.enable_mem_pattern is False
    provider[:] = ["CPUExecutionProvider"]
    with pytest.raises(RuntimeError, match="requested"):
        PoseDetector(model)
    fake.get_available_providers = lambda: ["CPUExecutionProvider"]
    with pytest.raises(RuntimeError, match="unavailable"):
        PoseDetector(model)


def test_download_checksums_and_existing_model_protection(tmp_path, monkeypatch):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as sdk:
        sdk.writestr("end2end.onnx", b"fixture")
        for name in ("detail.json", "pipeline.json", "deploy.json"):
            sdk.writestr(name, json.dumps({"version": "fixture"}))
    content = archive.getvalue()
    with pytest.raises(ValueError, match="archive checksum"):
        prepare_pose_model.install(content, tmp_path / "models")
    assert not (tmp_path / "models").exists()
    monkeypatch.setattr(prepare_pose_model, "ARCHIVE_SHA256", hashlib.sha256(content).hexdigest())
    monkeypatch.setattr(prepare_pose_model, "MODEL_SHA256", hashlib.sha256(b"fixture").hexdigest())
    directory = tmp_path / "models"
    prepare_pose_model.install(content, directory)
    prepare_pose_model.install(content, directory)
    assert (directory / "rtmo-s.onnx").read_bytes() == b"fixture"
    (directory / "rtmo-s.onnx").write_bytes(b"other model")
    with pytest.raises(ValueError, match="Refusing"):
        prepare_pose_model.install(content, directory)
    assert (directory / "rtmo-s.onnx").read_bytes() == b"other model"
