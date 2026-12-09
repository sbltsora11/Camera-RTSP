from __future__ import annotations

import logging
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime, time as clock_time, timedelta, timezone
from ipaddress import ip_address
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo

from anyio import open_file
from fastapi import APIRouter, FastAPI, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field
from starlette.requests import ClientDisconnect

from camera_guard.api.auth import check_origin, create_session, delete_session, password_hash, session, verify_password
from camera_guard.app import CameraGuard, validate_demo_video
from camera_guard.config import ConfigError
from camera_guard.notifications.telegram import TelegramError
from camera_guard.storage.instance_lock import InstanceLockError

LOG = logging.getLogger(__name__)
WEB_ROOT = Path(__file__).resolve().parents[1] / "web"
templates = Jinja2Templates(directory=str(WEB_ROOT / "templates"))
DEMO_UPLOAD_LIMIT = 100 * 1024 * 1024


class LoginBody(BaseModel):
    password: str


class PasswordChangeBody(BaseModel):
    current_password: str
    new_password: str
    confirm_password: str


class MonitoringBody(BaseModel):
    enabled: bool


class SettingsBody(BaseModel):
    revision: int
    camera: dict


class FeedbackBody(BaseModel):
    verdict: str


def is_loopback(address: str) -> bool:
    try:
        ip = ip_address(address)
    except ValueError:
        return False
    return (getattr(ip, "ipv4_mapped", None) or ip).is_loopback


def local_demo_access(request: Request) -> bool:
    peer = request.scope.get("camera_guard.socket_peer", request.scope.get("client"))
    hosts = request.headers.getlist("host")
    if not peer or not is_loopback(peer[0]) or len(hosts) != 1:
        return False
    if any(name in {"forwarded", "x-real-ip"} or name.startswith("x-forwarded-") for name in request.headers):
        return False
    host = re.fullmatch(r"(localhost|[0-9.]+|\[[0-9a-f:.]+\])(?::[0-9]+)?", hosts[0], re.IGNORECASE)
    return bool(host and (host[1].lower() == "localhost" or is_loopback(host[1].strip("[]"))))


