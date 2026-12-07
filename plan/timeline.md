# Camera Guard V2 — tiến độ và ngưỡng nghiệm thu

Cập nhật 2026-10-26. Người dùng chốt **bất động sau ngã ≥75%, ít nhất 15/20 tình huống**. Phát hiện ngã vẫn ≥95%. Baseline hiện tại `geometry-3`; **chưa hoàn thành nghiệm thu V2**.

## Cập nhật kiểm thử thực tế 2026-10-26

- [x] Tăng clip sự kiện ngã/bất động mới lên khoảng **45 giây** (5 giây trước + 40 giây sau cảnh báo); tải MP4 trên web khi clip hoàn tất. Clip cũ giữ nguyên; cần khởi động lại ứng dụng để nạp code mới. Clip có thể thiếu đoạn khi camera/reset hoặc chạm giới hạn tài nguyên; cảnh báo ảnh không chờ tạo clip.
- [x] Người dùng xác nhận đã thử ngã thật và hệ thống hoạt động ổn.
- [ ] Kiểm thử bất động thực tế: người dùng báo đã nằm đủ 30 giây nhưng không nhận cảnh báo nghi bất động. Kiểm tra cấu hình ngày 26/10 thấy `inactivity_enabled: true`, `inactivity_seconds: 10`; DB vận hành chưa có `suspected_inactivity`. Chưa có video/log pose đủ dài của lần thử để xác định nguyên nhân; cần đối chiếu tư thế nằm, motion, track và các lần reset timer. Ngưỡng nghiệm thu vẫn là 30 giây; không coi cấu hình thử 10 giây là đạt nghiệm thu.
- [x] Ảnh chụp Telegram người dùng cung cấp cho thấy đã nhận hai cảnh báo **Nghi té ngã · Camera C6N (c6n)** ngày 26/10/2026: **03:10:46**, mã `60510284c26c47258b5e77f43362e0a1`; **03:11:54**, mã `62bb4414fc7e459b9d5aaa3e4655e754`. Đây là bằng chứng nhận cảnh báo thật; chưa đủ để tính p95 độ trễ gửi Telegram hoặc xác nhận bất động sau ngã.
- [ ] Hệ thống phải cảnh báo ngã đúng trên **cả 2 clip trong `clipfall/`**. Replay `geometry-3` ngày 26/10 hiện chỉ **1/2 có cảnh báo**: `60510284c26c47258b5e77f43362e0a1.mp4` vào SUSPECTED rồi mất track, không cảnh báo; `62bb4414fc7e459b9d5aaa3e4655e754.mp4` báo `suspected_fall` ở giây 3,4. Chưa đạt yêu cầu replay 2/2; xem [báo cáo](docs/clipfall-review-2026-10-26.md). Hai clip đều dài 5,8 giây, không đủ kiểm tra bất động 30 giây.

Kết quả thử thực tế trên bổ sung cho lần đo camera timeout ngày 2026-10-25; các số liệu và điều kiện nghiệm thu còn thiếu bên dưới vẫn cần hoàn tất.

## Ngưỡng đã chốt

| Tiêu chí | Mục tiêu | Tình trạng hiện tại |
|---|---|---|
| Phát hiện ngã | ≥95% đúng người; UNKNOWN vẫn tính bỏ sót | 14/17 clip phát triển có cảnh báo; còn bỏ sót 09/13/14 |
| Độ trễ nghi ngã | p95 ≤3 giây, không lần nào quá 5 giây từ bắt đầu ngã | Nhãn onset hiện chỉ sơ bộ; chưa nghiệm thu |
| Bất động sau ngã | ≥75%, tối thiểu 15/20; không báo trước 30 giây hợp lệ, p95 thêm ≤5 giây | 20 ca pose tổng hợp kiểm thử timer đã qua; chưa có 20 sự kiện thực đủ dài |
| Báo nhầm | Tổng hai loại ≤1/24 giờ hợp lệ, ≤3 trong 72 giờ | 0 cảnh báo trên 6 clip sinh hoạt (~7,5 phút); chưa đủ giờ |
| Báo lặp | 0 trong cùng đợt ở ứng dụng | Không lặp trên bộ phát triển/test FSM; chưa nghiệm thu độc lập |
| Thiếu dữ liệu | UNKNOWN/mất track ≤10% thời gian có người trong ROI theo nhãn | Chưa đủ nhãn hiện diện/từng người để tính mẫu số |
| Hiệu năng | ≥5 FPS mỗi cửa sổ 60 giây; p95 nhận frame → kết quả ≤200 ms | Phép thử mới 3 phút nhận 0 frame do camera timeout |
| Telegram | p95 xác nhận → máy chủ Telegram chấp nhận ảnh ≤5 giây, mạng bình thường | Đã có đo thời gian gồm lưu ảnh/outbox/retry; chưa đo gửi thật mới |
| Ổn định | 72 giờ không crash, không mất/hỏng dữ liệu | Công cụ đã hỗ trợ log 72 giờ với RAM giới hạn; chưa chạy đủ |

