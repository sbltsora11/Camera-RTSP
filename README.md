# Camera Guard — V1.1 và V2 thử nghiệm

Ứng dụng giám sát một camera Ezviz C6N bằng RTSP, YOLO26 ONNX, cảnh báo ảnh qua Telegram và web nội bộ. Xem [hướng dẫn cài đặt và sử dụng](h%C6%B0%E1%BB%9Bng%20d%E1%BA%ABn.md), [bản đồ dự án](map.md) và [kế hoạch V1](plan/plan.md).

## Cài đặt trên Windows

1. Cài Python 3.11 và FFmpeg, thêm `ffmpeg`/`ffprobe` vào PATH. Tạo môi trường riêng bằng `python -m venv .venv`, sau đó chạy `.venv\Scripts\python -m pip install -r requirements/requirements.lock` và `.venv\Scripts\python -m pip install -e . --no-deps`.
2. Sao chép `.env.example` thành `.env`, điền `RTSP_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`. Tạo hash bằng `.venv\Scripts\python -m camera_guard --hash-password`, rồi đặt vào `WEB_ADMIN_PASSWORD_HASH` trong `.env`.
3. Sao chép `config/config.example.yaml` thành `config/config.yaml`. Mặc định web chỉ mở tại `http://127.0.0.1:8000`.
4. Trong môi trường export riêng (`.venv-export`), cài `requirements/requirements-export.lock` rồi chạy `scripts/export_model.py`. Chạy `scripts/compare_model.py` và `scripts/compare_adapter.py` trên ảnh kiểm tra; benchmark bằng video C6N trước khi dùng thực tế. Xem [hướng dẫn xuất RTMO-s](docs/v2-m1.md) để chuẩn bị môi trường pose riêng.
5. Kiểm tra điều kiện cục bộ bằng `.venv\Scripts\python scripts/check_environment.py`, kiểm tra kết nối bằng `.venv\Scripts\python scripts/check_rtsp.py` và gửi ảnh thử bằng `.venv\Scripts\python scripts/check_telegram.py`.
6. Chạy `.venv\Scripts\python -m camera_guard --config config/config.yaml`. Mở web trên máy này và đăng nhập bằng mật khẩu đã tạo.

Để kiểm thử offline, cài `requirements/requirements-dev.lock` rồi chạy `.venv\Scripts\python -m pytest -q`. Chạy thêm `node tests/test_roi_editor.cjs` để kiểm tra trình chỉnh ROI.

Kết quả kiểm tra nền tảng và những phép đo còn thiếu nằm ở [docs/benchmarks.md](docs/benchmarks.md). Xem thêm [kiến trúc](docs/architecture.md), [web](docs/web.md) và [vận hành](docs/operations.md).

V2 đã có **baseline thử nghiệm tích hợp**: RTMO-s/ByteTrack, kiểm tra pose, lịch sử theo người, nghi té ngã, bất động sau ngã, clip H.264 và phản hồi báo đúng/báo nhầm. Cấu hình cũ giữ V1 và mặc định tắt V2; bật từng công tắc trong Cài đặt. Ngồi yên/ngủ/nằm nghỉ không tự tạo cảnh báo bất động. Người dùng cho phép bỏ qua đo độ trễ nguồn để tiếp tục phát triển; đây không phải kết quả đo PASS. Xem [hồ sơ triển khai V2 và giới hạn](docs/v2-implementation.md), [hồ sơ M1](docs/v2-m1.md), [tiến độ V2](plan/planv2.md) và [vận hành](docs/operations.md). Chưa nghiệm thu V2 dùng thực tế.

## Thử video MP4

Trên máy chủ, mở web Camera Guard qua `http://127.0.0.1:8000`, đăng nhập một lần rồi chọn **Thử video** trên thanh điều hướng (`/demo`). Chọn file MP4 tối đa 100 MB, bấm **Tải video lên**, rồi bấm **Phát video**. Trong lúc phát, dashboard vẽ khung quanh người, hiển thị số người phát hiện trên khung hình xem trước và vẽ khung xương khi các điểm khớp đủ tin cậy. Mở **Sự kiện** để xem nghi té ngã, nghi bất động sau ngã, ảnh và clip. Bấm **Phát lại** sau khi video kết thúc. Camera tiếp tục giám sát trong lúc thử video và khi quay về **Tổng quan**.

Phiên thử dùng toàn khung hình và model pose trong cấu hình. Video tải lên gần nhất, ảnh, clip và lịch sử được giữ dưới `data/demo/` theo mặc định. Sự kiện thử chỉ lưu tại đó và Telegram tắt trong phiên thử.

Có thể chạy dashboard độc lập tại `http://127.0.0.1:8001` bằng lệnh sau:

```powershell
.venv\Scripts\python -m camera_guard --config config/config.yaml --demo
```

Đăng nhập riêng vào dashboard độc lập. Dùng `--demo-video "C:\videos\demo.mp4"` để chọn một MP4 có sẵn. Hai cách mở dùng chung thư mục demo. Nếu phiên độc lập đang chạy, dừng phiên đó rồi bấm **Thử lại** tại `/demo`. Nếu đã mở phiên thử tích hợp, dừng ứng dụng chính trước khi chạy phiên độc lập.

## Truy cập LAN

Chỉ sau khi đã đặt mật khẩu, đổi `web.host` thành địa chỉ LAN hoặc `0.0.0.0`, tạo quy tắc Windows Firewall cho mạng Private và truy cập từ điện thoại cùng mạng. Không mở port trên router. Khi dùng HTTPS qua reverse proxy, đặt `web.secure_cookie: true`.

Reverse proxy chỉ công bố các đường dẫn giám sát theo [hướng dẫn vận hành](docs/operations.md). Mục **Thử video** dành cho kết nối trực tiếp qua loopback trên máy chủ.

## Vận hành

Ảnh và SQLite nằm trong `data/`; clip ở `data/clips/`, log ở `data/logs/`. Cấu hình lưu qua web nằm tại `config/config.yaml`. Nút tạm dừng dừng cảnh báo người và V2, ảnh xem trước vẫn chạy. Tác vụ tự khởi động: chạy `deploy/windows/install_task.ps1` bằng PowerShell có quyền phù hợp; chỉ cài sau khi kiểm tra chạy tay thành công.

V1.1 gửi tin nhắn Telegram khi không nhận frame trong 5 giây, kể cả lúc tạm dừng cảnh báo người hoặc ngoài lịch. Mỗi đợt mất tín hiệu tạo một sự kiện, giữ trạng thái qua restart; chỉ nhận frame mới mới cho phép báo đợt tiếp theo. Xem lịch sử và trạng thái gửi trên web, không có ảnh cho sự kiện mất camera.

Trong **Cài đặt → Vùng cần quét**, kéo chuột/ngón tay trên ảnh camera để vẽ khung chữ nhật rồi bấm **Lưu cấu hình**. Có thể chọn kiểu **Đa giác** để nhấp thêm điểm hoặc nhập tọa độ JSON chuẩn hóa từ 0 đến 1. Nút **Toàn khung hình** đặt `roi: []`; lưu để bỏ giới hạn. Detector V1 xử lý khung bao ROI, phần ngoài đa giác được che; pose V2 xử lý toàn ảnh rồi lọc ROI. Người được tính trong vùng khi tâm cạnh đáy khung người nằm trong hoặc trên biên ROI. Xem trước và ảnh cảnh báo vẫn dùng tọa độ toàn ảnh; cần kiểm tra thực tế sau khi chọn vùng để tránh cắt mất người.

Bật **Cài đặt → Phân tích tư thế V2** rồi **Lưu cấu hình** để xem khung xương người trên ảnh camera khi giám sát đang hoạt động và trong lịch. Ảnh cảnh báo V2 cũng có khung xương của người gây cảnh báo. Chấm vàng là khớp, đường xanh nối các khớp; điểm có độ tin cậy dưới 0,3 hoặc nằm ngoài ảnh được bỏ qua. Khung xương dùng đúng ảnh đã phân tích, không ghép kết quả cũ lên ảnh mới; clip vẫn giữ hình gốc.

Phát hiện té ngã hiển thị khung vàng `POSSIBLE FALL` khi đang xác nhận, khung đỏ `FALL DETECTED` khi quy tắc xác nhận nghi té ngã và khung vàng `RECOVERING` khi người đứng dậy. Nếu xác nhận bất động sau ngã, nhãn đổi thành `FALL / INACTIVITY`. Khung và nhãn xuất hiện trên ảnh xem trước và ảnh sự kiện gửi Telegram; trạng thái tiếng Việt nằm ngay dưới ảnh camera. Chỉ vẽ cảnh báo cho tư thế hợp lệ trong vùng theo dõi và đúng ảnh đã phân tích.

Để nhận cảnh báo, bật **Phân tích tư thế V2** và **Nghi té ngã**, bảo đảm model pose đã sẵn sàng rồi lưu cấu hình. Khi chưa đo độ trễ nguồn, cần chọn công tắc cho phép thử V2 như mô tả trong Cài đặt. Phát hiện dựa trên chuyển động và tư thế qua nhiều ảnh: một ảnh người đang nằm sẵn không đủ để kết luận té ngã. Nhãn không hiển thị phần trăm vì quy tắc hình học chưa cung cấp xác suất té ngã đã được kiểm định.
