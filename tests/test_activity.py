from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace

import numpy as np
import pytest

from camera_guard.domain.types import PersonPose, FramePacket
from camera_guard.rules.activity import ActivityRules
from camera_guard.rules.pose_quality import assess_pose
from camera_guard.rules.v2 import V2Pipeline, distinct_poses
from camera_guard.inference.tracking import PoseTracker


def pose(t, lying=False, x=0, score=.95):
    points = np.full((17, 2), [90. + x, 110.])
    points[[5, 6]] = [[70 + x, 130], [74 + x, 130]] if lying else [[80 + x, 70], [90 + x, 70]]
    points[[11, 12]] = [[120 + x, 140], [124 + x, 140]] if lying else [[80 + x, 105], [90 + x, 105]]
    box = (50 + x, 100, 180 + x, 165) if lying else (50 + x, 40, 100 + x, 160)
    return PersonPose(box, score, points, np.full(17, .9), round(t * 100), t, datetime.now(timezone.utc))


def observe(rules, t, lying=False, reference="c6n:1"):
    return rules.update(reference, pose(t, lying), 640, 360)


def fall(rules):
    rows = [observe(rules, t, t >= .4) for t in [0., .2, .4, .6, .8, 1.]]
    assert sum("suspected_fall" in r["events"] for r in rows) == 1
    return rows


@pytest.mark.parametrize("hip_step,angles,expected", [
    (9, [60, 68, 79, 89, 84], ["suspected_fall"]),
    (9, [42, 53, 68, 83], ["suspected_fall"]),
    (0, [60, 68, 79, 89, 84], []),
    (9, [84, 84, 84, 84, 84], []),
    (9, [60, 60, 60, 60, 84], []),
])
def test_rapid_collapse_needs_descent_rotation_and_sustained_horizontal_pose(hip_step, angles, expected):
    rules = ActivityRules()
    events = []
    for i, angle in enumerate(angles):
        p = pose(i / 15)
        hips = np.array([150 + 12 * i, 90 + hip_step * i])
        radians = np.radians(angle)
        shoulders = hips - 35 * np.array([np.sin(radians), np.cos(radians)])
        p.keypoints[:] += [12 * i, hip_step * i]
        p.keypoints[[5, 6]] = shoulders
        p.keypoints[[11, 12]] = hips
        p = replace(p, bbox=(70, 40, 250, 140))
        events.extend(rules.update("person", p, 640, 360)["events"])
    assert events == expected


@pytest.mark.parametrize("gap_end,eligible,expected", [
    (.55, True, ["suspected_fall"]),
    (.75, True, []),
    (.55, False, []),
])
def test_only_brief_low_confidence_on_same_eligible_track_preserves_fall_history(gap_end, eligible, expected):
    rules = ActivityRules()
    for t in [0., .2, .4]:
        observe(rules, t, lying=t == .4)
    uncertain = replace(pose(gap_end, lying=True), detection_score=.25)
    row = rules.update("c6n:1", uncertain, 640, 360, eligible=eligible)
    assert row["state"] == "UNKNOWN" and row["events"] == []
    if gap_end < .65:
        assert observe(rules, .65, lying=True)["events"] == []
    assert observe(rules, .8, lying=True)["events"] == expected


def test_fall_confirmation_boundary_is_stable_with_a_monotonic_clock_offset():
    rules = ActivityRules()
    for t in [0., .2, .4]:
        row = observe(rules, 10_000 + t, lying=t == .4)
    assert row["state"] == "SUSPECTED"
    assert observe(rules, 10_000.8, lying=True)["events"] == ["suspected_fall"]


def test_rest_sleep_sitting_and_slow_lying_never_alert():
    for lying in [False, True]:
        rules = ActivityRules(inactivity_seconds=10)
        assert all(not observe(rules, t / 5, lying)["events"] for t in range(1000))
    rules = ActivityRules()
    observe(rules, 0)
    # Slow transition outside the rapid descent window remains normal.
    assert not observe(rules, 2, True)["events"]
    assert not observe(rules, 2.5, True)["events"]


def test_fast_sitting_and_bending_without_hip_descent_do_not_alert():
    for movement in ["sit", "bend"]:
        rules = ActivityRules()
        observe(rules, 0.)
        for i in range(1, 21):
            p = pose(i / 5)
            if movement == "sit":
                p.keypoints[:, 1] += min(60, i * 20)
            else:
                p.keypoints[[5, 6]] = [[40, 70], [45, 70]]
            assert not rules.update("c6n:1", p, 640, 360)["events"]


