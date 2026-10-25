# Chấm nghiệm thu V2 theo timeline.md

Ngưỡng: ngã ≥95%; bất động sau ngã ≥75% (ít nhất 15/20), chờ 30 giây; báo nhầm tổng ≤1/24 giờ; không báo lặp; UNKNOWN ≤10% person-time; FPS ≥5 từng phút; p95 nhận frame → kết quả ≤200 ms; p95 xác nhận → Telegram chấp nhận ảnh ≤5 giây. Giữ phép chạy bền 72 giờ riêng. Xem [tiến độ](../timeline.md).

`scripts/evaluate_v2.py` chỉ đọc nhãn/replay/runtime và ghi báo cáo mới; không mở camera, DB hoặc Telegram. Công cụ yêu cầu ít nhất **20 sự kiện mỗi loại** để đánh dấu tỷ lệ đạt mục tiêu là PASS; tỷ lệ dưới ngưỡng vẫn báo FAIL quan sát được dù mẫu ít. Đây là quy mô tối thiểu kỹ thuật, không bảo đảm thống kê độ nhạy thực tế.

## Khóa dữ liệu và chạy replay

Giữ nguyên buổi quay trong cùng tập; dữ liệu đã dùng sửa thuật toán là development. Test độc lập cần phù hợp góc lắp, có ngày/đêm và ca sinh hoạt. Khóa nhãn, quy mô, cấu hình/model trước khi mở test. Không cố ngã thật; dùng nguồn phù hợp hoặc mô phỏng an toàn, giữ rõ giới hạn.

```powershell
.venv\Scripts\python -m scripts.replay_v2 <video1> <video2> --output data/v2-test-run
```

Chọn output mới. Summary lưu rule/model version, SHA-256 từng video; JSONL lưu các mẫu/track. Video đổi kích thước giữa chừng cần bản sao giải mã ổn định giữ PTS trước replay. Các bản sao C6N có sẵn tại `data/v2-fix-20261025/c6n-normalized/`, đã đối chiếu frame/PTS với gốc. Replay chỉ bỏ mẫu PTS trùng, không tự tạo thời gian cho chuỗi timestamp hỏng.

Đối chiếu hình để ánh xạ từng track với người thật p1/p2. Không dùng track ID làm danh tính thật. Khi replay lại, ID đổi nên cần cập nhật ánh xạ; không sửa onset/đổi người để khớp kết quả model.

## Cấu trúc nhãn

Ví dụ cho clip **giả định dài 60 giây**, không phải bằng chứng có sẵn:

```json
{
  "split": "development", "independent": false, "labels_locked": false,
  "rule_version": "geometry-3",
  "clips": [{
    "id": "example", "duration_seconds": 60,
    "source_sha256": "thay-bang-sha256-trong-summary-json",
    "track_people": {"track-ref-da-doi-chieu-bang-hinh": "p1"},
    "monitoring": [[0, 60]],
    "observations": [{"person_id": "p1", "start": 0, "end": 60}],
    "events": [
      {"id": "fall-1", "kind": "suspected_fall", "person_id": "p1", "start": 8, "end": 59},
      {"id": "still-1", "kind": "suspected_inactivity", "person_id": "p1", "start": 9, "end": 59, "fall_event_id": "fall-1"}
    ]
  }]
}
```

- `id` là stem video/JSONL; mọi clip replay phải có nhãn, không bỏ clip thất bại khỏi báo cáo.
- `monitoring` là khoảng giám sát hợp lệ, không chồng và không gồm pause/ngoài lịch.
- `observations` là thời gian **người thật trong ROI**, dù pipeline UNKNOWN/mất track. Khoảng của cùng người không chồng nhau. Không lấy model làm ground truth.
- Fall start là bắt đầu chuyển động ngã; end là kết thúc đợt/phục hồi. Inactivity start là bắt đầu khoảng ít chuyển động liên tục sau ngã; mốc đủ thời lượng là start +30 giây, cần nhãn hiện diện liên tục đủ 30 giây. `fall_event_id` chỉ tới lần ngã cùng người/cùng clip.
- Dùng giây trên video; không lấy UTC replay làm UTC camera. Khoảng sự kiện là `[start, end)`.

