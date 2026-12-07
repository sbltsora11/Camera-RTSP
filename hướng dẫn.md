# Hướng dẫn sử dụng Camera Guard trên Windows

## 1. Cài đặt

Cài Python 3.11 và FFmpeg. Kiểm tra `ffmpeg` và `ffprobe` có trên `PATH`. Mở PowerShell tại thư mục dự án rồi chạy các lệnh sau.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements/requirements.lock
.venv\Scripts\python -m pip install -e . --no-deps
```

Sao chép `.env.example` thành `.env` và `config/config.example.yaml` thành `config/config.yaml` khi chưa có hai file cấu hình này. Điền `RTSP_URL` để kết nối camera. Điền `TELEGRAM_BOT_TOKEN` và `TELEGRAM_CHAT_ID` nếu dùng cảnh báo Telegram. Chạy lệnh sau và lưu hash được in ra vào `WEB_ADMIN_PASSWORD_HASH` trong `.env`.

```powershell
.venv\Scripts\python -m camera_guard --hash-password
```

Đặt các model ONNX ở đường dẫn khai báo trong `config/config.yaml`. Đối chiếu tên file và checksum với [manifest model](models/manifest.json). Kiểm tra môi trường bằng `.venv\Scripts\python scripts/check_environment.py`.

## 2. Chạy giám sát camera

Chạy `start.bat` hoặc dùng lệnh dưới đây từ PowerShell tại thư mục dự án.

```powershell
.venv\Scripts\python -m camera_guard --config config/config.yaml
```

Mở [bảng điều khiển cục bộ](http://127.0.0.1:8000) và đăng nhập bằng mật khẩu đã tạo. Vào **Cài đặt** để chỉnh vùng giám sát, lịch và các tùy chọn V2. Vào **Sự kiện** để xem lịch sử, ảnh và clip. Nhấn `Ctrl+C` trong cửa sổ đang chạy để dừng ứng dụng.

## 3. Thử với video MP4

Khi ứng dụng đang chạy, mở **Thử video**, chọn MP4 tối đa 100 MB, bấm **Tải video lên** rồi bấm **Phát video**. Để chạy chế độ thử độc lập, dùng `start-demo.bat` và mở [bảng điều khiển demo](http://127.0.0.1:8001). Hai chế độ dùng chung thư mục `data/demo/`, vì vậy chỉ mở một phiên thử tại một thời điểm. Sự kiện demo được lưu cục bộ và không gửi qua Telegram.

## 4. Chạy kiểm thử

```powershell
.venv\Scripts\python -m pip install -r requirements/requirements-dev.lock
.venv\Scripts\python -m pytest -q
node tests/test_roi_editor.cjs
```

Xem thêm cấu trúc dự án, cách sao lưu và các bước chẩn đoán. [Bản đồ dự án](map.md) · [Vận hành](docs/operations.md)
