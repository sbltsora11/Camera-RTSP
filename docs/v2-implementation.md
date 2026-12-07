# V2 baseline thử nghiệm — 2026-10-24

Đã triển khai phần mềm M2–M4 và luồng tích hợp M6. **Chưa PASS nghiệm thu thực địa M7**. Người dùng yêu cầu bỏ qua phần đo độ trễ nguồn và tiếp tục V2; ghi nhận là ngoại lệ phát triển, không có số đo hoặc PASS giả. Các giới hạn chất lượng còn được giữ rõ trong báo cáo này. M5 học sâu là tùy chọn và chưa triển khai.

**Cập nhật 2026-10-25:** baseline hiện tại là `geometry-2`, thêm xử lý pose/bbox trùng và tín hiệu ngã theo chuyển tư thế/dịch chuyển hông ngang, cùng tư thế sàn có gối quan sát được. Replay video thật có cảnh báo ở 13/17 clip tesst (trước 2/17), không có cảnh báo trên 6 clip sinh hoạt C6N; vẫn bỏ sót 09/12/13/14. Các quy tắc và phép đo ngày 24 bên dưới là lịch sử geometry-1; xem [báo cáo geometry-2](v2-geometry-2-2026-10-25.md) cho logic và giới hạn hiện tại. Chưa PASS nghiệm thu.

## Phần đã có

Cập nhật theo `timeline.md`: bản hiện tại **geometry-3**, sửa ghép bbox sau ByteTrack; clip 12 đã có cảnh báo, tổng **14/17**, còn bỏ sót 09/13/14; 0 cảnh báo trên 6 clip sinh hoạt. Người dùng chốt bất động ≥75% (15/20). Đã có [công cụ chấm nghiệm thu](v2-acceptance.md), counter xác nhận → Telegram và log diagnostic giới hạn RAM tới 72 giờ. Phép thử mới 3 phút nhận 0 frame do TCP RTSP timeout; chưa PASS, không gửi Telegram thật. Những phép đo ngày 24 và bản geometry-2 bên trên là lịch sử; [timeline](../timeline.md) ghi trạng thái mới nhất.

| Thành phần | Hành vi |
|---|---|
| Pose | RTMO-s 640, DirectML, toàn ảnh, tách khỏi detector V1 |
| Tracking | ByteTrack từ supervision 0.26.1; bbox score tách keypoint score; khóa theo camera/phiên/track |
| Chất lượng | Mask COCO17; kiểm tra tọa độ/confidence, vai/hông, bbox, hình học torso, nhảy keypoint và pose chồng lấp |
| Lịch sử | Cửa sổ 3 giây, tối đa 150 mẫu/track; tọa độ gốc, chuẩn hóa, confidence/mask, UTC và sample time |
| Té ngã | Chuyển động hông xuống nhanh cùng thay đổi góc thân; nhánh xác nhận chuyển động mạnh không bắt buộc chờ nằm yên |
| Bất động | Chỉ sau một chuyển động nghi ngã đã xác nhận và đủ dữ liệu nằm ít chuyển động trong 30 giây mặc định |
| FSM | NORMAL/SUSPECTED/CONFIRMED/RECOVERING/UNKNOWN; timer theo timeline mẫu; không báo lại cùng đợt |
| Clip | JPEG ring từ cùng reader; 5 giây trước và 40 giây sau cảnh báo (khoảng 45 giây), H.264 MP4 5 FPS, tối đa 640×360; encode riêng |
| Dữ liệu | Migration SQLite version 2, track/rule/model refs, clip status, phản hồi và thời gian phản hồi |
| Web/API | Công tắc riêng V1/V2/từng cảnh báo, chẩn đoán V2, lọc loại sự kiện, xem/tải clip, Báo đúng/Báo nhầm |
| Telegram | Nghi té ngã / Nghi bất động sau té ngã; ảnh vào outbox trước clip, giữ retry/timeout của V1 |

Không dùng tư thế nằm hoặc ít chuyển động đơn thuần làm dấu hiệu nguy hiểm. Người đã nằm khi bắt đầu quan sát, ngồi yên hoặc ngủ không tự khởi động timer bất động. Không suy luận bệnh lý hoặc ý định từ pose.

## Quy tắc baseline hiện tại