Ghi mọi ca bất động dự kiến vào mẫu số, kể cả ca pipeline bỏ sót ngã. Chấm hai loại riêng; một cảnh báo bất động đúng vẫn được ghi nhận nếu thông báo ngã bên ngoài bị tắt, không phụ thuộc việc gửi thông báo ngã.

## Chấm và diễn giải

```powershell
.venv\Scripts\python -m scripts.evaluate_v2 data/labels.json --replay data/v2-test-run --output data/v2-test-acceptance.json
```

Thêm `--runtime data/<thu-muc-log-van-hanh>` khi có summary.json và status.jsonl cùng định dạng diagnostic. Cảnh báo ghép một-một theo clip/người/loại trong tối đa 5 giây sau mốc cần báo, trước hết đợt. Sai người/loại, quá trễ hoặc dư là không ghép; sự kiện không ghép là bỏ sót. Báo thêm cùng đợt tính báo lặp. Bất động trước mốc 30 giây FAIL riêng.

Person-time hợp lệ dùng đúng track → người, quality VALID và state khác UNKNOWN. Mất mẫu/track/gap giảm thời gian hợp lệ; một mẫu đại diện tối đa 1 giây, mẫu cuối tối đa 0,2 giây. Hai track cùng người không cộng gấp đôi. Giờ giám sát cũng không tự cộng khoảng không có mẫu. Đây là ước lượng theo lưới replay, cần nhãn/PTS đủ chính xác trước nghiệm thu.

Exit code: **0 PASS**, **2 FAIL/NEEDS_WORK**, **1 dữ liệu/lệnh sai**. Từ chối ghi đè output. Dữ liệu phát triển, nhãn chưa khóa, sai checksum/version hoặc thiếu thời lượng không thể thành PASS tổng thể. `data/v2-timeline-20261025/development-labels.json` chỉ có onset sơ bộ (~±0,5 giây), thiếu person-time và 20 ca bất động; không coi latency từ bộ này là nghiệm thu.

## Vận hành và Telegram

```powershell
.venv\Scripts\python -m scripts.check_v2_live --seconds 180 --output data/v2-live-new
.venv\Scripts\python -m scripts.check_v2_live --seconds 259200 --output data/v2-soak-new
```

Chỉ chạy khi app đã dừng; cùng instance lock ngăn reader song song. Diagnostic dùng config/DB riêng, giữ camera/ROI/lịch, bật V2 trong bản sao. **Telegram luôn được thay bằng hàm cục bộ**. Lệnh 180 giây không tự chạy 72 giờ. File STOP trong output dừng sớm, log được ghi/flush liên tục; không tự khởi động app thật sau đó.

FPS lấy từ tăng processed_frames qua cửa sổ đủ 60 giây sau khi có frame V2 đầu tiên. Độ trễ dùng **giá trị lớn nhất của p95 từng cửa sổ**, nghiêm hơn p95 gộp; không tính p95 của các p95 để giả số đo toàn đợt.

Log phải bắt đầu trong 5 giây đầu, không có khoảng trống polling quá 5 giây, và mốc cuối cách summary không quá 30 giây (cho shutdown). Summary khai 72 giờ nhưng chỉ có vài phút log không thể PASS chạy bền.

App thật cung cấp `telegram_confirmation_samples`, `telegram_confirmations_tracked`, `telegram_confirmations_acked`, `telegram_confirmation_p95_ms`. Timer từ trước ghi ảnh/event đến API trả thành công, gồm outbox/retry. Event phục hồi sau restart thiếu monotonic đáng tin không được bịa latency. Counter/latency giữ bộ nhớ giới hạn, cần thu log theo thời gian. Chỉ xét PASS Telegram khi đo gửi thật ít nhất 20 xác nhận, tất cả được API chấp nhận, p95 cửa sổ ≤5 giây. API chấp nhận không chứng minh điện thoại phát âm thanh/người đã đọc.

Không dùng sent/counter trong diagnostic làm bằng chứng gửi mạng. Gửi TEST ra chat cần người dùng cho phép rõ ràng; đợt này chưa gửi. Chạy đủ 72 giờ không thay bộ sự kiện có nhãn hoặc kiểm thử khôi phục/bảo toàn dữ liệu của planv2.md.