def test_rapid_fall_can_confirm_before_complete_lying_pose_and_unknown_does_not_undo_event():
    rules = ActivityRules()
    observe(rules, 0.)
    observe(rules, .2)
    first = pose(.4)
    first.keypoints[:] = [90, 135]
    first.keypoints[[5, 6]] = [[60, 90], [65, 90]]
    first.keypoints[[11, 12]] = [[85, 135], [90, 135]]
    assert rules.update("c6n:1", first, 640, 360)["state"] == "SUSPECTED"
    second = pose(.6)
    second.keypoints[:] = [90, 160]
    second.keypoints[[5, 6]] = [[30, 115], [35, 115]]
    second.keypoints[[11, 12]] = [[85, 160], [90, 160]]
    assert rules.update("c6n:1", second, 640, 360)["events"] == ["suspected_fall"]
    rules.gap("c6n:1")
    assert rules.tracks["c6n:1"].state == "UNKNOWN"
    assert rules.tracks["c6n:1"].fall_reported


def test_fall_confirms_once_and_post_fall_inactivity_has_separate_timer():
    rules = ActivityRules(inactivity_seconds=10)
    fall(rules)
    rows = [observe(rules, t / 5, True) for t in range(6, 80)]
    assert not any("suspected_fall" in r["events"] for r in rows)
    events = [r for r in rows if "suspected_inactivity" in r["events"]]
    assert len(events) == 1
    assert events[0]["still_seconds"] >= 10


def test_unknown_gap_and_duplicate_do_not_accumulate_stillness_or_recover():
    rules = ActivityRules(inactivity_seconds=10)
    fall(rules)
    for t in range(6, 25):
        observe(rules, t / 5, True)
    state = rules.tracks["c6n:1"]
    assert state.still_seconds > 0
    missing = replace(pose(5., True), keypoint_scores=np.zeros(17))
    result = rules.update("c6n:1", missing, 640, 360)
    assert result["state"] == "UNKNOWN" and not result["events"]
    assert state.fall_reported and state.still_seconds == 0
    observe(rules, 20., True)
    assert state.still_seconds == 0
    assert not observe(rules, 19., True)["events"]
    assert state.last_seen == 20.
    assert not observe(rules, 20., True)["events"]


def test_recovery_then_new_fall_is_new_episode_and_tracks_are_isolated():
    rules = ActivityRules(cooldown_seconds=2)
    fall(rules)
    for t in range(6, 22):
        observe(rules, t / 5)
    assert not rules.tracks["c6n:1"].fall_reported
    rows = [observe(rules, t / 5, t >= 23) for t in range(22, 29)]
    assert sum("suspected_fall" in r["events"] for r in rows) == 1
    assert not observe(rules, 6., True, "c6n:2")["events"]


def test_quality_masks_outside_frame_and_missing_torso():
    p = pose(0.)
    assert assess_pose(p, 640, 360).status == "VALID"
    p.keypoints[0] = [-1, 10]
    quality = assess_pose(p, 640, 360)
    assert not quality.mask[0]
    p.keypoint_scores[11] = 0
    assert assess_pose(p, 640, 360).status == "PARTIAL"
    assert not ActivityRules().update("x", p, 640, 360)["events"]


def test_replay_uses_sample_timeline_and_prunes_old_tracks():
    first, second = ActivityRules(), ActivityRules()
    a, b = fall(first), fall(second)
    assert [(r["state"], r["events"]) for r in a] == [(r["state"], r["events"]) for r in b]
    first.finish_frame(set(), 10.)
    assert not first.tracks


def test_bytetrack_retains_two_people_and_low_score_observation_then_expires_identity():
    tracker = PoseTracker("c6n")
    tracker.update([pose(0.), pose(0., x=200)], 0., 0)
    tracker.update([pose(.2), pose(.2, x=200)], .2, 20)
    rows = tracker.update([pose(.4), pose(.4, x=200)], .4, 40)
    assert len(rows) == 2 and rows[0][0] != rows[1][0]
    references = [r[0] for r in rows]
    rows = tracker.update([pose(.6, score=.3), pose(.6, x=200)], .6, 60)
    assert [r[0] for r in rows] == references
    assert tracker.update([], .8, 80) == []
    assert tracker.update([], .8, 80) == []
    tracker.update([pose(3.)], 3., 300)
    tracker.update([pose(3.2)], 3.2, 320)
    rows = tracker.update([pose(3.4)], 3.4, 340)
    assert rows and rows[0][0] not in references