Các ngưỡng dưới đây là cấu hình phát triển trên dữ liệu mẫu đã xem, **không phải ngưỡng chất lượng đã khóa trước test độc lập**:

- Keypoint confidence ≥0,3, ít nhất 6 điểm hợp lệ gồm cả hai vai/hông. Detection score dưới 0,3 không dùng phân tích hành vi; ByteTrack vẫn có thể dùng detection thấp để liên kết.
- Pose nằm: góc torso với trục dọc ≥55°, tỷ lệ rộng/cao bbox ≥0,9. Trạng thái đứng trước đó có góc <35° trong lịch sử 3 giây.
- Nhánh chuyển động: góc ≥25°, thay đổi so với tư thế trước ≥25°, vận tốc hông xuống ≥0,4 chiều cao người/giây để nghi ngờ. Xác nhận chuyển động mạnh sau ≥0,15 giây khi góc ≥45°, vận tốc ≥0,8 và motion keypoint ≥0,5; hoặc xác nhận khi pose nằm giữ ≥0,4 giây sau tín hiệu nghi ngã. Nhánh nằm cần vận tốc ban đầu ≥0,6.
- Bất động sau ngã: motion ≤0,08 chiều cao người/giây trong tư thế nằm; timer chỉ cộng thời gian giữa các mẫu hợp lệ liên tiếp. Mất pose, gap >1 giây hoặc ra ROI xóa timer/chuyển UNKNOWN. Gap không phải hồi phục.
- Đứng lại hợp lệ ít nhất 2 giây và qua cooldown 10 giây mới mở đợt mới. Đổi ID không nối lịch sử giữa người; lâu không thấy track sẽ hết hạn.
- Duplicate/late sample bị bỏ qua. Reconnect có stream ID mới; thay cấu hình/ROI, pause hoặc thay đổi cảnh lớn reset lịch sử. Heuristic đổi cảnh chỉ bắt thay đổi mạnh, chưa bảo đảm phát hiện mọi PTZ chậm.

Online đặt mục tiêu lấy mẫu 6 FPS để có dư địa so với mốc 5 FPS khi camera có jitter; V1 vẫn có lịch riêng. Replay dùng 5 mẫu/giây trên video mẫu 30 FPS. Tất cả timer dùng sample time, không dùng tốc độ máy chạy replay.

## Clip, lưu trữ và bảo toàn V1

Ảnh ghi hoàn chỉnh trước transaction event/outbox. Clip thu/encode độc lập; pending/failed/expired không khiến gửi lại ảnh đã sent. Ring giới hạn 30 JPEG/8 MiB; tối đa 2 job chờ, mỗi job 250 frame/32 MiB, cộng một job đang encode. FFmpeg nhận JPEG nén thay vì tích lũy toàn bộ ảnh thô trong RAM. Encoder giới hạn kích thước frame và timeout 20 giây, dùng CPU 2 thread. Clip mất đoạn được đánh dấu; thiếu dữ liệu hoặc lỗi encoder không xóa sự kiện/ảnh. Không tự gửi clip Telegram.

Quota clip 512 MiB/7 ngày, kiểm tra sau encode và theo retention; media pending/sending được bảo vệ. File hoàn chỉnh được đổi tên trước khi ghi tham chiếu SQLite. Sau crash, clip pending chuyển failed khi khởi động đã có instance lock; file mồ côi dọn sau một giờ. Web chỉ phục vụ media qua xác thực và kiểm tra đường dẫn dưới data/clips; feedback có CSRF và không tự huấn luyện lại.

Migration từ schema 1 lưu bản `.pre-v2.sqlite3` trước thay đổi. Script `backup_v1.py` hỗ trợ cả schema 1/2 và rebase ảnh/clip khi restore vào thư mục mới. Test giữ được event/outbox/state V1 và clip/feedback V2; dữ liệu phát sinh sau snapshot ở nguồn được giữ nguyên. Binary V1 cũ không mở schema 2: quay về chế độ V1 bằng cách tắt V2 trong bản mới; chưa nghiệm thu quay về binary cũ hoặc đối soát dữ liệu mới sang DB cũ.

## Replay trên dữ liệu mẫu

