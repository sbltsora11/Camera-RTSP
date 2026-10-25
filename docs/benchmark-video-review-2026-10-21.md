# Kiểm tra video M0 — 2026-10-21

Đã kiểm tra 5 video người dùng đặt trong `data/benchmark/`. Cả 5 giải mã đầy đủ bằng OpenCV và FFmpeg (`-xerror`), không có lỗi; tổng **720 frame / 24 giây**. Không sửa video gốc. Nguồn dữ liệu, phiên quay và quan hệ với góc C6N thực tế chưa được xác nhận.

## Nội dung và định dạng

Tất cả là H.264, **640 × 240, 30 FPS**. Mỗi frame ghép hai phần: bên trái là ảnh dạng độ sâu, bên phải là ảnh màu **320 × 240**. Không đưa nguyên frame ghép vào model RGB để đánh giá chất lượng camera; cần chọn phần màu, không coi phần độ sâu là ảnh camera RGB thứ hai. Kiểm tra này đã dùng vùng `x=320:640, y=0:240`.

| Video | Thời lượng | Frame | Nội dung nhìn thấy qua ảnh mẫu |
|---|---:|---:|---|
| `fall-01-cam0.mp4` | 5,333 giây | 160 | Đi rồi ngã về trước; cuối clip nằm sát mép dưới, cơ thể bị cắt một phần |
| `fall-01-cam1.mp4` | 5,333 giây | 160 | Góc nhìn từ trên; đầu clip chưa thấy người, sau đó người vào khung và ngã |
| `fall-02-cam0.mp4` | 3,667 giây | 110 | Từ tư thế ngồi chuyển xuống sàn rồi nằm |
| `fall-02-cam1.mp4` | 3,667 giây | 110 | Góc nhìn từ trên của chuyển động ngồi rồi xuống sàn |
| `sit_down.mp4` | 6 giây | 180 | Đi tới ghế, ngồi xuống và ngồi yên; ứng viên ca bình thường theo yêu cầu người dùng |

Các mô tả là quan sát nội dung, chưa phải nhãn sự kiện chính thức hoặc kết luận ngã ngoài ý muốn. Các cặp `fall-01-cam0/cam1` và `fall-02-cam0/cam1` có vẻ là cùng lần thực hiện ở hai góc; tạm giữ chung nhóm theo lần thực hiện, không tính là bốn sự kiện độc lập hoặc chia hai góc sang train/test khác nhau. Nếu cùng một buổi quay, còn phải nhóm chung cả buổi khi chia tập. Chưa gán split hoặc khóa test.

## Kiểm tra detector V1 trên ảnh màu

Dùng adapter `PersonDetector`, YOLO26s ONNX hiện có, confidence **0,5**, input 640 × 640 qua tiền xử lý hiện có, backend báo **DirectML**. Đã warmup 5 lần trước khi đo, xử lý lần lượt toàn bộ 720 frame RGB. Không áp dụng ROI/lịch của camera đang vận hành vì các clip chưa được xác nhận tương ứng góc camera đó. Không khởi chạy ứng dụng, tạo sự kiện, ghi DB hoặc gửi Telegram.

| Video | Frame có ít nhất 1 detection người | p50 | p95 | FPS detector |
|---|---:|---:|---:|---:|
| `fall-01-cam0.mp4` | 128/160 | 25,69 ms | 26,63 ms | 38,80 |
| `fall-01-cam1.mp4` | 69/160 | 25,66 ms | 26,62 ms | 38,83 |
| `fall-02-cam0.mp4` | 109/110 | 25,84 ms | 26,46 ms | 38,66 |
| `fall-02-cam1.mp4` | 73/110 | 25,75 ms | 26,51 ms | 38,68 |
| `sit_down.mp4` | 179/180 | 25,83 ms | 26,53 ms | 38,63 |

Đây là thời gian tiền xử lý → inference → hậu xử lý, không gồm decode/RTSP, tracking, rules, lưu trữ hoặc Telegram; không phải FPS pipeline vận hành. Backend của session không chứng minh mọi operator chạy GPU. Số frame có detection **không phải recall/độ chính xác**: có frame không có người hoặc chỉ thấy một phần, và chưa có ground truth bbox/người theo thời gian.

Đối chiếu ảnh mẫu cho thấy:

- `fall-01-cam0`: tại khoảng 3,87 / 4,83 / 5,30 giây người nằm sát mép dưới nhưng không có detection. Cần đánh giá riêng trường hợp người nằm/cắt mất cơ thể.
- `fall-02-cam1`: một số mẫu người đang ngồi hoặc nằm không có detection, ví dụ 0,67 / 1,33 / 2,97 giây.
- `fall-02-cam0`: khoảng 2,97 giây có hai bbox trên các phần của cùng một người; không được coi là hai người thật.
- `sit_down` là ca âm hữu ích cho té ngã; việc detector vẫn nhìn thấy người ngồi không phải báo giả té ngã. V1 chỉ phát hiện sự hiện diện, chưa có logic V2.

## Kết luận và dữ liệu cần bổ sung

**M0 vẫn NEEDS_WORK.** Các clip hữu ích để thử đọc video, detector và những ca ngã/ngồi sơ bộ; chưa đủ để nghiệm thu chất lượng ở C6N thực tế. Tổng thời lượng ngắn, phần ảnh màu độ phân giải thấp, chưa có nguồn/metadata buổi quay/nhãn người và mốc sự kiện được xác nhận. Không dùng bộ này làm test cuối sau khi đã xem nội dung/kết quả để chỉnh hệ thống.

Cần xác nhận nguồn trước khi phân loại là dữ liệu tham khảo hay dữ liệu tại chỗ. Còn thiếu video từ góc lắp C6N thực tế ngày/đêm; các ca ngồi/ngủ/nằm nghỉ dài hơn, cúi nhặt đồ, đứng dậy, che khuất, nhiều người, ra/vào ROI và điều kiện ánh sáng yếu; định nghĩa bất động cần cảnh báo vẫn chưa hoàn chỉnh. Không cần tái hiện cú ngã nguy hiểm để bổ sung dữ liệu.

## Các file kiểm tra cục bộ

Trong `data/benchmark/_inspection_20261021/` (được Git bỏ qua cùng `data/`):

- `inventory.json`: metadata ffprobe, số frame giải mã, trạng thái FFmpeg, SHA-256 video và nhóm đề xuất.
- `*.jpg`: 12 ảnh mẫu/file; hậu tố `-v1-rgb.jpg` là phần màu có bbox detector.
- `*-v1-frames.json`: thời gian và bbox/score từng frame.
- `v1-rgb-summary.json`: kết quả detector và thống kê thời gian.

Chưa đánh giá pose, tracking, FSM té ngã/bất động hoặc chạy thử cảnh báo V2.
