from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
import math

import numpy as np

from camera_guard.domain.types import PersonPose
from camera_guard.rules.pose_quality import assess_pose


@dataclass
class ActivityState:
    samples: deque = field(default_factory=lambda: deque(maxlen=150))
    state: str = "UNKNOWN"
    inactivity_state: str = "NORMAL"
    suspected_at: float | None = None
    recovered_at: float | None = None
    still_seconds: float = 0.
    fall_reported: bool = False
    inactivity_reported: bool = False
    last_event: float = -math.inf
    last_seen: float = 0.
    last_frame: int = -1
    reason: str = "no_data"


class ActivityRules:
    """Geometry baseline. Stillness alone never denotes an emergency."""

    version = "geometry-6"

    def __init__(self, *, max_gap: float = 1., confirm_seconds: float = .4,
                 recovery_seconds: float = 2., inactivity_seconds: float = 30., cooldown_seconds: float = 10.):
        values = (max_gap, confirm_seconds, recovery_seconds, inactivity_seconds, cooldown_seconds)
        if any(not math.isfinite(v) or v <= 0 for v in values):
            raise ValueError("Activity durations must be finite and positive")
        self.max_gap, self.confirm_seconds, self.recovery_seconds = max_gap, confirm_seconds, recovery_seconds
        self.inactivity_seconds, self.cooldown_seconds = inactivity_seconds, cooldown_seconds
        self.tracks: dict[str, ActivityState] = {}

    def reset(self):
        self.tracks.clear()

    def gap(self, reference: str, reason: str = "missing_pose"):
        state = self.tracks.get(reference)
        if state is not None:
            state.state, state.inactivity_state, state.reason = "UNKNOWN", "UNKNOWN", reason
            state.samples.clear()
            state.suspected_at = state.recovered_at = None
            state.still_seconds = 0.

    def update(self, reference: str, pose: PersonPose, width: int, height: int, *, eligible: bool = True) -> dict:
        state = self.tracks.setdefault(reference, ActivityState())
        quality = assess_pose(pose, width, height)
        now = pose.sample_time
        previous = state.samples[-1] if state.samples else None
        if not math.isfinite(now) or (state.last_frame >= 0 and (now <= state.last_seen or pose.frame_id <= state.last_frame)):
            return {"track_ref": reference, "state": state.state, "events": [], "reason": "duplicate_or_late_sample"}
        state.last_seen, state.last_frame = now, pose.frame_id
        if not eligible or quality.status != "VALID":
            if (eligible and quality.reason == "low_detection_score" and not state.fall_reported
                    and previous is not None and now - previous["time"] <= .3):
                # Keep recent valid poses for this track while confidence briefly drops during a fall.
                state.state, state.reason = "UNKNOWN", quality.reason
                return {"track_ref": reference, "state": state.state, "events": [],
                        "quality": quality.status, "reason": state.reason}
            self.gap(reference, "outside_roi" if not eligible else quality.reason)
            return {"track_ref": reference, "state": "UNKNOWN", "events": [], "quality": quality.status, "reason": state.reason}
        if previous is not None and now - previous["time"] > (
                min(.3, self.max_gap) if state.reason == "low_detection_score" else self.max_gap):
            self.gap(reference, "sample_gap")
            previous = None
        points = np.asarray(pose.keypoints)
        shoulders, hips = points[[5, 6]].mean(axis=0), points[[11, 12]].mean(axis=0)
        torso = hips - shoulders
        angle = math.degrees(math.atan2(abs(torso[0]), abs(torso[1])))
        body_height = max(1., pose.bbox[3] - pose.bbox[1])
        aspect = (pose.bbox[2] - pose.bbox[0]) / body_height
        sample = {"time": now, "frame_id": pose.frame_id, "hips": hips, "height": body_height, "angle": angle,
                  "points": points.copy(), "mask": quality.mask.copy(),
                  "scores": np.asarray(pose.keypoint_scores).copy(), "bbox": pose.bbox,
                  "captured_at_utc": pose.captured_at_utc, "tracking_quality": quality.status,
                  "normalized": (points - np.asarray(pose.bbox[:2])) / body_height}
        while state.samples and now - state.samples[0]["time"] > 3:
            state.samples.popleft()
        recent = [s for s in state.samples if .1 <= now - s["time"] <= 1.2]
        drop = max(((hips[1] - s["hips"][1]) / max(body_height, s["height"]) / (now - s["time"]) for s in recent), default=0.)
        was_upright = any(s["angle"] < 35 and angle - s["angle"] >= 25 for s in state.samples)
        floor_posture = quality.mask[[13, 14]].all() and shoulders[1] >= points[[13, 14], 1].mean()
        lying = aspect >= .9 and (angle >= 55 or floor_posture)
        # Sideways falls may move the hips across the image instead of down it.
        collapse = lying and any(s["angle"] < 35 and (angle - s["angle"] >= 40 or floor_posture)
                                and body_height <= .8 * s["height"]
                                and np.linalg.norm(hips - s["hips"]) >= .25 * s["height"] for s in recent)
        descending = was_upright and angle >= 25 and drop >= .4
        motion = None
        if previous is not None:
            shared = quality.mask & previous["mask"]
            motion = float(np.median(np.linalg.norm(points[shared] - previous["points"][shared], axis=1))) / max(body_height, previous["height"]) / (now - previous["time"]) if shared.sum() >= 6 else None
            if motion is not None and motion > 6:
                self.gap(reference, "keypoint_jump")
                return {"track_ref": reference, "state": "UNKNOWN", "events": [], "quality": "UNKNOWN", "reason": "keypoint_jump"}
        events = []
        if state.fall_reported:
            if angle < 35 and aspect < .9:
                state.recovered_at = now if state.recovered_at is None else state.recovered_at
                state.state = "RECOVERING"
                if now - state.recovered_at >= self.recovery_seconds and now - state.last_event >= self.cooldown_seconds:
                    state.fall_reported = state.inactivity_reported = False
                    state.still_seconds = 0.
                    state.state, state.inactivity_state = "NORMAL", "NORMAL"
            else:
                state.recovered_at = None
                state.state = "CONFIRMED"
            # Only stillness following an observed confirmed fall is eligible.
            if lying and motion is not None and motion <= .08:
                state.still_seconds += now - previous["time"]
                state.inactivity_state = "SUSPECTED"
                if state.still_seconds >= self.inactivity_seconds:
                    state.inactivity_state = "CONFIRMED"
                    if not state.inactivity_reported:
                        events.append("suspected_inactivity")
                        state.inactivity_reported = True
            else:
                state.still_seconds = 0.
                state.inactivity_state = "NORMAL"
        elif (lying and angle >= 75 and drop >= .9 and motion is not None and motion >= 1
              and previous["angle"] >= 65
              and ((drop >= 1.1 and motion >= 1.5)
                   or any(s["angle"] >= 65 and .15 <= now - s["time"] <= .35 for s in recent))
              and any(angle - s["angle"] >= 20 for s in recent)
              and now - state.last_event >= self.cooldown_seconds):
            # The recent poses already show a fast descent, rotation and sustained horizontal posture.
            state.state, state.fall_reported, state.last_event = "CONFIRMED", True, now
            events.append("suspected_fall")
        elif state.suspected_at is not None:
            rapid_fall = descending and angle >= 45 and drop >= .8 and motion is not None and motion >= .5 and now - state.suspected_at >= .15
            if rapid_fall or (lying and now - state.suspected_at + 1e-6 >= self.confirm_seconds):
                state.state, state.fall_reported, state.last_event = "CONFIRMED", True, now
                events.append("suspected_fall")
            elif not lying and not descending:
                state.suspected_at = None
                state.state = "NORMAL"
            else:
                state.state = "SUSPECTED"
        elif (collapse or (lying and was_upright and drop >= .6) or descending) and now - state.last_event >= self.cooldown_seconds:
            state.suspected_at, state.state = now, "SUSPECTED"
        else:
            state.state = "NORMAL"
        state.reason = "ok"
        state.samples.append(sample)
        return {"track_ref": reference, "state": state.state, "inactivity_state": state.inactivity_state,
                "quality": quality.status, "reason": "ok", "angle": angle, "aspect": aspect,
                "hip_velocity": drop, "motion": motion, "still_seconds": state.still_seconds, "events": events}

    def finish_frame(self, visible: set[str], sample_time: float):
        for reference in list(self.tracks):
            if sample_time - self.tracks[reference].last_seen > 5:
                del self.tracks[reference]
            elif reference not in visible:
                self.gap(reference)
