from scripts.compare_pose_source import meets_parity
from scripts.export_pose_model import configure_size
from types import SimpleNamespace
import pytest


def test_source_parity_rejects_missing_people_and_coordinate_drift():
    row = {"unmatched_gpu": 0, "unmatched_cpu": 0, "min_bbox_iou": .999,
           "max_detection_score_error": .0001, "keypoint_errors_px": [.001, .01]}
    assert meets_parity([row])
    assert not meets_parity([])
    assert not meets_parity([row | {"unmatched_cpu": 1}])
    assert not meets_parity([row | {"min_bbox_iou": .9}])
    assert not meets_parity([row | {"max_detection_score_error": .1}])
    assert not meets_parity([row | {"keypoint_errors_px": [.11]}])


def test_export_size_updates_model_priors_and_image_pipeline_together():
    config = SimpleNamespace(model={"test_cfg": {"input_size": (640, 640)}},
                             test_dataloader={"dataset": {"pipeline": [{"type": "LoadImage"}, {"type": "BottomupResize", "input_size": (640, 640)}]}})
    configure_size(config, 480)
    assert config.model["test_cfg"]["input_size"] == (480, 480)
    assert config.test_dataloader["dataset"]["pipeline"][1]["input_size"] == (480, 480)
    with pytest.raises(ValueError):
        configure_size(config, 481)
