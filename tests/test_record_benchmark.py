import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts import record_benchmark as recorder


def setup_recorder(tmp_path, monkeypatch):
    settings = {"cameras": [{"id": "c6n", "roi": []}], "storage": {"directory": str(tmp_path / "data")}}
    monkeypatch.setattr(recorder, "ConfigStore", lambda _: SimpleNamespace(snapshot=lambda: (1, settings)))
    monkeypatch.setattr(recorder, "load_env", lambda _: None)
    monkeypatch.setenv("RTSP_URL", "rtsp://private:secret@camera/live")
    process = Mock()
    process.wait.return_value = 0
    process.poll.return_value = 0
    start = Mock(return_value=process)
    monkeypatch.setattr(recorder.subprocess, "Popen", start)
    probe = Mock(return_value=SimpleNamespace(returncode=0, stdout=json.dumps({
        "streams": [{"codec_name": "h264", "width": 2304, "height": 1296, "avg_frame_rate": "15/1"}],
        "format": {"duration": "10.0"}}).encode()))
    monkeypatch.setattr(recorder.subprocess, "run", probe)
    return start, process, probe


def test_records_original_video_and_metadata_without_secrets(tmp_path, monkeypatch, capsys):
    start, _, probe = setup_recorder(tmp_path, monkeypatch)
    output = tmp_path / "session"
    result = recorder.record(Path("unused"), output, 10, "walk", "day")
    assert result["status"] == "complete" and result["duration_seconds"] == 10
    command = start.call_args.args[0]
    assert command[command.index("-c:v") + 1] == "copy" and "-an" in command
    assert probe.call_args.args[0][-1] == str(output / "session.mkv")
    saved = (output / "metadata.json").read_text(encoding="utf-8")
    assert "secret" not in saved + capsys.readouterr().out and result["split"] == "unassigned"
    with pytest.raises(FileExistsError):
        recorder.record(Path("unused"), output, 10, "walk", "day")
    assert start.call_count == 1


def test_lock_blocks_second_rtsp_reader(tmp_path, monkeypatch):
    start, _, _ = setup_recorder(tmp_path, monkeypatch)
    lock = recorder.InstanceLock(tmp_path / "data" / ".instance.lock")
    lock.acquire()
    try:
        with pytest.raises(RuntimeError):
            recorder.record(Path("unused"), tmp_path / "session", 10, "walk", "day")
        start.assert_not_called()
    finally:
        lock.release()


@pytest.mark.parametrize("seconds", [0, -1, float("nan"), float("inf"), 901])
def test_invalid_duration_never_opens_camera(tmp_path, monkeypatch, seconds):
    start, _, _ = setup_recorder(tmp_path, monkeypatch)
    with pytest.raises(ValueError):
        recorder.record(Path("unused"), tmp_path / "session", seconds, "walk", "day")
    start.assert_not_called()


def test_timeout_stops_encoder_and_keeps_failure_metadata(tmp_path, monkeypatch):
    _, process, _ = setup_recorder(tmp_path, monkeypatch)
    process.wait.side_effect = subprocess.TimeoutExpired(["credential-bearing-command"], 40)
    process.poll.return_value = None
    result = recorder.record(Path("unused"), tmp_path / "session", 10, "walk", "night")
    assert result["status"] == "failed"
    process.communicate.assert_called_once_with(input=b"q\n", timeout=5)
    assert json.loads((tmp_path / "session" / "metadata.json").read_text())["status"] == "failed"


def test_short_recording_is_not_complete(tmp_path, monkeypatch):
    setup_recorder(tmp_path, monkeypatch)
    result = recorder.record(Path("unused"), tmp_path / "session", 60, "walk", "day")
    assert result["status"] == "incomplete"


@pytest.mark.parametrize("error,expected", [
    (RuntimeError("private:secret"), "Camera Guard is still running"),
    (FileExistsError("private:secret"), "Output directory already exists"),
    (ValueError("private:secret"), "check config/config.yaml"),
])
def test_cli_reports_specific_startup_failure_without_secrets(monkeypatch, error, expected):
    monkeypatch.setattr(sys, "argv", ["record_benchmark", "--output", "unused", "--seconds", "30",
                                    "--scenario", "framing", "--lighting", "day"])
    monkeypatch.setattr(recorder, "record", Mock(side_effect=error))
    with pytest.raises(SystemExit) as failure:
        recorder.main()
    assert expected in str(failure.value)
    assert "private:secret" not in str(failure.value)
