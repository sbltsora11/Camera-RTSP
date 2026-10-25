from pathlib import Path
import runpy
import subprocess
from unittest.mock import patch

import pytest


@pytest.mark.parametrize("failure", [subprocess.TimeoutExpired(["ffprobe", "rtsp://private-password@camera"], 15), FileNotFoundError()])
def test_rtsp_failure_never_prints_credential_bearing_command(tmp_path, monkeypatch, failure):
    script = Path(__file__).parents[1] / "scripts/check_rtsp.py"
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("RTSP_URL", "rtsp://private-password@camera")
    with patch("subprocess.run", side_effect=failure), pytest.raises(SystemExit) as error:
        runpy.run_path(str(script))
    assert "private-password" not in str(error.value)
    assert "ffprobe" in str(error.value)
