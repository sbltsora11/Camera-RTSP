# Kiểm tra video C6N ngày 2026-10-25

Đã kiểm tra 7 file tại `data/benchmark/c6n/`: đọc metadata, giải mã toàn bộ bằng OpenCV và FFmpeg, kiểm tra PTS/kích thước từng frame bằng ffprobe và xem ảnh mẫu theo timeline. Không mở camera, chạy model, tạo event/Telegram hoặc sửa file gốc. Sáu file đầy đủ có tổng thời lượng khoảng 450 giây (7,5 phút); một bản đi lại cũ bị cắt. Đây là dữ liệu phát triển một buổi ban ngày, chưa phải tập test độc lập.

## Kết quả từng clip

| Clip | Thời lượng / frame giải mã | Quan sát và quyết định |
|---|---|---|
| day-s01-framing | 30,067 giây / 452 | Có người ngồi thấp rồi đứng lên, tiến gần và ra khỏi hình; dùng kiểm tra góc, không phải chuỗi đi lại đầy đủ. Gần camera bị cắt đầu/thân. |
| day-s01-walk-roi | Chỉ giải mã tới PTS 10,8 giây / 164 | Metadata còn recording, file bị cắt; FFmpeg báo File ended prematurely dù exit code 0, container vẫn khai 60 giây. Loại khỏi tập đánh giá; giữ nguyên file. |
| day-s01-walk-roi-02 | 60,066 giây / 902 | Có đi qua lại, gần/xa, ra/vào hình. Dùng được làm ca bình thường; đánh dấu những đoạn cơ thể bị cắt hoặc ngoài ROI. |
| day-s01-sit-down-01 | 60,066 giây / 902 | Có nhiều lần ngồi/đứng, useful làm ca âm cho ngã. Một số đoạn đứng gần bị cắt đầu; lúc ngồi chân có thể ngoài ROI hiện tại. |
| day-s01-bend-pickup-01 | 60,066 giây / 902 | Dù metadata interrupted, toàn bộ video giải mã không lỗi. Có cúi/nhặt đồ và đoạn cuối hạ người ngồi thấp; gán nhãn theo hành động thực, không coi mọi đoạn là cúi. Không cần quay lại chỉ vì trạng thái interrupted. |
| day-s01-sit-still-01 | 120,061 giây / 1800 | Có người vào ghế rồi ngồi sử dụng điện thoại, cử động nhẹ. Dùng ca bình thường sau xử lý đổi độ phân giải. |
| day-s01-lie-rest-01 | 120,063 giây / 1800 | Nằm tựa/ngả trong võng, có cử động. Góc camera khác nhóm ghế; võng/bàn che cơ thể, không thấy toàn thân rõ. Hữu ích kiểm tra nằm nghỉ bị che, chưa thay ca nằm toàn thân trên sàn/giường. Cần ROI riêng cho góc này. |

Sáu file đầy đủ giải mã FFmpeg không báo lỗi. Kích thước đầu clip: framing/walk/sit_down là 2304×1296; bend/sit_still/lie_rest khai 1280×720. Tất cả khai 15 FPS.

## Hai vấn đề trước khi replay V2

1. **Đổi độ phân giải trong hai clip dài.** ffprobe từng frame xác nhận sit_still đổi từ 1280×720 (129 frame) sang 2304×1296 (1671 frame), frame đầu kích thước mới có PTS 8,661 giây; lie_rest đổi sau 267 frame, frame mới PTS 17,864 giây (1533 frame). OpenCV trong môi trường này vẫn trả ảnh kích thước cũ nhưng lặp hình từ trước điểm đổi. Không dùng kết quả motion/bất động từ cách decode này. FFmpeg giải mã đúng hình sau điểm đổi; ảnh ở giây 20 và 100 khác nhau, OSD tiếp tục chạy. Không kết luận camera bị đóng băng từ ảnh OpenCV.
2. **PTS đầu clip trùng.** Cả 7 file đều có hai frame đầu PTS 0,000, sau đó 0,067/0,133/...; OpenCV và ffprobe cùng xác nhận. `scripts/replay_v2.py` hiện yêu cầu PTS tăng nghiêm ngặt nên sẽ từ chối frame thứ hai. Chưa chạy model; cần xử lý bản sao/đường đọc để bỏ mẫu trùng theo timestamp, giữ timeline thực, trước khi replay. Không đổi timestamp thành thời gian máy xử lý.

Phần hướng dẫn trước đây chỉ dựa metadata đã chưa phát hiện được đổi độ phân giải giữa clip. Metadata đầu stream không chứng minh toàn bộ clip cùng kích thước. File `freeze-check.json` trong output chỉ ghi hành vi bộ đọc OpenCV, **không phải bằng chứng nguồn camera đứng hình**; xem `native-dimensions.json` và `independent-freeze-check.json` để diễn giải đúng.

## ROI và dữ liệu còn thiếu

ROI lưu trong mọi clip là x=0,2741..0,5353, y=0,3047..0,9899. Ảnh mẫu có overlay vàng cho thấy nhiều tư thế ghế/gần camera nằm ngoài một phần ROI. Replay toàn ảnh chỉ kiểm tra hình học/pose, không thay kiểm tra theo ROI thật. Clip võng đổi góc nên không mặc định tái sử dụng ROI cũ. Chưa thay cấu hình ứng dụng.

Chưa có nhãn từng người/mốc hành động, ca ngã, bất động sau ngã, ban đêm, nhiều người. Ca che khuất riêng được người dùng yêu cầu bỏ qua; sự che cơ thể trong clip võng không thay đủ kịch bản đó. Chưa có thống kê báo nhầm/bỏ sót hoặc độ trễ cảnh báo. Toàn bộ buổi s01 nên giữ cùng tập phát triển/validation; không chia frame sang tập test độc lập.

## Bằng chứng cục bộ

`data/benchmark/c6n-review-20261025-071531/` chứa inventory, SHA-256 file gốc, báo cáo kích thước từng frame, kiểm tra timestamp/hình lặp và contact sheet. Hai contact sheet hậu tố `-ffmpeg.jpg` là bản đối chiếu đúng cho sit_still/lie_rest; ảnh OpenCV của hai clip chỉ đúng trước lúc đổi kích thước. Các ảnh là mẫu rải theo thời gian, chưa phải xem và gán nhãn thủ công mọi frame.

Tiếp theo: giữ nguyên video gốc, chuẩn bị bản sao kích thước cố định và timestamp hợp lệ để replay; ghi nhận góc/ROI riêng cho clip võng, rồi gán nhãn ca bình thường và đo báo nhầm. Chưa cần yêu cầu quay lại toàn bộ.
