# Thử 16 video bổ sung trong tesst — 2026-10-25

Đã chạy baseline V2 hiện tại trên `tesst/01.mp4` đến `tesst/16.mp4`, không thay model, cấu hình hay ngưỡng. Sáu clip đầu cùng nhiều clip khác có cùng phòng/người; chưa xác minh nguồn và quan hệ buổi quay, không mặc định coi 16 clip là 16 sự kiện độc lập để tính recall nghiệm thu. Clip Hikvision đã có báo cáo riêng tại `fall-video-test-2026-10-25.md`, không chạy lại trong đợt này.

## Phương pháp

RTMO-s ONNX 640 SHA-256 `d0703d40d19f3921da51ae725402d5fdae4d2478c7442072d3101bd396f370d8`, DirectML, rule geometry-1, pose confidence 0,1, replay theo PTS ở 5 mẫu/giây, toàn khung hình (không áp ROI C6N và không crop RGB-right). Không mở camera, SQLite hoặc Telegram.

Kiểm tra 2640 frame giải mã, PTS tăng nghiêm ngặt trong từng clip. Kích thước cố định: 13–15 là 640×480, còn lại 1280×720. Xem ảnh mẫu ở 8 thời điểm mỗi file: có chuyển động từ đứng/ngồi xuống sàn rồi nằm; chưa gán nhãn chính thức thời điểm bắt đầu/ngã xong theo từng người.

Phép giải mã FFmpeg ban đầu báo DTS trùng ở null output do time base của encoder/muxer, dù PTS đầu vào tăng. Đã đối chiếu lại với `-fps_mode passthrough -enc_time_base 1:1000000`: toàn bộ 16 file giải mã exit 0, không lỗi/cảnh báo. Đây là chẩn đoán lệnh kiểm tra, không sửa timestamp hay video gốc.

## Kết quả baseline

Replay tổng cộng **453 mẫu, chỉ hai clip có suspected_fall**:

| Video | Mẫu xử lý | Cảnh báo nghi ngã trên timeline clip |
|---|---:|---|
| 01 | 35 | Không |
| 02 | 32 | Không |
| 03 | 30 | Không; từng vào SUSPECTED |
| 04 | 25 | Không |
| 05 | 30 | Không; từng vào SUSPECTED |
| 06 | 29 | Không; từng vào SUSPECTED |
| 07 | 26 | Không |
| 08 | 22 | **1 tại 1,808 giây** |
| 09 | 23 | Không; từng vào SUSPECTED |
| 10 | 23 | Không |
| 11 | 31 | **1 tại 2,400 giây** |
| 12 | 35 | Không; từng vào SUSPECTED |
| 13 | 22 | Không |
| 14 | 29 | Không |
| 15 | 30 | Không |
| 16 | 31 | Không; từng vào SUSPECTED |

SUSPECTED là trạng thái ứng viên nội bộ, **chưa phải cảnh báo được xác nhận**. Tổng 164 mẫu không có track hoặc toàn UNKNOWN; không dùng con số này làm tỷ lệ mất pose trên người thật khi chưa có nhãn hiện diện.

Không có suspected_inactivity; tất cả clip dưới 7 giây, không đủ kiểm tra timer 30 giây sau ngã. Thời điểm cảnh báo ở bảng là PTS của quyết định, không phải latency so với ground truth hoặc thời gian Telegram.

## Các hạn chế xác định được

- Có **95 lượt track UNKNOWN vì overlapping_people**, 7 lượt vì low_detection_score (đếm lượt track, khác số mẫu). Không tự diễn giải mọi overlapping_people là người thật chồng lấp.
- Đã đối chiếu ảnh `07.mp4` tại PTS 2,416 giây: chỉ thấy một người nằm nhưng pipeline có hai bbox/track phủ lên cùng người, cả hai bị UNKNOWN. Ví dụ này xác nhận bbox/track trùng có thể kích hoạt nhầm cơ chế chặn chồng lấp và làm mất lịch sử. Không khẳng định nó giải thích mọi clip bỏ sót.
- Một số clip đã vào SUSPECTED nhưng chưa xác nhận; còn cần phân tích từng chuỗi pose, chuyển động và quality trước khi chọn sửa. Các clip 13–14 không có lượt UNKNOWN trong track đã ghi nhưng vẫn không cảnh báo: vấn đề không chỉ ở quality gate.
- Kết quả hiện tại không đạt yêu cầu một baseline đáng tin cậy trên bộ ví dụ này. Tỷ lệ clip có cảnh báo 2/16 **không phải accuracy/recall nghiệm thu** vì chưa có nhãn thời gian/danh tính, ghép sự kiện và tập độc lập.

## Bằng chứng và bước tiếp theo

`data/tesst-batch-20261025/` có `inventory.json` (SHA-256, decode/PTS), `decode-verified.json`, 4 contact sheet, `diagnostics.json`, ảnh `07-result.jpg` (bbox trùng), `08-result.jpg`/`11-result.jpg` (cảnh báo), và `replay/summary.json` cùng timeline từng mẫu. Video gốc giữ nguyên.

Nên ưu tiên xem lại bbox trùng trước tracking/quality và feature xác nhận ngã, giữ nguyên bảo vệ khi có nhiều người thật. Sau sửa phải so với các clip sinh hoạt C6N để kiểm tra tăng báo nhầm. Bộ 16 clip đã xem kết quả nên dùng phát triển/hồi quy; cần bộ độc lập để nghiệm thu sau chỉnh sửa. Lượt này chỉ kiểm tra, chưa sửa thuật toán hoặc tuyên bố V2 hoàn thành.