def test_tracker_keeps_identity_as_falling_persons_box_flattens():
    tracker = PoseTracker("c6n", fps=15)
    boxes = [(866, 176, 1183, 656), (845, 210, 1186, 658), (768, 251, 1190, 672),
             (753, 311, 1184, 660), (692, 380, 1170, 657), (626, 450, 1155, 671),
             (566, 451, 1109, 681), (546, 457, 1092, 667), (536, 404, 1091, 664)]
    references = []
    for index, box in enumerate(boxes):
        t = index / 15
        rows = tracker.update([replace(pose(t), bbox=box)], t, index)
        if index >= 2:
            assert len(rows) == 1
            references.append(rows[0][0])
    assert len(set(references)) == 1


def test_pipeline_resets_stream_and_scene_and_blocks_unverified_source():
    pipeline = V2Pipeline("c6n", {})
    image = np.zeros((360, 640, 3), np.uint8)
    for t in [0., .2, .4]:
        p = pose(t)
        rows = pipeline.update(FramePacket("c6n", p.frame_id, p.captured_at_utc, t, image, 1), [p], [])
    assert rows and rows[0]["state"] == "UNKNOWN"
    assert rows[0]["reason"] == "source_freshness_unverified" and not rows[0]["events"]
    epoch = pipeline.tracker.epoch
    p = pose(.6)
    pipeline.update(FramePacket("c6n", 60, p.captured_at_utc, .6, image, 2), [p], [])
    assert pipeline.tracker.epoch != epoch
    p = pose(.8)
    pipeline.update(FramePacket("c6n", 80, p.captured_at_utc, .8, np.full_like(image, 255), 2), [p], [])
    assert pipeline.reset_reason == "scene_change"


@pytest.mark.parametrize("kwargs", [{"max_gap": 0}, {"inactivity_seconds": float("nan")}])
def test_invalid_rule_durations(kwargs):
    with pytest.raises(ValueError):
        ActivityRules(**kwargs)


def test_duplicate_pose_is_removed_before_tracking_without_blocking_the_person():
    pipeline = V2Pipeline("c6n", {"source_freshness_waived": True})
    image = np.zeros((360, 640, 3), np.uint8)
    for t in [0., .2, .4, .6]:
        original = pose(t)
        duplicate = replace(original, bbox=(20, 30, 140, 180), detection_score=.6,
                            keypoints=original.keypoints + 1)
        rows = pipeline.update(FramePacket("c6n", original.frame_id, original.captured_at_utc, t, image), [duplicate, original], [])
    assert len(rows) == 1 and rows[0]["state"] == "NORMAL"
    assert rows[0]["reason"] == "ok"


def test_overlapping_boxes_with_different_torsos_remain_two_ambiguous_people():
    pipeline = V2Pipeline("c6n", {"source_freshness_waived": True})
    image = np.zeros((360, 640, 3), np.uint8)
    for t in [0., .2, .4, .6]:
        first = pose(t)
        second = replace(first, keypoints=first.keypoints + [20, 0])
        assert len(distinct_poses([first, second])) == 2
        rows = pipeline.update(FramePacket("c6n", first.frame_id, first.captured_at_utc, t, image), [first, second], [])
    assert len(rows) == 2
    assert all(r["state"] == "UNKNOWN" and r["reason"] == "overlapping_people" and not r["events"] for r in rows)


def test_missing_or_invalid_joints_do_not_merge_overlapping_detections():
    first = pose(0.)
    for second in [replace(first, keypoint_scores=np.zeros(17)), replace(first, keypoints=np.zeros((2, 2)))]:
        assert len(distinct_poses([first, second])) == 2


def test_sideways_collapse_confirms_without_downward_hip_motion():
    rules = ActivityRules()
    observe(rules, 0.)
    observe(rules, .2)
    events = []
    for t in [.4, .6, .8, 1., 1.2]:
        p = pose(t, lying=True)
        p.keypoints[:, 1] -= 35
        row = rules.update("c6n:1", p, 640, 360)
        assert row["hip_velocity"] == 0
        events += row["events"]
    assert events == ["suspected_fall"]


def test_bending_to_horizontal_with_stationary_hips_does_not_trigger_collapse():
    rules = ActivityRules()
    observe(rules, 0.)
    observe(rules, .2)
    for t in [.4, .6, .8, 1., 1.2]:
        p = pose(t, lying=True)
        p.keypoints[[11, 12]] = [[80, 105], [90, 105]]
        p.keypoints[[5, 6]] = [[35, 100], [40, 100]]
        assert not rules.update("c6n:1", p, 640, 360)["events"]


