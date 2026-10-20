from pathlib import Path
from datetime import datetime, timezone

import yaml
from fastapi.testclient import TestClient

from camera_guard.api.app import create_app
from camera_guard.api.auth import password_hash
from camera_guard.notifications.telegram import Telegram


def test_auth_settings_and_pause(tmp_path: Path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("long-test-password"))
    config = yaml.safe_load((Path(__file__).parents[1] / "config" / "config.example.yaml").read_text(encoding="utf-8"))
    config["storage"]["directory"] = str(tmp_path / "data")
    config_path = tmp_path / "config.yaml"
    config_path.write_text(yaml.safe_dump(config), encoding="utf-8")
    monkeypatch.setattr(Telegram, "send_text", lambda *_: None)
    app = create_app(config_path)
    with TestClient(app) as client:
        assert client.get("/api/v1/status").status_code == 401
        for _ in range(6):
            assert client.post("/api/v1/auth/login", json={"password": "wrong"}).status_code == 401
        response = client.post("/api/v1/auth/login", json={"password": "long-test-password"})
        assert response.status_code == 200
        csrf = response.json()["csrf"]
        assert client.get("/api/v1/status").status_code == 200
        app.state.guard.store.create_event("offline-api", "c6n", datetime.now(timezone.utc).isoformat(), kind="camera_offline")
        item = client.get("/api/v1/events").json()["items"][0]
        assert item["kind"] == "camera_offline" and item["has_photo"] is False
        assert "photo_path" not in item
        assert client.get("/api/v1/events/offline-api").json()["has_photo"] is False
        assert client.get("/api/v1/events/offline-api/photo").status_code == 410
        assert client.put("/api/v1/cameras/c6n/monitoring", json={"enabled": False}).status_code == 403
        response = client.put("/api/v1/cameras/c6n/monitoring", json={"enabled": False}, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200
        assert response.json()["manual_enabled"] is False
        data = client.get("/api/v1/settings").json()
        assert "rtsp_env" not in data["camera"]
        response = client.put("/api/v1/settings", json={"revision": data["revision"], "camera": {"name": "Front door"}}, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 200
        response = client.put("/api/v1/settings", json={"revision": data["revision"], "camera": {"name": "Stale"}}, headers={"X-CSRF-Token": csrf})
        assert response.status_code == 409
        assert client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).status_code == 200
        assert client.get("/api/v1/status").status_code == 401
