from __future__ import annotations

import copy
import math
import os
import re
import threading
from pathlib import Path
from typing import Any

import yaml


class ConfigError(ValueError):
    pass


V2_DEFAULTS = {"enabled": False, "fall_enabled": False, "inactivity_enabled": False,
               "source_freshness_waived": False, "inactivity_seconds": 30.}


def v2_settings(camera: dict) -> dict:
    return V2_DEFAULTS | camera.get("v2", {})


def load_env(path: Path) -> None:
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        if key and key not in os.environ:
            os.environ[key] = value.strip().strip('"').strip("'")


def validate_camera(camera: dict[str, Any]) -> None:
    if not isinstance(camera, dict):
        raise ConfigError("Cấu hình camera không hợp lệ")
    if not isinstance(camera.get("person_present_enabled", True), bool):
        raise ConfigError("Công tắc cảnh báo người phải là true/false")
    v2 = camera.get("v2", {})
    if not isinstance(v2, dict) or not set(v2).issubset(V2_DEFAULTS):
        raise ConfigError("Cấu hình V2 không hợp lệ")
    for key, value in v2.items():
        if key == "inactivity_seconds":
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 10 <= value <= 3600:
                raise ConfigError("Thời gian bất động sau ngã phải từ 10 đến 3600 giây")
        elif not isinstance(value, bool):
            raise ConfigError("Công tắc V2 phải là true/false")
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", str(camera.get("id", ""))):
        raise ConfigError("ID camera không hợp lệ")
    if not isinstance(camera.get("name"), str) or not 1 <= len(camera["name"].strip()) <= 80:
        raise ConfigError("Tên camera cần từ 1 đến 80 ký tự")
    try:
        confidence = float(camera.get("confidence"))
        confirm_frames = int(camera.get("confirm_frames"))
        absence_seconds = float(camera.get("absence_seconds"))
    except (TypeError, ValueError) as exc:
        raise ConfigError("Ngưỡng và thời gian phải là số") from exc
    if not 0.05 <= confidence <= 0.99:
        raise ConfigError("Confidence phải từ 0.05 đến 0.99")
    if isinstance(camera.get("confirm_frames"), bool) or confirm_frames != camera.get("confirm_frames") or not 1 <= confirm_frames <= 30:
        raise ConfigError("Số frame xác nhận phải từ 1 đến 30")
    if not 1 <= absence_seconds <= 3600:
        raise ConfigError("Thời gian vắng mặt phải từ 1 đến 3600 giây")
    roi = camera.get("roi", [])
    if not isinstance(roi, list) or (roi and (len(roi) < 3 or len(roi) > 32)):
        raise ConfigError("ROI cần 3 đến 32 điểm")
    for point in roi:
        if not isinstance(point, list) or len(point) != 2 or any(not isinstance(v, (int, float)) or not 0 <= v <= 1 for v in point):
            raise ConfigError("Tọa độ ROI phải nằm trong khoảng 0–1")
    schedule = camera.get("schedule", [])
    if not isinstance(schedule, list) or len(schedule) > 32:
        raise ConfigError("Lịch hoạt động không hợp lệ")
    for period in schedule:
        if not isinstance(period, dict):
            raise ConfigError("Lịch hoạt động không hợp lệ")
        for key in ("start", "end"):
            value = period.get(key, "")
            if not isinstance(value, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value):
                raise ConfigError("Giờ trong lịch phải theo dạng HH:MM")
        if period["start"] == period["end"]:
            raise ConfigError("Giờ bắt đầu và kết thúc phải khác nhau")
        days = period.get("days", list(range(7)))
        if not isinstance(days, list) or not days or any(not isinstance(d, int) or d not in range(7) for d in days):
            raise ConfigError("Ngày trong lịch phải từ 0 đến 6")


class ConfigStore:
    def __init__(self, path: Path):
        self.path = path
        self.lock = threading.RLock()
        self.revision = 1
        self.data = self._read()

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            template = self.path.with_name("config.example.yaml")
            if not template.exists():
                raise ConfigError(f"Thiếu cấu hình: {self.path}")
            data = yaml.safe_load(template.read_text(encoding="utf-8"))
        else:
            data = yaml.safe_load(self.path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or not isinstance(data.get("cameras"), list) or len(data["cameras"]) != 1:
            raise ConfigError("V1 yêu cầu đúng một camera")
        validate_camera(data["cameras"][0])
        return data

    def snapshot(self) -> tuple[int, dict[str, Any]]:
        with self.lock:
            return self.revision, copy.deepcopy(self.data)

    def update_camera(self, revision: int, fields: dict[str, Any]) -> int:
        allowed = {"name", "confidence", "confirm_frames", "absence_seconds", "roi", "schedule", "person_present_enabled", "v2"}
        if not set(fields).issubset(allowed):
            raise ConfigError("Trường cấu hình không được phép")
        with self.lock:
            if revision != self.revision:
                raise ConfigError("Cấu hình đã đổi ở tab khác; hãy tải lại")
            candidate = copy.deepcopy(self.data)
            candidate["cameras"][0].update(fields)
            validate_camera(candidate["cameras"][0])
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".yaml.tmp")
            try:
                with temporary.open("w", encoding="utf-8", newline="\n") as file:
                    yaml.safe_dump(candidate, file, allow_unicode=True, sort_keys=False)
                    file.flush()
                    os.fsync(file.fileno())
                os.replace(temporary, self.path)
            finally:
                temporary.unlink(missing_ok=True)
            self.data = candidate
            self.revision += 1
            return self.revision
