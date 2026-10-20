# Vận hành

## Trước khi chạy

Chạy `scripts/check_environment.py` trước; script chỉ báo biến bí mật đã được đặt hay chưa, không in giá trị. Sau đó kiểm tra `RTSP_URL` bằng `scripts/check_rtsp.py`, gửi ảnh thử chủ động bằng `scripts/check_telegram.py`, và đo cả hai model với video ngày/đêm C6N bằng `scripts/benchmark.py`. Cấu hình thực tế ở `config/config.yaml`, secret ở `.env`, model ở `models/weights/`. Không đưa các file này vào Git.

## Trạng thái và lỗi

- **Mất camera:** kiểm tra nguồn, Wi-Fi/LAN, RTSP URL và quyền RTSP. Reader tự khởi động lại FFmpeg sau 10 giây thiếu frame và reconnect theo backoff tối đa 30 giây.
- **Lỗi model:** kiểm tra manifest, file ONNX và DirectML. Nếu DirectML lỗi khi inference, ứng dụng thử YOLO26n trên CPU. Xem backend thực tế trong Chẩn đoán.
- **Telegram lỗi:** kiểm tra token/chat tại máy. 401/403 dừng retry đến khi sửa và khởi động lại. 429 và lỗi mạng được retry trong tối đa 15 phút; gửi TEST là hành động chủ động.
- **Ảnh đã hết hạn:** metadata sự kiện vẫn còn tối đa 30 ngày. Ảnh tối đa 7 ngày và 1 GB, trừ ảnh của hàng đợi gửi còn hiệu lực.

Log xoay vòng trong `data/logs/`, tối đa 5 bản sao × 10 MB. SQLite trong `data/events.sqlite3`; trước khi nâng cấp bản phát hành, sao lưu cả `data/` và `config/config.yaml`. Máy phải bật và không sleep.

## Cảnh báo mất tín hiệu và vùng quét V1.1

Web báo mất camera khi frame cũ hơn 2 giây. Sau 5 giây không có frame (kiểm tra mỗi giây), ứng dụng tạo một sự kiện `camera_offline` và gửi văn bản Telegram gồm tên/ID camera, thời gian và mã sự kiện. Áp dụng cả khi khởi động chưa có frame hoặc thiếu RTSP_URL, không phụ thuộc nút tạm dừng hay lịch cảnh báo người. Trạng thái đợt mất được lưu SQLite: restart khi vẫn mất camera không tạo thêm sự kiện; nhận frame mới rồi mất tiếp mới tạo đợt mới. Hàng đợi vẫn giới hạn 100 sự kiện và retry trong 15 phút; sự kiện hết hạn/lỗi vẫn hiện trong lịch sử. Telegram không có khóa chống trùng: nếu server nhận tin nhưng phản hồi bị mất, retry hoặc khôi phục lần gửi đang dở có thể gửi lại cùng mã sự kiện.

Chọn vùng tại Cài đặt → Vùng theo dõi bằng nhấp/chạm, Hoàn tác hoặc JSON tọa độ 0–1, rồi **Lưu cấu hình**. Chọn **Toàn khung hình** rồi lưu để dùng `roi: []`. Với đa giác, chỉ khung bao được đưa vào model và phần ngoài đa giác bị che; kết quả được đưa về tọa độ ảnh gốc trước khi lọc tâm cạnh đáy khung người, kể cả điểm trên biên. Ảnh xem trước và ảnh cảnh báo giữ toàn khung hình. ROI nhỏ có thể cắt mất ngữ cảnh hoặc cơ thể người; thử cùng video ngày/đêm để đo FPS, báo đúng/sai và điều chỉnh vùng trước khi dùng.

Nghiệm thu trên C6N: ngắt RTSP dưới 5 giây rồi lâu hơn 5 giây; xác nhận chỉ một sự kiện mỗi đợt dài. Restart trong lúc mất tín hiệu, kết nối lại rồi ngắt tiếp; lặp lại khi tạm dừng và ngoài lịch. Kiểm tra retry khi mạng Telegram lỗi. Chọn ROI sát mép và vùng nhỏ, cho người đi qua biên, đối chiếu ảnh và lịch sử. Các kiểm thử tự động không thay thế bước thử camera thật này.

## LAN và Task Scheduler

Mặc định web chỉ bind `127.0.0.1:8000`. Sau khi tạo mật khẩu quản trị, đặt host LAN và chỉ mở Windows Firewall ở profile Private. Không chuyển tiếp port router.

Chạy `deploy/windows/install_task.ps1` trong PowerShell bằng đúng tài khoản Windows sẽ vận hành ứng dụng. Script sẽ yêu cầu credential một lần để Task Scheduler có thể chạy sau reboot ngay cả khi chưa đăng nhập; không in mật khẩu ra màn hình. Kiểm tra bằng `Start-ScheduledTask -TaskName CameraGuard`, sau đó xem `Get-ScheduledTaskInfo -TaskName CameraGuard`. Chỉ xác nhận hoàn tất sau khi đã thử dưới đúng tài khoản và reboot thực tế.