def test_frontal_collapse_uses_visible_knees_without_requiring_horizontal_torso():
    rules = ActivityRules()
    observe(rules, 0.)
    observe(rules, .2)
    events = []
    for t in [.4, .6, .8, 1., 1.2]:
        p = replace(pose(t), bbox=(60, 110, 180, 170))
        p.keypoints[[5, 6]] = [[85, 130], [90, 130]]
        p.keypoints[[11, 12]] = [[85, 145], [90, 145]]
        row = rules.update("c6n:1", p, 640, 360)
        assert row["angle"] == 0
        events += row["events"]
    assert events == ["suspected_fall"]


def test_fast_squat_with_shoulders_above_knees_is_not_a_frontal_fall():
    rules = ActivityRules()
    observe(rules, 0.)
    observe(rules, .2)
    for t in [.4, .6, .8, 1., 1.2]:
        p = replace(pose(t), bbox=(60, 110, 180, 170))
        p.keypoints[[5, 6]] = [[85, 120], [90, 120]]
        p.keypoints[[11, 12]] = [[85, 145], [90, 145]]
        p.keypoints[[13, 14]] = [[85, 155], [90, 155]]
        assert not rules.update("c6n:1", p, 640, 360)["events"]


def test_unreliable_knees_cannot_establish_a_frontal_floor_posture():
    rules = ActivityRules()
    observe(rules, 0.)
    observe(rules, .2)
    for t in [.4, .6, .8, 1., 1.2]:
        p = replace(pose(t), bbox=(60, 110, 180, 170))
        p.keypoints[[5, 6]] = [[85, 130], [90, 130]]
        p.keypoints[[11, 12]] = [[85, 145], [90, 145]]
        p.keypoint_scores[[13, 14]] = .1
        assert not rules.update("c6n:1", p, 640, 360)["events"]


def test_gradual_reclining_with_continuous_samples_is_not_a_collapse():
    rules = ActivityRules()
    upright, resting = pose(0.), pose(0., lying=True)
    for i in range(41):
        t = i / 5
        fraction = min(1., t / 4)
        p = replace(pose(t),
                    bbox=tuple(np.asarray(upright.bbox) * (1 - fraction) + np.asarray(resting.bbox) * fraction),
                    keypoints=upright.keypoints * (1 - fraction) + resting.keypoints * fraction)
        assert not rules.update("c6n:1", p, 640, 360)["events"]


@pytest.mark.parametrize("updated_now,box,observations,expected", [
    (True, (50, 40, 170, 160), 1, True),
    (False, (50, 40, 170, 160), 1, False),
    (True, (50, 40, 170, 160), 2, False),
    (True, (50, 40, 300, 160), 1, False),
])
def test_tracker_recovers_only_a_unique_confirmed_current_association(updated_now, box, observations, expected):
    from supervision import Detections
    tracker = PoseTracker("c6n")
    tracker.seen[1] = ("existing-person", .2)
    empty = Detections.empty()
    empty.tracker_id = np.array([], dtype=int)
    track = SimpleNamespace(is_activated=True, frame_id=3 if updated_now else 2,
                            external_track_id=1, tlbr=np.array(box), score=.95)
    tracker.tracker = SimpleNamespace(update_with_detections=lambda _: empty, frame_id=3,
                                     tracked_tracks=[track], removed_tracks=[])
    rows = tracker.update([pose(.4, x=i * 200) for i in range(observations)], .4, 40)
    assert bool(rows) == expected
    if expected:
        assert rows[0][0] == "existing-person"


@pytest.mark.parametrize("case", range(20))
def test_thirty_second_post_fall_timer_on_varied_synthetic_poses(case):
    rules = ActivityRules()
    fps = 5 if case % 2 else 6
    scale = .6 + case * .03
    events = []
    for index in range(37 * fps):
        t = index / fps
        original = pose(t, lying=t >= 1)
        p = replace(original, bbox=tuple(np.asarray(original.bbox) * scale + [case * 10, 0, case * 10, 0]),
                    keypoints=original.keypoints * scale + [case * 10, 0])
        row = rules.update("synthetic-person", p, 640, 360)
        events.extend((t, kind) for kind in row["events"])
    assert sum(kind == "suspected_fall" for _, kind in events) == 1
    still = [t for t, kind in events if kind == "suspected_inactivity"]
    assert len(still) == 1 and 31 <= still[0] <= 36