## Phần mềm đã hoàn thành trong đợt này

- [x] Xử lý khung trùng bằng bbox/khớp; vẫn chặn hai người thật chồng lấp.
- [x] Bổ sung ngã theo chuyển tư thế và dịch chuyển ngang, không bắt buộc hông đi xuống trên ảnh.
- [x] Sửa ByteTrack đã giữ track nhưng bước ghép bbox lại loại pose lúc ngã. Chỉ cứu một cặp duy nhất đã được tracker xác nhận ở frame hiện tại, không dùng bbox dự đoán lúc mất hình.
- [x] Chạy 17 video tesst và 6 clip sinh hoạt qua model thật: **14/17 có cảnh báo**, tăng từ 13/17; 0 cảnh báo trên 6 clip sinh hoạt.
- [x] Kiểm thử timer **30 giây** trên **20 chuỗi pose tổng hợp** với kích thước/vị trí/FPS khác nhau; không tính chúng thành 20 video nghiệm thu.
- [x] Công cụ chấm đúng người/loại/thời gian một-một, tính bỏ sót, báo lặp, báo sớm, UNKNOWN person-time và ngưỡng 95%/75%.
- [x] Không cho PASS khi thiếu dữ liệu độc lập, nhãn chưa khóa, checksum/version sai, thiếu ca bất động hoặc giờ đo.
- [x] Đo xác nhận trước ghi ảnh → Telegram API chấp nhận ảnh, gồm chờ outbox/retry; gửi giả lập không thể tính PASS gửi mạng.
- [x] Chẩn đoán hỗ trợ 72 giờ, ghi log liên tục ra đĩa; không tích lũy toàn bộ status/resources trong RAM. STOP dừng sớm và giữ log.
- [x] Thử live 3 phút và kiểm tra TCP RTSP: **timeout, 0 frame V2**. Không gửi Telegram thật hoặc thay DB/config vận hành.
- [x] **166 pytest passed**, Node ROI checks và `pip check` đạt; một cảnh báo deprecation Starlette/httpx có sẵn.

## Việc còn chặn nghiệm thu

- [ ] Đạt ngã ≥95% trên tập độc lập; không loại 09/13/14 chỉ để tăng tỷ lệ.
- [ ] Khóa nhãn theo người, onset/kết thúc, thời gian trong ROI và ánh xạ track → người; onset phát triển hiện sơ bộ (~±0,5 giây).
- [ ] **20 sự kiện bất động sau ngã độc lập đủ dài, đạt ≥15/20** trên toàn bộ ca, kể cả ca mất phát hiện ngã trước đó. Không yêu cầu ngã thật.
- [ ] Bộ test có ngày/đêm, góc lắp dự kiến và các ca bình thường; tesst đã dùng phát triển chỉ dùng hồi quy.
- [ ] Nhãn person-time để kiểm tra UNKNOWN ≤10%; không lấy ít cảnh báo do thiếu pose làm kết luận tốt.
- [ ] Kết nối lại camera để đo FPS/latency bản mới và chạy đủ 72 giờ.
- [ ] Đo Telegram thật khi mạng bình thường; sent trong DB diagnostic không phải gửi mạng thành công.
- [ ] Các kiểm thử phát hành/rollback/điện thoại/khôi phục còn lại trong planv2.md M7.

## Bằng chứng và cách tiếp tục

- [Hướng dẫn chấm nghiệm thu](docs/v2-acceptance.md) và [hồ sơ triển khai](docs/v2-implementation.md).
- Replay: `data/v2-timeline-20261025/replay/`; ảnh cảnh báo `confirmed-events.jpg`.
- Nhãn sơ bộ: `data/v2-timeline-20261025/development-labels.json`; chưa phải test độc lập đã khóa.
- Báo cáo: `data/v2-timeline-20261025/acceptance-current.json`: **FAIL** ngưỡng ngã trên bộ phát triển; các mục thiếu dữ liệu là NEEDS_WORK.
- Live: `data/v2-timeline-live-20261025/`: 181,719 giây, 0 frame; TCP RTSP timeout. `completed` chỉ nghĩa công cụ kết thúc, không phải PASS camera.

Không gọi V2 hoàn thành chỉ vì test phần mềm đã qua hoặc ngưỡng bất động được giảm xuống 75%.
