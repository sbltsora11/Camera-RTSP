from pathlib import Path

import pytest

from camera_guard.storage.instance_lock import InstanceLock


def test_only_one_instance_uses_data_directory(tmp_path: Path):
    first = InstanceLock(tmp_path / ".instance.lock")
    second = InstanceLock(tmp_path / ".instance.lock")
    first.acquire()
    try:
        with pytest.raises(RuntimeError):
            second.acquire()
    finally:
        first.release()
    second.acquire()
    second.release()