Đợt cuối: `data/v2-replay-20261024-pts/`, 122 mẫu từ 5 clip, input RTMO 640. Replay lấy timestamp từ decoder `CAP_PROP_POS_MSEC`, kiểm tra hữu hạn/tăng liên tục và lấy mẫu theo mốc thời gian; không dựa vào tốc độ máy xử lý. Kết quả khớp đợt CFR trước tại `data/v2-replay-20261024-r3/`. Đây là dữ liệu phát triển đã dùng chọn logic, không phải test cuối.

| Clip | Cảnh báo nghi ngã | Thời điểm trên video | Frame không có track dùng được |
|---|---:|---:|---:|
| fall-01-cam0 | 1 | 3,4 giây | 11/27 |
| fall-01-cam1 | 0 | — | 22/27 |
| fall-02-cam0 | 0 | — | 10/19 |
| fall-02-cam1 | 1 | 2,2 giây | 2/19 |
| sit_down | 0 | — | 2/30 |

Hai cặp cam0/cam1 có thể là cùng lần thực hiện; **không gọi đây là recall 50% hay hai trong bốn sự kiện độc lập**. Chưa có mốc ground truth, nhãn danh tính/ngày đêm hoặc thời gian giám sát đủ dài để tính false alarm/giờ, miss rate, ID switch và latency phát hiện. Bản 480 cũng đã replay; không khắc phục các góc mất pose/track nên giữ 640. Các góc không đủ dữ liệu chưa được nghiệm thu. Thiếu clip ngồi/ngủ dài, cúi nhanh và nhiều người để đánh giá báo nhầm.

Unit tests có chuỗi nhanh/chậm, ngồi nhanh, cúi không tụt hông, nằm/ngồi yên 200 giây, ngã rồi bất động, hồi phục rồi ngã lần nữa, gap 15 giây, duplicate timestamp, hai người, confidence thấp, reconnect/đổi cảnh, lỗi GPU giả lập, auth/CSRF/media containment, migration/backup/restore và lỗi clip. Test tổng hợp không thay độ chính xác dữ liệu thực.

## Kiểm tra tích hợp C6N tại máy

Đợt cuối tại `data/v2-integrated-live-20261024-6fps/`: **120,890 giây**, V1 và V2 dùng DirectML qua cùng reader; chủ động restart FFmpeg một lần và phục hồi. **654 frame pose**, tương đương **5,41 FPS trên toàn đợt**; chẩn đoán sau frame đầu báo trung bình **5,7 FPS**, p95 nhận frame → kết quả **47 ms** trên tối đa 300 mẫu gần nhất. Không ghi nhận model error V1 hoặc V2 trong các lần polling. Có quan sát pose VALID; cuối đợt người ngoài ROI nên UNKNOWN là kết quả đúng theo điều kiện ROI, không phải nghiệm thu độ chính xác tư thế.

12 mẫu tài nguyên: RSS Python+FFmpeg tối đa **747,82 MiB**, VRAM toàn GPU tối đa **2.054 MiB**. Có một lần gửi ảnh được mô phỏng cục bộ; **không gửi Telegram thật**. Đây là phép thử tích hợp ngắn, chưa xác nhận bộ nhớ nhiều giờ, chất lượng cảnh báo hoặc thời gian Telegram thật. Diagnostic đã kết thúc; data gốc chưa mở/migration trong phép đo.

**97 pytest passed**, Node ROI checks passed, JavaScript syntax check và `pip check` đạt. Có cảnh báo deprecation Starlette/httpx sẵn có. Đã kiểm tra thêm frame cũ sau khi pose load chậm, bộ đếm frame không xử lý và replay theo timestamp decoder. Chưa kiểm tra giao diện trực tiếp bằng trình duyệt/điện thoại; test xác nhận các control HTML/JavaScript tương ứng và auth/API.

## Chạy và vận hành

Cài lại `requirements/requirements.lock` và editable package theo README. ByteTrack bổ sung supervision/SciPy và dependency của thư viện; dùng một bản `opencv-python` cùng phiên bản 4.14.0.94 thay `opencv-python-headless`, không cài hai wheel cùng ghi module cv2. Runtime/export pose vẫn tách môi trường.

Nếu nâng cấp một venv V1 đã có headless, gỡ wheel đó rồi cài lại OpenCV để tránh hai package ghi chung module:

```powershell
.venv\Scripts\python -m pip uninstall -y opencv-python-headless
.venv\Scripts\python -m pip install -r requirements/requirements.lock
.venv\Scripts\python -m pip install --force-reinstall --no-deps opencv-python==4.14.0.94
.venv\Scripts\python -m pip install -e . --no-deps
```

Chạy app như V1. Trong Cài đặt, bật **Phân tích tư thế V2** để xem chẩn đoán; công tắc Nghi té ngã và Nghi bất động sau té ngã điều khiển gửi riêng. Với nguồn chưa xác minh độ mới, pipeline giữ UNKNOWN và không tạo cảnh báo; công tắc cho phép thử khi chưa đo nguồn là ngoại lệ rõ ràng do người vận hành chọn. Cấu hình cũ nâng cấp giữ V2 tắt. V2 load/GPU/inference lỗi chuyển UNKNOWN, ngừng V2; V1 giữ detector riêng. Để thử mới không gửi Telegram thật:

```powershell
.venv\Scripts\python -m scripts.check_v2_live --seconds 120 --output data/v2-live-new-run
.venv\Scripts\python scripts/replay_v2.py data/benchmark/fall-01-cam0.mp4 data/benchmark/fall-01-cam1.mp4 data/benchmark/fall-02-cam0.mp4 data/benchmark/fall-02-cam1.mp4 data/benchmark/sit_down.mp4 --rgb-right --output data/v2-replay-new-run
```

Diagnostic khóa cả data gốc và data riêng, dùng một reader, thay hàm gửi Telegram trong tiến trình bằng hàm cục bộ; trạng thái sent trong DB diagnostic là mô phỏng, không phải bằng chứng gửi mạng. Có thể tạo file STOP trong output để dừng. Không chạy lại khi app đang hoạt động. Kết thúc chẩn đoán không tự bật dịch vụ thật.

Riêng cấu hình tại máy người dùng đã bật **phân tích V2** và ghi nhận ngoại lệ độ trễ nguồn theo yêu cầu; các công tắc gửi V2 giữ mặc định tắt. Không đổi ROI/lịch hoặc tắt cảnh báo V1. Ứng dụng thật chưa tự khởi động lại sau diagnostic. Khi chạy lệnh app trong README, web sẽ có các công tắc và chẩn đoán mới; chỉ bật gửi từng loại sau khi xem giới hạn và kiểm tra thực tế.

### Khắc phục native crash khi bật V2

Lúc 22:04 ngày 2026-10-24, Windows ghi nhận `onnxruntime_pybind11_state.pyd` access violation `0xc0000005` và tiến trình web dừng. Đã tách pose sang `inference/pose_worker.py` dùng multiprocessing spawn, pipe một yêu cầu/frame và timeout. Chỉ worker nạp RTMO/DirectML, V1/web không giữ session pose. Lỗi khởi tạo, native exit và timeout được chuyển thành lỗi V2/UNKNOWN; đóng worker khi thay cấu hình, lỗi hoặc shutdown. Giữ mô hình DirectML, không âm thầm đổi CPU. Benchmark RAM trước phần này chưa gồm tiến trình con mới; diagnostic đã bổ sung counter `pose_worker`.

Sau khởi động lại lúc 22:10, API thực tế báo V1 monitoring, V2 DirectML khoảng 6 FPS, hơn 600 frame pose, p95 nhận → kết quả 62 ms và pose VALID; không model error. Đây là kiểm tra phục hồi ngắn, chưa thay nghiệm thu ổn định dài hạn hoặc chất lượng cảnh báo.

## Phần chưa được nghiệm thu

Chưa có test độc lập chất lượng, nhãn danh tính/độ trễ phát hiện, kiểm tra PTZ chậm, cạn VRAM thật, gửi Telegram V2 thật, smartphone/LAN thực tế, cài sạch/reboot Task Scheduler hoặc ổn định nhiều giờ. Không tuyên bố V2 đã PASS thực địa. Độ trễ nguồn là phần được người dùng cho phép bỏ qua để phát triển, không có số đo. Các loại cảnh báo mới mặc định disabled tới khi người vận hành bật thử; hệ thống hỗ trợ cảnh báo, không thay thế giám sát trực tiếp.
