from __future__ import annotations

import os
import subprocess
from pathlib import Path

from camera_guard.config import load_env

load_env(Path.cwd() / ".env")
url = os.getenv("RTSP_URL", "")
if not url:
    raise SystemExit("Thiếu RTSP_URL trong .env")
try:
    result = subprocess.run(["ffprobe", "-v", "error", "-rtsp_transport", "tcp", "-select_streams", "v:0", "-show_entries", "stream=width,height,codec_name", "-of", "json", url], capture_output=True, timeout=15)
except (subprocess.TimeoutExpired, OSError):
    raise SystemExit("RTSP check timed out or ffprobe could not start; check camera, network and FFmpeg.") from None
if result.returncode:
    raise SystemExit("Không đọc được RTSP; kiểm tra URL, camera và mạng")
print(result.stdout.decode(errors="replace"))
