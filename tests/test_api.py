from pathlib import Path
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor

import pytest
import yaml
from fastapi.testclient import TestClient

from camera_guard.api.app import create_app
from camera_guard.api.auth import password_hash
from camera_guard.notifications.telegram import Telegram


def test_web_password_change_revokes_sessions_and_survives_restart(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    old = "long-test-password"
    new = "web-42"
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash(old))
    config = tmp_path / "config.yaml"
    config.write_bytes((Path(__file__).parents[1] / "config/config.example.yaml").read_bytes())
    login_url = "/api/v1/auth/login"
    change_url = "/api/v1/auth/password"
    status_url = "/api/v1/status"
    body = {"current_password": old, "new_password": new, "confirm_password": new}

    with TestClient(create_app(config)) as client:
        assert client.post(change_url, json=body).status_code == 401
        assert client.post(login_url, json={"password": old}).status_code == 200
        previous_cookies = dict(client.cookies)
        login = client.post(login_url, json={"password": old})
        headers = {"X-CSRF-Token": login.json()["csrf"]}
        dashboard = client.get("/").text
        assert 'id="password-form"' in dashboard
        assert client.post(change_url, json=body).status_code == 403
        assert client.post(change_url, json=body, headers=headers | {"Origin": "https://other.example"}).status_code == 403
        assert client.post(change_url, json=body | {"current_password": "wrong"}, headers=headers).status_code == 400
        assert client.post(change_url, json=body | {"confirm_password": "different"}, headers=headers).status_code == 400
        assert client.post(change_url, json=body | {"new_password": "short", "confirm_password": "short"}, headers=headers).status_code == 400
        invalid = client.post(change_url, json=body | {"confirm_password": []}, headers=headers)
        assert invalid.status_code == 422 and old not in invalid.text and new not in invalid.text
        assert client.post(change_url, json=body, headers=headers).status_code == 200
        assert dashboard.count('minlength="6"') == 2
        assert not client.cookies
        client.cookies.update(previous_cookies)
        assert client.get(status_url).status_code == 401
        assert client.post(login_url, json={"password": old}).status_code == 401

    with TestClient(create_app(config)) as client:
        assert client.post(login_url, json={"password": new}).status_code == 200

    reset = "reset-long-password"
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash(reset))
    with TestClient(create_app(config)) as client:
        assert client.post(login_url, json={"password": reset}).status_code == 200
        assert client.post(login_url, json={"password": new}).status_code == 401


@pytest.mark.parametrize("prefix", ["/api/v1", "/demo/api/v1"])
def test_delete_event_clip_preserves_event_and_photo(tmp_path, monkeypatch, prefix):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("long-test-password"))
    config = tmp_path / "config.yaml"
    config.write_bytes((Path(__file__).parents[1] / "config/config.example.yaml").read_bytes())
    app = create_app(config)
    event_url = f"{prefix}/events/test-event"
    clip_url = f"{event_url}/clip"
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        assert client.delete(clip_url).status_code == 401
        login = client.post("/api/v1/auth/login", json={"password": "long-test-password"})
        headers = {"X-CSRF-Token": login.json()["csrf"]}
        assert client.delete(clip_url, headers=headers).status_code == 404
        guard = app.state.demo_guard if prefix.startswith("/demo/") else app.state.guard
        photo = guard.data_dir / "snapshots" / "test-event.jpg"
        photo.parent.mkdir(exist_ok=True)
        photo.write_bytes(b"photo")
        guard.store.create_event("test-event", "c6n", datetime.now(timezone.utc).isoformat(),
                                 photo_path=str(photo), clip_pending=True)
        assert client.delete(clip_url, headers=headers).status_code == 409

        outside = tmp_path / "outside.mp4"
        outside.write_bytes(b"keep")
        guard.store.set_clip("test-event", "ready", str(outside))
        assert client.delete(clip_url, headers=headers).status_code == 410
        assert outside.read_bytes() == b"keep"

        clip = guard.data_dir / "clips" / "test-event.mp4"
        clip.parent.mkdir(exist_ok=True)
        clip.write_bytes(b"video")
        guard.store.set_clip("test-event", "ready", str(clip), partial=True)
        assert client.delete(clip_url).status_code == 403
        assert client.delete(clip_url, headers=headers | {"Origin": "https://other.example"}).status_code == 403
        assert client.get(clip_url).content == b"video"
        assert client.delete(clip_url, headers=headers).status_code == 204
        assert client.delete(clip_url, headers=headers).status_code == 204
        assert not clip.exists()
        assert client.get(clip_url).status_code == 410
        assert client.get(f"{event_url}/photo").content == b"photo"
        event = client.get(event_url).json()
        assert event["has_clip"] is False
        assert event["clip_status"] == "deleted" and not event["clip_partial"]
        assert client.get(f"{prefix}/events").json()["items"][0]["clip_status"] == "deleted"


