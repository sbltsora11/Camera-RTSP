# Bản đồ thư mục Camera Guard

Các đường dẫn được tính từ thư mục gốc của dự án.

## Mã ứng dụng

| Đường dẫn | Chức năng |
| --- | --- |
| [`src/`](src/) | Chứa mã nguồn Python của dự án. |
| [`src/camera_guard/`](src/camera_guard/) | Gói chính. `__main__.py` là điểm khởi chạy, `app.py` điều phối các luồng xử lý và `config.py` đọc, kiểm tra cấu hình. |
| [`src/camera_guard/api/`](src/camera_guard/api/) | Các route FastAPI cho đăng nhập, trạng thái camera, sự kiện và cài đặt. |
| [`src/camera_guard/capture/`](src/camera_guard/capture/) | Đọc luồng RTSP bằng FFmpeg và cung cấp khung hình mới nhất cho luồng xử lý. |
| [`src/camera_guard/domain/`](src/camera_guard/domain/) | Các kiểu dữ liệu dùng chung cho khung hình, kết quả phát hiện người và tư thế. |
| [`src/camera_guard/inference/`](src/camera_guard/inference/) | Phát hiện người bằng ONNX, ước lượng tư thế và theo dõi người qua các khung hình. |
| [`src/camera_guard/rules/`](src/camera_guard/rules/) | Quy tắc hiện diện, vùng giám sát (ROI), lịch giám sát và phân loại hoạt động theo tư thế. |
| [`src/camera_guard/notifications/`](src/camera_guard/notifications/) | Gửi cảnh báo Telegram và xử lý việc gửi lại khi gặp lỗi tạm thời. |
| [`src/camera_guard/storage/`](src/camera_guard/storage/) | Lưu sự kiện trong SQLite, tạo ảnh và clip sự kiện, quản lý khóa phiên chạy. |
| [`src/camera_guard/storage/migrations/`](src/camera_guard/storage/migrations/) | Các tệp SQL để tạo và cập nhật cấu trúc cơ sở dữ liệu. |
| [`src/camera_guard/web/`](src/camera_guard/web/) | Giao diện web do FastAPI phục vụ. |
| [`src/camera_guard/web/templates/`](src/camera_guard/web/templates/) | Mẫu HTML Jinja cho trang đăng nhập và bảng điều khiển. |
| [`src/camera_guard/web/static/`](src/camera_guard/web/static/) | Tài nguyên trình duyệt. `css/` chứa kiểu hiển thị và `js/` xử lý đăng nhập, bảng điều khiển và chỉnh ROI. |

## Cấu hình, kiểm thử và triển khai

| Đường dẫn | Chức năng |
| --- | --- |
| [`requirements/`](requirements/) | Các file khóa phiên bản cho ứng dụng, kiểm thử, xuất YOLO và xuất RTMO-s. |
| [`config/`](config/) | Chứa `config.example.yaml` để làm mẫu và `config.yaml` cho cấu hình chạy cục bộ. |
| [`models/`](models/) | Thông tin mô hình, mã kiểm tra tính toàn vẹn, kết quả xác thực pose và giấy phép. Các tệp trọng số tải về nằm trong `models/weights/`. |
| [`tests/`](tests/) | Kiểm thử tự động bằng pytest và kiểm thử trình chỉnh ROI bằng Node.js. |
| [`scripts/`](scripts/) | Tiện ích kiểm tra môi trường, RTSP và Telegram, chuẩn bị mô hình, đo hiệu năng, phát lại video và sao lưu. |
| [`deploy/windows/`](deploy/windows/) | Script PowerShell để chạy ứng dụng và cài hoặc gỡ tác vụ Windows Task Scheduler. |
| [`start.bat`](start.bat), [`start-demo.bat`](start-demo.bat) | Điểm khởi chạy trên Windows cho giám sát camera và chế độ thử video độc lập. |

## Tài liệu

| Đường dẫn | Chức năng |
| --- | --- |
| [`README.md`](README.md) | Tổng quan, cài đặt và các chức năng của Camera Guard. |
| [hướng dẫn.md](h%C6%B0%E1%BB%9Bng%20d%E1%BA%ABn.md) | Các bước cài đặt, chạy camera, thử video và kiểm thử trên Windows. |
| [`docs/`](docs/) | Tài liệu kiến trúc, vận hành, giao diện web và kết quả đánh giá. |
| [`plan/`](plan/) | Kế hoạch theo phiên bản và tiến độ dự án. |

## Thư mục cục bộ

| Đường dẫn | Chức năng |
| --- | --- |
| `data/` | Cơ sở dữ liệu, ảnh, clip, log và kết quả benchmark được tạo khi chạy ứng dụng hoặc script. |
| `clip/` | Video và dữ liệu keypoint dùng để đánh giá cục bộ. |
| `tesst/` | Bộ video thử nghiệm cục bộ dùng để phát lại và đánh giá. |
| `.venv/`, `.venv-export/`, `.venv-rtmo-export/` | Môi trường Python cho ứng dụng và các công cụ xuất mô hình. |
| `.pytest_cache/` | Bộ nhớ đệm của pytest. |
| `.codegraph/` | Chỉ mục CodeGraph dùng để tra cứu mã nguồn. |
| `.git/` | Dữ liệu Git, gồm lịch sử, nhánh và cấu hình kho mã. |
