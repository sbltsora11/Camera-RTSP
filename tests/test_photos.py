from dataclasses import replace
from datetime import datetime, timezone

import cv2
import numpy as np
import pytest

from camera_guard.domain.types import Detection, PersonPose
from camera_guard.storage.photos import draw_poses, render_photo


def pose():
    points = np.full((17, 2), [50., 20.])
    points[[5, 6, 7, 9, 11, 12]] = [[30, 40], [70, 40], [20, 60], [10, 80], [35, 80], [65, 80]]
    return PersonPose((5, 5, 95, 95), .9, points, np.full(17, .9), 1, 0., datetime.now(timezone.utc))


def test_skeleton_draws_joints_and_limbs_for_each_person_without_changing_source():
    image = np.zeros((100, 200, 3), np.uint8)
    first = pose()
    second = replace(first, bbox=(105, 5, 195, 95), keypoints=first.keypoints + [100, 0])
    result = draw_poses(image, [first, second])
    for x in [0, 100]:
        assert result[40, x + 30].any()  # Shoulder.
        assert result[50, x + 25].any()  # Shoulder to elbow.
        assert not result[95, x + 50].any()
    assert not image.any()


def test_demo_person_box_does_not_require_reliable_joints():
    image = np.zeros((100, 100, 3), np.uint8)
    person = replace(pose(), keypoint_scores=np.zeros(17))
    assert not draw_poses(image, [person]).any()
    annotated = draw_poses(image, [person], person_boxes=True)
    assert tuple(annotated[70, 95]) == (39, 139, 51)
    assert not image.any()


@pytest.mark.parametrize("point,score", [([30, 40], .1), ([-1, 40], .9), ([100, 40], .9),
                                         ([30, float("nan")], .9), ([30, 40], float("nan")), ([30, 40], 1.1)])
def test_unreliable_joint_is_not_drawn_or_connected(point, score):
    person = pose()
    person.keypoints[5] = point
    person.keypoint_scores[5] = score
    result = draw_poses(np.zeros((100, 100, 3), np.uint8), [person])
    assert not result[40, 30].any()
    assert not result[50, 25].any()
    assert result[60, 20].any()


@pytest.mark.parametrize("changes", [{"keypoints": np.zeros((2, 2))}, {"keypoint_scores": np.zeros(2)},
                                     {"detection_score": .1}, {"detection_score": float("nan")}])
def test_invalid_or_low_confidence_pose_is_ignored(changes):
    image = np.zeros((100, 100, 3), np.uint8)
    assert not draw_poses(image, [replace(pose(), **changes)]).any()


def test_event_jpeg_keeps_detection_box_and_adds_optional_skeleton():
    image = np.zeros((100, 100, 3), np.uint8)
    detection = Detection(5, 5, 95, 95, .9)
    plain = cv2.imdecode(np.frombuffer(render_photo(image, [detection]), np.uint8), cv2.IMREAD_COLOR)
    annotated = cv2.imdecode(np.frombuffer(render_photo(image, [detection], poses=[pose()]), np.uint8), cv2.IMREAD_COLOR)
    assert annotated[5, 50].max() > 50
    assert annotated[40, 30].max() > 100
    assert plain[40, 30].max() < 10
    assert not image.any()


@pytest.mark.parametrize("state,color", [("SUSPECTED", (0, 180, 255)),
                                         ("CONFIRMED", (60, 60, 235)),
                                         ("RECOVERING", (0, 180, 255))])
def test_fall_box_uses_track_state_without_changing_source(state, color):
    image = np.zeros((100, 100, 3), np.uint8)
    person = pose()
    track = {"bbox": list(person.bbox), "state": state, "quality": "VALID"}
    annotated = draw_poses(image, [person], tracks=[track])
    assert tuple(annotated[70, 95]) == color
    assert not image.any()


@pytest.mark.parametrize("changes", [{"state": "NORMAL"}, {"state": "UNKNOWN"},
                                     {"quality": "UNKNOWN"}, {"bbox": [0, 0, 90, 90]}])
def test_unknown_normal_or_unmatched_track_never_draws_fall_box(changes):
    image = np.zeros((100, 100, 3), np.uint8)
    person = pose()
    track = {"bbox": list(person.bbox), "state": "CONFIRMED", "quality": "VALID"} | changes
    assert np.array_equal(draw_poses(image, [person], tracks=[track]), draw_poses(image, [person]))


def test_fall_event_photo_preserves_red_box_over_person_detection_box():
    person = pose()
    track = {"bbox": list(person.bbox), "state": "CONFIRMED", "quality": "VALID"}
    content = render_photo(np.zeros((100, 100, 3), np.uint8), [Detection(*person.bbox, .9)],
                           poses=[person], tracks=[track])
    image = cv2.imdecode(np.frombuffer(content, np.uint8), cv2.IMREAD_COLOR)
    assert int(image[70, 95, 2]) > int(image[70, 95, 1]) + 50