@pytest.mark.parametrize("prefix", ["/api/v1", "/demo/api/v1"])
def test_delete_event_removes_history_and_owned_media(tmp_path, monkeypatch, prefix):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("long-test-password"))
    monkeypatch.setattr("camera_guard.app.DeliveryWorker.run", lambda _: None)
    config = tmp_path / "config.yaml"
    config.write_bytes((Path(__file__).parents[1] / "config/config.example.yaml").read_bytes())
    app = create_app(config)
    event_url = f"{prefix}/events/fall-event"
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as client:
        assert client.delete(event_url).status_code == 401
        login = client.post("/api/v1/auth/login", json={"password": "long-test-password"})
        headers = {"X-CSRF-Token": login.json()["csrf"]}
        assert client.delete(event_url, headers=headers).status_code == 404
        guard = app.state.demo_guard if prefix.startswith("/demo/") else app.state.guard
        photo = guard.data_dir / "snapshots" / "fall-event.jpg"
        clip = guard.data_dir / "clips" / "fall-event.mp4"
        for path in (photo, clip):
            path.parent.mkdir(exist_ok=True)
            path.write_bytes(b"test media")
        now = datetime.now(timezone.utc).isoformat()
        guard.store.create_event("fall-event", "c6n", now, photo_path=str(photo),
                                 kind="suspected_fall", clip_pending=True, notify=False)
        guard.store.create_event("offline-event", "c6n", now, kind="camera_offline")
        assert client.delete(event_url).status_code == 403
        assert client.delete(event_url, headers=headers | {"Origin": "https://other.example"}).status_code == 403
        assert client.delete(event_url, headers=headers).status_code == 409
        guard.store.set_clip("fall-event", "ready", str(clip))
        guard.store.mark_send("fall-event", "sending")
        assert client.delete(event_url, headers=headers).status_code == 409
        guard.store.mark_send("fall-event", "sent")
        assert photo.is_file() and clip.is_file()

        unlink = Path.unlink

        def locked_photo(path, *args, **kwargs):
            if path == photo:
                raise PermissionError("Photo in use")
            return unlink(path, *args, **kwargs)

        with monkeypatch.context() as locked:
            locked.setattr(Path, "unlink", locked_photo)
            assert client.delete(event_url, headers=headers).status_code == 500
        assert not clip.exists()
        assert client.get(event_url).json()["clip_status"] == "deleted"
        assert photo.is_file()
        assert client.delete(event_url, headers=headers).status_code == 204
        assert not photo.exists()
        assert client.delete(event_url, headers=headers).status_code == 404
        assert all(client.get(event_url + suffix).status_code == 404 for suffix in ("", "/photo", "/clip"))
        assert [item["id"] for item in client.get(f"{prefix}/events").json()["items"]] == ["offline-event"]
        assert client.delete(f"{prefix}/events/offline-event", headers=headers).status_code == 204
        assert guard.store.next_outbox() is None
        assert guard.store.state("camera_offline") == "1"

        outside = tmp_path / "unrelated.jpg"
        outside.write_bytes(b"keep")
        guard.store.create_event("other-event", "c6n", now, photo_path=str(outside), notify=False)
        assert client.delete(f"{prefix}/events/other-event", headers=headers).status_code == 204
        assert outside.read_bytes() == b"keep"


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


def test_integrated_demo_access_and_lock_recovery(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("WEB_ADMIN_PASSWORD_HASH", password_hash("long-test-password"))
    config = tmp_path / "config.yaml"
    config.write_bytes((Path(__file__).parents[1] / "config/config.example.yaml").read_bytes())
    app = create_app(config)
    password = {"password": "long-test-password"}
    paths = ["/demo", "/demo/", "/demo/api/v1/status", "/demo/api/v1/events/id/photo", "/demo/api/v1/events/id/clip"]
    with TestClient(app, base_url="http://localhost", client=("127.0.0.1", 12345)) as local:
        assert all(local.get(path, follow_redirects=True).status_code == 401 for path in paths)
        assert local.post("/demo/api/v1/play").status_code == 401
        assert not (tmp_path / "data/demo").exists()
        csrf = local.post("/api/v1/auth/login", json=password).json()["csrf"]
        assert 'href="/demo"' in local.get("/").text
        assert local.get("/api/v1/status").status_code == 200
        for host in ("camera.lan", "localhost@127.0.0.1", "127.0.0.1.example.com"):
            assert local.get("/demo", headers={"Host": host, "X-Forwarded-Host": "localhost"}).status_code == 403
        assert local.get("/demo", headers={"Host": "camera.lan"}).status_code == 403
        assert local.get("/demo", headers={"Forwarded": "for=192.0.2.10;host=localhost"}).status_code == 403
        assert 'href="/demo"' not in local.get("/", headers={"Host": "camera.lan"}).text
        lan = TestClient(app, base_url="http://localhost", client=("192.168.1.20", 12345),
                         headers={"X-Forwarded-For": "127.0.0.1", "X-Forwarded-Host": "localhost"})
        try:
            lan.post("/api/v1/auth/login", json=password).raise_for_status()
            assert 'href="/demo"' not in lan.get("/").text
            assert lan.get("/api/v1/status").status_code == 200
            assert all(lan.get(path).status_code == 403 for path in paths)
            assert lan.put("/demo/api/v1/video", headers={"X-CSRF-Token": csrf}).status_code == 403
        finally:
            lan.close()

        assert local.post("/demo/api/v1/play").status_code == 403
        assert local.put("/demo/api/v1/video").status_code == 403
        assert app.state.demo_guard is None
        with TestClient(create_app(config, demo=True)):
            failed = local.get("/demo")
            assert failed.status_code == 503
            assert "Phiên demo độc lập" in failed.text and "Thử lại" in failed.text
            assert local.get("/demo/api/v1/status").status_code == 503
            assert local.get("/api/v1/status").status_code == 200
            assert app.state.demo_guard is None

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda _: local.get("/demo").status_code, range(4)))
        assert statuses == [200] * 4
        assert app.state.demo_guard is not None
        assert local.get("/demo", headers={"Host": "[::1]:8000"}).status_code == 200
        assert local.get("/demo/api/v1/status").json()["demo_state"] == "empty"
        local.post("/api/v1/auth/logout", headers={"X-CSRF-Token": csrf}).raise_for_status()
        assert local.get("/demo/api/v1/status").status_code == 401
        assert local.get("/api/v1/status").status_code == 401
    assert app.state.demo_guard.stop.is_set()
    assert app.state.demo_guard.instance_lock.file is None
