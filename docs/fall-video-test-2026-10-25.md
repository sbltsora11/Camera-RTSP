# Thử video ngã trong tesst — 2026-10-25

Input: `tesst/falling down detection by Hikvision AI camera.mp4`, SHA-256 `cb650a6fe99ca1ffa7c714e062977411fb63f516427c9345e93758be6bd6401a`. Một clip có cảnh người đi vào rồi ngã/ngả xuống sàn khoảng giây 16–17, nằm vài giây và đứng dậy. Tên file cho biết nội dung demo Hikvision; nguồn gốc, nhãn và điều kiện ghi chưa xác minh. Các đường vùng xanh/đỏ có sẵn trong video không phải cảnh báo Camera Guard.

## Cách thử

Dùng nguyên video, không crop RGB-right. Chạy `scripts.replay_v2` với model RTMO-s 640 hiện tại, DirectML, rule geometry-1, confidence pose 0,1 và lấy mẫu theo PTS ở 5 mẫu/giây. Toàn khung hình, không áp ROI của C6N. Không thay model/rule/ngưỡng, không mở RTSP, SQLite hoặc Telegram.

```powershell
.venv\Scripts\python -m scripts.replay_v2 "tesst/falling down detection by Hikvision AI camera.mp4" --output data/tesst-review-20261025/replay
```

Output trên đã tồn tại: khi chạy lại chọn tên output mới.

## Kết quả

**Baseline hiện tại không phát hiện lần ngã quan sát được trong clip này**: không có suspected_fall và không có suspected_inactivity. Không coi lần thử này là PASS.

- Container dài 24,474 giây; video H.264 1188×720, FPS khai báo 340/27 (~12,59). Giải mã đủ 306 frame, PTS video 0..24,2206 giây tăng nghiêm ngặt, FFmpeg không lỗi. Chênh lệch thời lượng container/video có thể bao gồm audio; không dùng riêng duration container làm độ dài timeline video.
- Replay xử lý 122 mẫu, tổng 79 pose, 2 track fragment, 40 lượt track NORMAL và 7 UNKNOWN; 0 cảnh báo. 85 mẫu không có track hoặc toàn UNKNOWN bao gồm khoảng đầu/cuối không có người, **không phải tỷ lệ mất pose khi có người**. Hai track fragment không tự chứng minh có hai người hoặc hai lần đổi ID; có mẫu trùng bbox trên cùng người.
- Tại 16,200 giây: low_detection_score → UNKNOWN, xóa lịch sử pose. Tại 16,438 giây: dữ liệu hợp lệ trở lại nhưng chưa có mẫu trước để tính motion.
- Sau đó torso chuyển sang nằm: tại 17,074 giây angle ~55,50°, aspect ~1,078, nhưng vận tốc hông dọc ảnh chỉ ~0,077 chiều cao người/giây; tại 17,232 giây angle ~69,44°, vận tốc ~0,032. Nhánh nghi ngã cần vận tốc ≥0,4, nhánh nằm cần tín hiệu ban đầu ≥0,6; các mẫu này không đáp ứng nên FSM không vào SUSPECTED.
- Điều này cho thấy hạn chế của baseline dựa nhiều vào chuyển động hông theo trục dọc ảnh với góc nhìn này, cộng gián đoạn confidence gần lúc bắt đầu. Chưa làm ablation nên không khẳng định chỉ một thay đổi sẽ khắc phục được.
- Clip chỉ nằm vài giây và không có fall confirmed; không đủ kiểm tra bất động sau ngã mặc định 30 giây. Không diễn giải việc không có cảnh báo bất động là lỗi độc lập trên clip này.

Ảnh đối chiếu và log: `data/tesst-review-20261025/`, gồm input.json, verification.json, fall-diagnostics.jpg và replay/*.jsonl/summary.json. Contact sheet ban đầu dùng chỉ số frame/FPS làm nhãn thời gian xấp xỉ; ảnh fall-diagnostics dùng PTS thực và là bằng chứng chính quanh lần ngã. Video gốc không đổi.

## Hướng tiếp theo

Nếu sửa phát hiện ngã, cần xem lại feature chuyển động/tư thế cho góc nhìn thay vì chỉ hạ ngưỡng cho riêng clip. Giữ clip này làm ca hồi quy phát triển và kiểm tra đồng thời các ca ngồi/cúi/nằm nghỉ C6N để tránh tăng báo nhầm; dành video/buổi khác làm test độc lập. Lượt này chỉ kiểm tra, chưa sửa thuật toán. Một clip demo không thay nghiệm thu chất lượng toàn bộ V2 hoặc trên camera C6N.
