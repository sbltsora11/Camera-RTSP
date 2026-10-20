from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from camera_guard.domain.types import Detection
from camera_guard.rules.presence import Presence
from camera_guard.rules.roi import in_roi
from camera_guard.rules.schedule import active
from camera_guard.rules.roi import crop_roi
import numpy as np
import pytest


def test_presence_once_per_episode_and_gap():
    rule = Presence(confirm_frames=3, absence_seconds=10)
    assert rule.observe(1, True, 0) is None
    assert rule.observe(1, True, 0) is None
    assert rule.observe(2, True, 1) is None
    assert rule.observe(3, True, 2) == "started"
    assert rule.observe(4, True, 3) is None
    assert rule.observe(5, False, 4) is None
    rule.gap()
    assert rule.observe(6, False, 20) is None
    assert rule.observe(7, False, 31) == "ended"
    assert rule.observe(8, True, 32) is None
    assert rule.observe(9, True, 33) is None
    assert rule.observe(10, True, 34) == "started"


def test_roi_includes_border():
    polygon = [[.2,.2],[.8,.2],[.8,.8],[.2,.8]]
    assert in_roi(Detection(20,20,40,80,.9), 100,100,polygon)
    assert not in_roi(Detection(0,0,10,10,.9), 100,100,polygon)


def test_schedule_crosses_midnight():
    periods = [{"start":"22:00","end":"02:00","days":[0]}]
    tz = ZoneInfo("Asia/Ho_Chi_Minh")
    assert active(datetime(2026,9,28,23,0,tzinfo=tz),periods)
    assert active(datetime(2026,9,29,1,0,tzinfo=tz),periods)
    assert not active(datetime(2026,9,29,3,0,tzinfo=tz),periods)


@pytest.mark.parametrize("shape", [(100, 200), (480, 640), (1, 1)])
def test_roi_crop_masks_polygon_and_keeps_original(shape):
    image = np.full((*shape, 3), 255, dtype=np.uint8)
    full, left, top = crop_roi(image, [])
    assert full is image and (left, top) == (0, 0)
    crop, left, top = crop_roi(image, [[.5, .5], [1, .5], [.5, 1]])
    assert crop.size and crop[0, 0].all()
    assert (left, top) == (shape[1] // 2, shape[0] // 2)
    if min(shape) > 1:
        assert not crop[-1, -1].any()
    assert image.all()
    tiny, _, _ = crop_roi(image, [[.999, .999], [1, .999], [1, 1]])
    assert tiny.shape[0] >= 1 and tiny.shape[1] >= 1