def create_app(config_path: Path, *, demo: bool = False, demo_video: Path | None = None) -> FastAPI:
    demo = demo or demo_video is not None
    session_cookie = "guard_demo_session" if demo else "guard_session"
    csrf_cookie = "guard_demo_csrf" if demo else "guard_csrf"
    demo_lock = Lock()
    auth_lock = Lock()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        guard = CameraGuard(config_path, demo=demo, demo_video=demo_video)
        app.state.guard = guard
        app.state.demo_guard = None
        try:
            guard.start()
            yield
        finally:
            try:
                if app.state.demo_guard is not None:
                    app.state.demo_guard.shutdown()
            finally:
                guard.shutdown()

    app = FastAPI(title="Camera Guard", lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.session_cookie = session_cookie
    app.mount("/static", StaticFiles(directory=str(WEB_ROOT / "static")), name="static")
    shared = APIRouter()
    playback = APIRouter()

    def get_guard(request: Request) -> CameraGuard:
        if not request.state.integrated_demo:
            return app.state.guard
        with demo_lock:
            if app.state.demo_guard is None:
                guard = None
                try:
                    guard = CameraGuard(config_path, demo=True)
                    guard.start()
                except InstanceLockError as exc:
                    raise HTTPException(503, "Phiên demo độc lập đang dùng dữ liệu. Hãy dừng phiên đó rồi thử lại.") from exc
                except Exception as exc:
                    LOG.exception("Không khởi động được phiên thử video")
                    if guard is not None:
                        guard.shutdown()
                    raise HTTPException(503, "Không khởi động được phiên thử video. Hãy kiểm tra nhật ký rồi thử lại.") from exc
                app.state.demo_guard = guard
            return app.state.demo_guard

    @app.middleware("http")
    async def no_store(request: Request, call_next):
        path = request.scope["path"]
        root_path = request.scope.get("root_path", "")
        if root_path and path.startswith(root_path + "/"):
            path = path[len(root_path):]
        request.state.integrated_demo = not demo and (path == "/demo" or path.startswith("/demo/"))
        if request.state.integrated_demo and not local_demo_access(request):
            response = JSONResponse({"detail": "Chỉ mở Thử video trực tiếp trên máy chủ"}, status_code=403)
        else:
            response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Content-Security-Policy"] = "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' blob:; media-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'"
        return response

    @app.get("/", response_class=HTMLResponse)
    def home(request: Request):
        try:
            session(request)
            page = "dashboard.html"
        except HTTPException:
            page = "login.html"
        return templates.TemplateResponse(request, page, {"demo": demo, "show_demo": not demo and local_demo_access(request)})

    if not demo:
        @app.get("/demo", response_class=HTMLResponse)
        def demo_page(request: Request):
            session(request)
            try:
                get_guard(request)
            except HTTPException as exc:
                return templates.TemplateResponse(
                    request, "dashboard.html", {"demo": True, "integrated_demo": True, "demo_error": exc.detail},
                    status_code=exc.status_code,
                )
            return templates.TemplateResponse(request, "dashboard.html", {"demo": True, "integrated_demo": True})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        if request.url.path.rstrip("/") == "/api/v1/auth/password":
            return JSONResponse({"detail": "Dữ liệu đổi mật khẩu không hợp lệ"}, status_code=422)
        return await request_validation_exception_handler(request, exc)

    def admin_password_hash(request: Request) -> str:
        return request.app.state.guard.store.state("web_password_hash") or os.getenv("WEB_ADMIN_PASSWORD_HASH", "")

    @app.post("/api/v1/auth/login")
    def login(request: Request, body: LoginBody):
        check_origin(request)
        with auth_lock:
            if not verify_password(body.password, admin_password_hash(request)):
                raise HTTPException(401, "Mật khẩu không đúng hoặc chưa cấu hình")
            token, csrf = create_session(request)
        response = JSONResponse({"ok": True, "csrf": csrf})
        _, settings = request.app.state.guard.config.snapshot()
        secure_cookie = request.url.scheme == "https" or (not demo and bool(settings["web"].get("secure_cookie", False)))
        response.set_cookie(session_cookie, token, httponly=True, samesite="strict", secure=secure_cookie, max_age=604800)
        response.set_cookie(csrf_cookie, csrf, httponly=False, samesite="strict", secure=secure_cookie, max_age=604800)
        return response

    def signed_out_response():
        response = JSONResponse({"ok": True})
        response.delete_cookie(session_cookie)
        response.delete_cookie(csrf_cookie)
        return response

    @app.post("/api/v1/auth/logout")
    def logout(request: Request):
        session(request, csrf=True)
        delete_session(request)
        return signed_out_response()

    if not demo:
        @app.post("/api/v1/auth/password")
        def change_password(request: Request, body: PasswordChangeBody):
            with auth_lock:
                session(request, csrf=True)
                if not 6 <= len(body.new_password) <= 1024:
                    raise HTTPException(400, "Mật khẩu mới cần từ 6 đến 1024 ký tự")
                if body.new_password != body.confirm_password:
                    raise HTTPException(400, "Xác nhận mật khẩu mới không khớp")
                if not verify_password(body.current_password, admin_password_hash(request)):
                    raise HTTPException(400, "Mật khẩu hiện tại không đúng")
                if body.new_password == body.current_password:
                    raise HTTPException(400, "Mật khẩu mới phải khác mật khẩu hiện tại")
                request.app.state.guard.store.change_web_password(password_hash(body.new_password))
            return signed_out_response()

    @shared.get("/status")
    def status(request: Request):
        session(request)
        return get_guard(request).status()

    @playback.post("/play")
    def play_demo(request: Request):
        session(request, csrf=True)
        camera = app.state.guard.config.snapshot()[1]["cameras"][0] if request.state.integrated_demo else None
        if not get_guard(request).play_demo(camera):
            raise HTTPException(409, "Cần có video sẵn sàng để phát")
        return {"ok": True}

    @playback.put("/video")
    async def upload_demo_video(request: Request):
        await run_in_threadpool(session, request, csrf=True)
        if request.headers.get("content-type") != "video/mp4":
            raise HTTPException(415, "Hãy chọn tệp MP4")
        size = request.headers.get("content-length", "")
        if size.isdecimal() and int(size) > DEMO_UPLOAD_LIMIT:
            raise HTTPException(413, "Video vượt quá giới hạn 100 MB")
        guard = await run_in_threadpool(get_guard, request)
        with guard.control_lock:
            if guard.demo_uploading or guard.demo_state == "playing" or guard.stop.is_set():
                raise HTTPException(409, "Hãy chờ video phát hoặc tải xong")
            guard.demo_uploading = True
        temporary = guard.data_dir / ".upload.tmp"
        try:
            total = 0
            async with await open_file(temporary, "wb") as file:
                async for chunk in request.stream():
                    total += len(chunk)
                    if total > DEMO_UPLOAD_LIMIT:
                        raise HTTPException(413, "Video vượt quá giới hạn 100 MB")
                    await file.write(chunk)
            await run_in_threadpool(validate_demo_video, temporary)
            await run_in_threadpool(guard.replace_demo_video, temporary)
            return {"ok": True}
        except (ValueError, ClientDisconnect) as exc:
            raise HTTPException(422, "Video tải lên không hợp lệ") from exc
        finally:
            try:
                temporary.unlink(missing_ok=True)
            finally:
                with guard.control_lock:
                    guard.demo_uploading = False

    @shared.get("/cameras/{camera_id}/preview.jpg")
    def preview(request: Request, camera_id: str):
        session(request)
        guard = get_guard(request)
        if camera_id != guard.camera["id"]:
            raise HTTPException(404)
        with guard.preview_lock:
            content = guard.preview
            captured = guard.preview_at
            people = guard.preview_people
        if not content:
            raise HTTPException(503, "Chưa có ảnh camera")
        headers = {"X-Captured-At": captured.isoformat()}
        if people is not None:
            headers["X-Person-Count"] = str(people)
        return Response(content, media_type="image/jpeg", headers=headers)

    @app.put("/api/v1/cameras/{camera_id}/monitoring")
    def monitoring(request: Request, camera_id: str, body: MonitoringBody):
        session(request, csrf=True)
        if demo:
            raise HTTPException(403, "Không đổi trạng thái giám sát trong phiên demo")
        guard = request.app.state.guard
        if camera_id != guard.camera["id"]:
            raise HTTPException(404)
        guard.set_monitoring(body.enabled)
        return guard.status()

    @shared.get("/events")
    def events(request: Request, page: int = 1, start: str | None = None, end: str | None = None, status: str | None = None, kind: str | None = None):
        session(request)
        if page < 1 or page > 100_000:
            raise HTTPException(422, "Trang không hợp lệ")
        if kind and kind not in {"person_present", "camera_offline", "suspected_fall", "suspected_inactivity"}:
            raise HTTPException(422, "Loại sự kiện không hợp lệ")
        try:
            local_tz = ZoneInfo("Asia/Ho_Chi_Minh")
            start_utc = datetime.combine(datetime.strptime(start, "%Y-%m-%d").date(), clock_time.min, local_tz).astimezone(timezone.utc).isoformat() if start else None
            end_utc = datetime.combine(datetime.strptime(end, "%Y-%m-%d").date() + timedelta(days=1), clock_time.min, local_tz).astimezone(timezone.utc).isoformat() if end else None
        except ValueError as exc:
            raise HTTPException(422, "Ngày lọc không hợp lệ") from exc
        return get_guard(request).list_events(page, start_utc, end_utc, status, kind)

    @shared.get("/events/{event_id}")
    def event(request: Request, event_id: str):
        session(request)
        item = get_guard(request).get_event(event_id)
        if not item:
            raise HTTPException(404)
        return item

    @shared.delete("/events/{event_id}", status_code=204)
    def delete_event(request: Request, event_id: str):
        session(request, csrf=True)
        guard = get_guard(request)
        try:
            status = guard.store.delete_event(event_id, guard.data_dir)
        except OSError as exc:
            LOG.warning("Không xoá được dữ liệu sự kiện: %s", type(exc).__name__)
            raise HTTPException(500, "Không xoá hết dữ liệu sự kiện. Hãy thử lại.") from exc
        if status is None:
            raise HTTPException(404, "Sự kiện không còn trong lịch sử")
        if status == "sending":
            raise HTTPException(409, "Đang gửi cảnh báo. Hãy thử lại sau.")
        if status == "pending":
            raise HTTPException(409, "Đang tạo clip. Hãy thử lại sau.")
        return Response(status_code=204)

    @shared.get("/events/{event_id}/photo")
    def event_photo(request: Request, event_id: str):
        session(request)
        guard = get_guard(request)
        if guard.get_event(event_id) is None:
            raise HTTPException(404)
        path = guard.get_photo_path(event_id)
        if not path:
            raise HTTPException(410, "Ảnh đã hết hạn lưu")
        return FileResponse(path, media_type="image/jpeg")

    @shared.get("/events/{event_id}/clip")
    def event_clip(request: Request, event_id: str, download: bool = False):
        session(request)
        guard = get_guard(request)
        item = guard.get_event(event_id)
        if item is None:
            raise HTTPException(404)
        if item["clip_status"] == "pending":
            raise HTTPException(409, "Clip đang được tạo")
        path = guard.get_clip_path(event_id)
        if not path:
            raise HTTPException(410, "Clip không còn hoặc tạo thất bại")
        return FileResponse(path, media_type="video/mp4", filename=f"{event_id}.mp4" if download else None)

    @shared.delete("/events/{event_id}/clip", status_code=204)
    def delete_event_clip(request: Request, event_id: str):
        session(request, csrf=True)
        guard = get_guard(request)
        try:
            status = guard.store.delete_clip(event_id, guard.data_dir / "clips")
        except OSError as exc:
            LOG.warning("Không xoá được clip sự kiện: %s", exc)
            raise HTTPException(500, "Không xoá được video. Hãy thử lại.") from exc
        if status is None:
            raise HTTPException(404)
        if status == "pending":
            raise HTTPException(409, "Clip đang được tạo")
        if status != "deleted":
            raise HTTPException(410, "Clip không còn hoặc tạo thất bại")
        return Response(status_code=204)

    @shared.put("/events/{event_id}/feedback")
    def feedback(request: Request, event_id: str, body: FeedbackBody):
        session(request, csrf=True)
        try:
            updated = get_guard(request).store.feedback(event_id, body.verdict)
        except ValueError as exc:
            raise HTTPException(422, "Phản hồi không hợp lệ") from exc
        if not updated:
            raise HTTPException(404)
        return {"ok": True}

    @app.get("/api/v1/settings")
    def settings(request: Request):
        session(request)
        return request.app.state.guard.public_settings()

    @app.put("/api/v1/settings")
    def update_settings(request: Request, body: SettingsBody):
        session(request, csrf=True)
        if demo:
            raise HTTPException(403, "Không sửa cấu hình camera trong phiên demo")
        try:
            revision = request.app.state.guard.update_settings(body.revision, body.camera)
        except ConfigError as exc:
            raise HTTPException(409 if "tab khác" in str(exc) else 422, str(exc)) from exc
        return {"revision": revision, "message": "Đã lưu. Trạng thái xác nhận người bắt đầu lại."}

    @app.post("/api/v1/notifications/telegram/test")
    def test_telegram(request: Request):
        session(request, csrf=True)
        if demo:
            raise HTTPException(403, "Telegram đã tắt trong phiên demo")
        try:
            request.app.state.guard.test_telegram()
        except TelegramError as exc:
            raise HTTPException(400, str(exc)) from exc
        return {"ok": True, "message": "Telegram đã nhận ảnh TEST"}

    app.include_router(shared, prefix="/api/v1")
    if demo:
        app.include_router(playback, prefix="/api/v1/demo")
    else:
        app.include_router(shared, prefix="/demo/api/v1")
        app.include_router(playback, prefix="/demo/api/v1")
    return app
