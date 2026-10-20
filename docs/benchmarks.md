# Kết quả kiểm tra nền tảng — 2026-10-01

Máy kiểm tra: Intel Core i5-10400F, GTX 1060 6 GB, driver 581.57, Windows; ONNX Runtime DirectML 1.24.4. Ultralytics 8.4.170 xuất YOLO26s và YOLO26n với `nms=False`, opset 17, shape cố định 640 × 640. Cả hai ONNX có đầu ra `[1,300,6]` và được ghi SHA-256 trong `models/manifest.json`.

Kiểm tra trên ảnh mẫu `bus.jpg` và `zidane.jpg` trong Ultralytics: số detection PT/ONNX bằng nhau; IoU thấp nhất lần lượt 0.980/0.908 trên bus và 0.980/0.950 trên zidane cho s/n. Sai khác score lớn nhất 0.2033 cho s và 0.1310 cho n trên bus; cần đánh giá lại confidence trên video C6N. Adapter của ứng dụng khớp tọa độ người với kết quả ONNX Ultralytics trên hai ảnh, lỗi tối đa 0 px.

Đo sơ bộ trên 60 lần lặp cùng ảnh `bus.jpg`, sau 5 lần warmup; bao gồm tiền xử lý, inference và hậu xử lý:

| Model | Backend | FPS | p95 |
|---|---|---:|---:|
| YOLO26s | DirectML | 39.01 | 27.2 ms |
| YOLO26n | DirectML | 63.82 | 17.1 ms |
| YOLO26n | CPU | 26.26 | 39.6 ms |

Đây là phép đo ảnh lặp, không đại diện cho FPS luồng RTSP, tải máy thực tế hoặc chất lượng nhận diện C6N ngày/đêm. Chưa nghiệm thu 5 FPS pipeline, 30 lượt xuất hiện, độ trễ Telegram, báo giả, RAM/VRAM hay 72 giờ vận hành.
