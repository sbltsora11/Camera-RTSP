from datetime import datetime, timezone

import numpy as np
import pytest

from camera_guard.domain.types import PersonPose
from scripts.benchmark_pose import iou, latency, parity


def pose(box, x=10):
    return PersonPose(box, .9, np.full((17, 2), x, dtype=float), np.ones(17), 1, 0, datetime.now(timezone.utc))


def test_parity_matches_each_person_once_and_reports_unmatched():
    gpu = [pose((0, 0, 10, 10), 11), pose((20, 20, 30, 30)), pose((40, 40, 50, 50))]
    cpu = [pose((20, 20, 30, 30)), pose((0, 0, 10, 10))]
    result = parity(gpu, cpu)
    assert result["matches"] == 2
    assert result["unmatched_gpu"] == 1 and result["unmatched_cpu"] == 0
    assert result["min_bbox_iou"] == 1
    assert max(result["keypoint_errors_px"]) == pytest.approx(2**.5)
    assert parity([], cpu)["unmatched_cpu"] == 2
    assert iou((0, 0, 1, 1), (2, 2, 3, 3)) == 0


def test_latency_uses_actual_elapsed_inference_time():
    result = latency([.01, .03])
    assert result["frames"] == 2
    assert result["fps"] == pytest.approx(50)
    assert result["p50_ms"] == pytest.approx(20)
