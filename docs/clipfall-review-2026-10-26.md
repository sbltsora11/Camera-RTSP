# Kiểm tra hai clip ngã C6N — 2026-10-26

Hai file trong `clipfall/` trùng mã hai cảnh báo Telegram người dùng cung cấp. Người dùng xác nhận đã thử ngã thật và hệ thống hoạt động ổn. Ảnh Telegram cho thấy hai cảnh báo nghi té ngã lần lượt lúc 03:10:46 và 03:11:54 ngày 26/10/2026.

## Replay với model hiện tại

Chạy `scripts/replay_v2.py` trên cả hai file, model `models/weights/rtmo-s.onnx`, luật `geometry-3`, toàn ảnh, không gửi Telegram hoặc ghi DB vận hành. Mỗi clip dài 5,8 giây, 640×360, 5 FPS; giải mã và xử lý đủ 29 frame mỗi clip.

| File | Kết quả replay |
|---|---|
| `60510284c26c47258b5e77f43362e0a1.mp4` | Không phát cảnh báo. SUSPECTED tại 2,6 giây; không có track ở 2,8 và 3,0 giây; từ 3,2 giây chuyển sang track mới, mất lịch sử ngã. |
| `62bb4414fc7e459b9d5aaa3e4655e754.mp4` | Một `suspected_fall` tại 3,4 giây tính từ đầu clip; không có cảnh báo lặp trong clip. |

Ảnh mẫu mỗi 0,5 giây cho thấy cả hai có diễn biến từ đứng xuống sàn rồi nằm. Mốc bắt đầu ngã chưa được gán nhãn từng frame nên chưa tính độ trễ từ onset. Cả hai quá ngắn để kiểm tra bất động sau ngã 30 giây.

## Diễn giải và việc còn lại

**Chưa đạt yêu cầu replay báo đúng cả 2 clip: hiện 1/2 clip có cảnh báo.** Điều này không phủ nhận hai cảnh báo đã gửi trong lần chạy live. `ClipRecorder` thu nhỏ/nén ảnh và lấy mẫu 5 FPS, giữ khoảng 3 giây trước và sau sự kiện; replay khởi tạo tracker mới từ đầu clip. Đầu vào và lịch sử của replay khác lần chạy trực tiếp. Chưa tách riêng được mức ảnh hưởng của từng khác biệt.

Trước khi sửa ngưỡng phát hiện, cần xử lý/đánh giá mất liên kết track tại pha ngã của clip đầu, đồng thời chạy lại các clip sinh hoạt để kiểm tra báo nhầm. Không đánh dấu đạt 2/2 từ ảnh Telegram và không coi 2 clip này là tập nghiệm thu độc lập sau khi dùng để chỉnh thuật toán.

## Bằng chứng

- Kết quả, checksum video/model: `data/clipfall-review-20261026/replay/summary.json`.
- Log theo frame: hai file `.jsonl` cùng thư mục replay.
- Ảnh mẫu: `data/clipfall-review-20261026/first.jpg` và `second.jpg`, đọc từ trái sang phải, trên xuống dưới, cách nhau 0,5 giây.
- Không thay thuật toán, model hoặc cấu hình vận hành trong lượt kiểm tra này.
