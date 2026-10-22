# Camera Guard V1.1

Ứng dụng giám sát một camera Ezviz C6N bằng RTSP, YOLO26 ONNX, cảnh báo ảnh qua Telegram và web nội bộ. Xem [plan.md](plan.md) để biết phạm vi và tiêu chí nghiệm thu.

## Cài đặt trên Windows

1. Cài Python 3.11 và FFmpeg, thêm `ffmpeg`/`ffprobe` vào PATH. Tạo môi trường riêng: `python -m venv .venv`, `.venv\Scripts\python -m pip install -r requirements.lock`, rồi `.venv\Scripts\python -m pip install -e . --no-deps`.
2. Sao chép `.env.example` thành `.env`, điền `RTSP_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Tạo hash bằng `.venv\Scripts\python -m camera_guard --hash-password`, rồi đặt vào `WEB_ADMIN_PASSWORD_HASH` trong `.env`.
3. Sao chép `config/config.example.yaml` thành `config/config.yaml`. Mặc định web chỉ mở tại `http://127.0.0.1:8000`.
4. Trong môi trường export riêng (`.venv-export`), cài `requirements-export.lock` rồi chạy `scripts/export_model.py`. Chạy `scripts/compare_model.py` và `scripts/compare_adapter.py` trên ảnh kiểm tra; benchmark bằng video C6N trước khi dùng thực tế.
5. Kiểm tra điều kiện cục bộ bằng `.venv\Scripts\python scripts/check_environment.py`, kiểm tra kết nối bằng `.venv\Scripts\python scripts/check_rtsp.py` và gửi ảnh thử bằng `.venv\Scripts\python scripts/check_telegram.py`.
6. Chạy `.venv\Scripts\python -m camera_guard --config config/config.yaml`. Mở web trên máy này và đăng nhập bằng mật khẩu đã tạo.

Kiểm thử offline: cài `requirements-dev.lock` rồi chạy `.venv\Scripts\python -m pytest -q`.

Kết quả kiểm tra nền tảng và những phép đo còn thiếu nằm ở [docs/benchmarks.md](docs/benchmarks.md). Xem thêm [kiến trúc](docs/architecture.md), [web](docs/web.md) và [vận hành](docs/operations.md).

V2 đang ở **M0 — NEEDS_WORK**, chưa bật cảnh báo té ngã/bất động. Tiến độ nằm trong [planv2.md](planv2.md); quy trình sao lưu/khôi phục thử ở [vận hành](docs/operations.md), quy tắc dữ liệu và các điều kiện còn thiếu ở [hồ sơ M0](docs/v2-m0.md).

## Truy cập LAN

Chỉ sau khi đã đặt mật khẩu, đổi `web.host` thành địa chỉ LAN hoặc `0.0.0.0`, tạo quy tắc Windows Firewall cho mạng Private và truy cập từ điện thoại cùng mạng. Không mở port trên router. Khi dùng HTTPS qua reverse proxy, đặt `web.secure_cookie: true`.

## Vận hành

Ảnh và SQLite nằm trong `data/`; log ở `data/logs/`. Cấu hình lưu qua web nằm tại `config/config.yaml`. Nút tạm dừng chỉ dừng cảnh báo người, ảnh xem trước vẫn chạy. Tác vụ tự khởi động: chạy `deploy/windows/install_task.ps1` bằng PowerShell có quyền phù hợp; chỉ cài sau khi kiểm tra chạy tay thành công.

V1.1 gửi tin nhắn Telegram khi không nhận frame trong 5 giây, kể cả lúc tạm dừng cảnh báo người hoặc ngoài lịch. Mỗi đợt mất tín hiệu tạo một sự kiện, giữ trạng thái qua restart; chỉ nhận frame mới mới cho phép báo đợt tiếp theo. Xem lịch sử và trạng thái gửi trên web, không có ảnh cho sự kiện mất camera.

Trong **Cài đặt → Vùng cần quét**, kéo chuột/ngón tay trên ảnh camera để vẽ khung chữ nhật rồi bấm **Lưu cấu hình**. Có thể chọn kiểu **Đa giác** để nhấp thêm điểm hoặc nhập tọa độ JSON chuẩn hóa từ 0 đến 1. Nút **Toàn khung hình** đặt `roi: []`; lưu để bỏ giới hạn. Model chỉ xử lý khung bao ROI, phần ngoài đa giác được che. Người được tính trong vùng khi tâm cạnh đáy khung người nằm trong hoặc trên biên ROI. Xem trước và ảnh cảnh báo vẫn dùng tọa độ toàn ảnh; cần kiểm tra thực tế sau khi chọn vùng để tránh cắt mất người.
