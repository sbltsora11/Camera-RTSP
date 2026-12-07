# Camera Guard V2 — Kế hoạch triển khai & checklist nghiệm thu

> **Trạng thái:** Đã triển khai baseline V2 thử nghiệm (M2–M4 và phần mềm M6), **chưa PASS nghiệm thu M7**. Ngày 2026-10-24 người dùng yêu cầu bỏ qua đo độ trễ nguồn để tiếp tục; ghi waived cho phát triển, không giả kết quả đo PASS. Cấu hình cũ mặc định giữ V2 tắt. Chi tiết code, kiểm thử và giới hạn tại `docs/v2-implementation.md`; bằng chứng M0/M1 vẫn được giữ.\
> **Ưu tiên:** Ổn định dữ liệu hình ảnh và pose trước → theo dõi từng người → phân tích theo thời gian → quy tắc cảnh báo → tích hợp/phát hành. Mô hình học sâu là nhánh nghiên cứu tùy chọn sau baseline.\
> **Tham chiếu:** `plan.md` (V1), `plan1.md` (phạm vi V2 ban đầu), `README.md`.

## 1. Mục tiêu, phạm vi và nguyên tắc

### Mục tiêu V2

- [ ] Giữ ổn định chức năng V1: giám sát người qua RTSP, web LAN, ROI/lịch, ảnh sự kiện, SQLite và Telegram.
- [ ] Bổ sung **clip sự kiện** và chức năng đánh dấu **báo đúng / báo nhầm** trên web.
- [ ] Thử nghiệm và, **chỉ sau khi nghiệm thu**, bật hai loại cảnh báo độc lập: `suspected_fall` (**nghi té ngã**) và `suspected_inactivity` (**nghi bất động**).
- [ ] Theo dõi trạng thái theo **từng người / track**, không suy ra bất động từ trạng thái có người chung của camera.
- [ ] Có khả năng trở về chế độ V1 khi V2 lỗi hoặc không đạt hiệu năng; không làm mất dữ liệu V1.

### Phạm vi đã thống nhất

- Camera: **1 × Ezviz C6N**; sử dụng RTSP hiện tại, không mở thêm RTSP chỉ để nhận diện hoặc tạo clip.
- Máy: **Windows 10 Pro 64-bit; Intel Core i5-10400F; NVIDIA GTX 1060 6 GB**.
- Ứng dụng: **Python 3.11; FFmpeg; FastAPI/web LAN; SQLite; Telegram**.
- Công nghệ V2 dự kiến:
  1. **RTMO-s** (single-pass multi-person pose) → ONNX Runtime + DirectML.
  2. **ByteTrack** → theo dõi người giữa các frame.
  3. **Spatial-Temporal Transformer + Pose Autoencoder** → nghiên cứu phân tích hành vi sau khi có baseline và dữ liệu.
  4. **Debounced State Machine** → xác nhận sự kiện, chống báo giả/báo lặp.
- Các thành phần cần bổ sung: **Pose Quality Gate**, **Temporal Pose Buffer**, **Motion/Geometry Features**, **đánh giá tách biệt té ngã và bất động**.
- Không mở rộng sang nhiều camera, truy cập Internet công khai, nhận diện danh tính hoặc chẩn đoán y tế trong phạm vi bắt buộc của V2.

### Nguyên tắc kỹ thuật

- [ ] Tiếp tục cấu trúc module của V1; **không** sao chép ứng dụng thành `src/v2/`.
- [ ] Mỗi tính năng AI mới có công tắc bật/tắt riêng; mặc định cảnh báo V2 **tắt** đến khi qua nghiệm thu.
- [ ] Tách xử lý video, inference, tracking, rules, lưu trữ và Telegram; UI không tạo thêm tiến trình/model/reader khi mở tab.
- [ ] `UNKNOWN` nghĩa là **không đủ dữ liệu để kết luận**, không đồng nghĩa với bình thường hay té ngã.
- [ ] Mọi cảnh báo V2 dùng chữ **“nghi”**; không tuyên bố chẩn đoán hay độ chính xác phổ quát.

---

## 2. Thứ tự triển khai bắt buộc (stage gates)

| Mốc | Thành phần cần ổn định | Điều kiện chuyển mốc |
|---|---|---|
| **M0** | Nền V1 + dữ liệu đánh giá | Có baseline/clip ngày đêm, chạy ổn định và đã sao lưu |
| **M1** | RTMO-s + ONNX Runtime DirectML | ONNX hợp lệ, keypoint sử dụng được, có benchmark trên GTX 1060 |
| **M2** | ByteTrack + Pose Quality Gate | Track/keypoint nhất quán; lỗi/mất dữ liệu không gây kết luận sai |
| **M3** | Temporal Pose Buffer | Chuỗi pose đúng người, đúng timestamp, đúng chính sách reset |
| **M4** | Motion/Geometry + Debounced State Machine | Baseline té ngã/bất động chạy offline, không báo lặp, có báo cáo |
| **M5** | Transformer + Pose Autoencoder (nghiên cứu) | Chứng minh giá trị gia tăng trên tập đánh giá độc lập |
| **M6** | Clip + web + SQLite + Telegram | Tích hợp không làm hỏng tính năng V1; cảnh báo V2 có thể tắt riêng |
| **M7** | Kiểm thử thực tế + phát hành | Đạt ngưỡng chốt trước, chạy bền, có phương án rollback |

**Luồng chính:** `M0 → M1 → M2 → M3 → M4 → M6 → M7`. M5 chỉ bắt đầu sau M4, là nhánh nghiên cứu tùy chọn và **không chặn M6/M7**; nếu không cải thiện baseline, không đưa Transformer/Autoencoder vào chế độ cảnh báo sản phẩm.

**Quy tắc:** Không chuyển sang mốc phụ thuộc tiếp theo chỉ vì code đã chạy. Mỗi mốc phải có log/báo cáo/kiểm thử và một quyết định **PASS / FAIL / NEEDS_WORK**. Clip/feedback của M6 có thể phát triển và kiểm thử độc lập trên V1 sau M0 để hỗ trợ thu dữ liệu; phần tích hợp cảnh báo V2 vẫn phải qua M1–M4. Model M5 được chọn sau này phải qua lại kiểm thử tích hợp và nghiệm thu liên quan trước khi bật thật.

## 3. M0 — Khóa baseline V1, dữ liệu và đường quay lại

### Dữ liệu, vận hành, an toàn nâng cấp

- [x] Chạy lại kiểm thử V1 theo `plan.md` mục 8: phát hiện người, độ trễ Telegram, FPS, tài nguyên và lỗi mạng/camera. Theo yêu cầu ngày 2026-10-21, đợt kiểm tra M0 hiện tại rút xuống **1 giờ đánh giá sơ bộ**; không gọi đây là bằng chứng chạy bền 72 giờ. Tiêu chí phát hành M7 được giữ riêng.
- [ ] Xác nhận RTSP/FFmpeg tự reconnect; buffer chỉ giữ frame mới nhất; frame cũ không được dùng để suy luận sự kiện mới.
- [ ] Ghi baseline: FPS thực tế, p50/p95 latency, CPU, RAM, VRAM, lỗi/ngày, số báo nhầm/ngày.
- [ ] Quay video Ezviz C6N từ **góc lắp thực tế** (ngày/đêm); có sự đồng ý khi thu thập video có người.
- [ ] Có tình huống: đứng, đi, ngồi, ngồi xuống nhanh, cúi nhặt đồ, nằm nghỉ, đứng dậy, té ngã mô phỏng **an toàn**, bất động, che khuất, nhiều người, ra/vào vùng, ánh sáng yếu.
- [ ] Trước khi thu/gán nhãn dữ liệu đánh giá, chốt định nghĩa vận hành của `inactivity`: mức chuyển động tối đa, thời lượng quan sát hợp lệ liên tục, tư thế/ROI áp dụng, cách xử lý chuyển động trở lại và gap. Quy định rõ ngồi yên, ngủ, nằm nghỉ là trường hợp bình thường, bị loại trừ hay thuộc cảnh báo; không suy ra ý định hoặc tình trạng y tế từ việc ít chuyển động.
- [ ] Gán nhãn theo **từng người** và **thời điểm bắt đầu/kết thúc**; phân biệt `fall`, `inactivity`, `normal`, `unobservable`.
- [ ] Lưu quy tắc gán nhãn trong `docs/benchmarks.md`: thời điểm bắt đầu chuyển động ngã, bắt đầu khoảng ít chuyển động, thời điểm đủ thời lượng để tính một sự kiện bất động và kết thúc/phục hồi. Cho phép một người có cả hai loại sự kiện; đoạn không quan sát được không được gán `normal` hoặc cộng vào thời lượng bất động.
- [ ] Chia **train / validation / test** theo buổi ghi hình hoặc kịch bản độc lập; không chia ngẫu nhiên các frame gần nhau qua nhiều tập.
- [ ] Chốt quy trình đánh giá tại mục 7.3, số sự kiện tối thiểu mỗi loại và số giờ quan sát bình thường ngày/đêm trước khi khóa bộ test; không dùng riêng 72 giờ chạy bền để thay thế bộ sự kiện đã gán nhãn.
- [ ] Lưu video thật tại `data/benchmark/` (không đưa vào Git); ghi tên góc camera, ánh sáng, FPS và điều kiện quay.
- [x] Sao lưu `data/` và `config/config.yaml`; dừng ghi hoặc dùng SQLite backup API để có bản DB nhất quán với WAL, đồng bộ media/config và thử **khôi phục** trên môi trường kiểm thử. Dùng `scripts/backup_v1.py`; đã đối chiếu 21 sự kiện, outbox/state/sessions, ảnh và checksum model trong bản phục hồi riêng; xem `docs/benchmarks.md`.
- [ ] Giữ bản V1 đã chạy tốt và manifest/checksum model V1 làm đường quay lại.
- [ ] Phân biệt hai đường quay lại: **chế độ V1 trong bản ứng dụng mới** (đường chính, giữ DB hiện tại) và **chạy lại binary V1 cũ** (chỉ khi có quy trình tương thích dữ liệu đã thử). V1 hiện từ chối DB có `user_version > 1`; restore backup cũ không tự bảo toàn sự kiện phát sinh sau backup.

**Qua M0 khi:** baseline V1, định nghĩa/gán nhãn sự kiện và quy trình đánh giá được ghi lại trong `docs/benchmarks.md`, bộ video đánh giá khả dụng, cơ chế backup/restore được thử thực tế; lỗi V1 nghiêm trọng đã được giải quyết.

## 4. M1 — Ổn định RTMO-s + ONNX Runtime DirectML (**ưu tiên AI số 1**)

### Xuất model và hợp đồng đầu ra

- [ ] Chốt nguồn, phiên bản, quyền sử dụng và checksum của model **RTMO-s**.
- [x] Export RTMO-s sang **ONNX** trong môi trường export riêng, lưu script và cấu hình export. Đã xuất static batch=1, 640/480 bằng `scripts/export_pose_model.py`, checker/ORT đạt; môi trường riêng khóa trong `requirements/requirements-pose-export.lock`.
- [x] Kiểm tra ONNX bằng ONNX Runtime: shape đầu vào/đầu ra, số keypoint, thứ tự keypoint, score, bbox và cách ánh xạ tọa độ về frame gốc. SDK ONNX chính thức đã qua checker; 17 keypoint COCO; kiểm tra adapter/CPU/DirectML tại `docs/v2-m1.md`.
- [x] Viết adapter chuyển output RTMO-s thành kiểu dữ liệu chuẩn: `PersonPose {bbox, detection_score, keypoints, keypoint_scores, frame_id, sample_time, captured_at_utc}`; định nghĩa đồng hồ tại M3, tọa độ trả về trên ảnh gốc. Đã có `inference/pose.py`; chưa nối với tracking/rules.
- [x] So sánh RTMO-s gốc và RTMO-s ONNX trên **cùng bộ ảnh/video**; kiểm tra sai số tọa độ và trường hợp nhiều người. Numerical parity đạt trên 150 frame mỗi kích thước, ảnh 4/2 người và ảnh không người; không thay nghiệm thu chất lượng theo nhãn.
- [x] Xác minh **`DmlExecutionProvider`** được dùng thật; bật profiling/ghi log để phát hiện operator bị fallback sang CPU nếu có, không chỉ kiểm tra danh sách provider. Profile đã ghi DML và CPU; NMS/shape/index chạy CPU, không tuyên bố GPU toàn bộ.
- [x] Dùng một worker inference/session cho DirectML, đặt `execution_mode=ORT_SEQUENTIAL`, `enable_mem_pattern=False` như adapter V1; không gọi `run()` đồng thời trên cùng session. Adapter tuần tự hóa `run()` bằng lock và không âm thầm đổi cả session sang CPU. Đối chiếu [yêu cầu ONNX Runtime DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html#configuration-options) với phiên bản runtime đã khóa.
- [x] Khóa dependency runtime/export và checksum ONNX sau khi chọn cấu hình. Runtime hiện tại giữ nguyên; export CPU riêng, checksum upstream/local 480/640 và báo cáo ở `models/pose-validation.json`/`docs/v2-m1.md`; chưa chọn thay V1.

### Hiệu năng và chất lượng

- [x] Benchmark độc lập trên GTX 1060 6 GB với nhiều độ phân giải đầu vào hợp lý; **không giả định** FPS benchmark từ máy khác. Đã đo 640 và 480 trên cùng 150 frame mẫu; FPS detector không phải FPS RTSP pipeline.
- [ ] Benchmark FFmpeg decode → preprocessing → inference → postprocessing; ghi **processed FPS, p50/p95 latency, CPU/RAM/VRAM**. Tách độ trễ nhận frame → kết quả khỏi độ trễ camera → kết quả; dùng mốc thời gian nhìn thấy trong cảnh quay để đo độ trễ nguồn nếu chưa có timestamp nguồn đáng tin cậy.
- [ ] Dùng **mục tiêu 5 FPS của V1** làm mốc đối chiếu ban đầu; `docs/benchmarks.md` chưa nghiệm thu FPS pipeline V1. Chốt ngưỡng V2 trên video validation có té ngã, đo cả khoảng cách thời gian giữa các mẫu và ảnh hưởng bỏ frame, không chỉ FPS trung bình; không dùng tập test cuối để chọn ngưỡng.
- [ ] Tách ROI cảnh báo khỏi vùng ảnh đưa vào pose model: thử pose trên **toàn ảnh**, rồi áp dụng điều kiện ROI đã chốt cho từng loại cảnh báo trên tọa độ ảnh gốc. Không mặc định dùng lại `crop_roi()` của V1 vì cắt/che đa giác có thể mất vai/hông/chân. Nếu cần crop để đạt hiệu năng, phải kiểm chứng đủ ngữ cảnh cơ thể và ghi giới hạn tại biên ROI.
- [ ] Kiểm thử keypoint ở tư thế **đứng/ngồi/nằm/cúi/che khuất**, ngày/đêm và người gần rìa khung hình.
- [ ] Đánh giá riêng trường hợp người nằm sát sàn, khuất một phần hoặc mất keypoint ở phần hông/chân.
- [ ] So sánh khả năng phát hiện **người** của RTMO-s với **YOLO26s V1**; chỉ thay detector chính nếu không gây suy giảm không chấp nhận được.
- [ ] Kiểm tra GPU lỗi, hết VRAM, model load lỗi; khi đó **tắt cảnh báo V2 và giữ V1 nếu V1 còn vận hành được**, không tự suy luận pose giả từ YOLO detection.
- [ ] Ghi kết quả, ngưỡng PASS đã chốt và quyết định chọn model/input size/backend, vùng ảnh inference/chính sách ROI tại `docs/benchmarks.md` trước khi kết luận M1; không để tiêu chí M1 còn TBD khi đánh dấu PASS.

**Qua M1 khi:** pipeline ONNX/DirectML ổn định, xuất keypoint đúng schema, đáp ứng hiệu năng và chất lượng **được chốt từ số đo thực tế**; các giới hạn quan sát được đã được ghi nhận.

## 5. M2 — ByteTrack + Pose Quality Gate

### ByteTrack (theo dõi từng người)

- [x] Ánh xạ bbox và detection score của RTMO-s sang input mà ByteTrack yêu cầu; không nhầm keypoint score với bbox score.
- [x] Dùng `camera_id + track_id` làm định danh trạng thái; không xem `track_id` là danh tính con người lâu dài.
- [x] Thử 1 người; 2+ người; đi ngang nhau; bị che khuất; đứng yên; ngồi/nằm; ra/vào ROI; biến mất rồi xuất hiện lại.
- [ ] Ghi **ID switch, track fragmentation, số lần mất track**, không chỉ nhìn bounding box bằng mắt.
- [ ] Điều chỉnh ngưỡng liên kết theo FPS thực tế; không mặc định thông số tracking được thử ở video FPS cao là phù hợp.
- [x] Khi mất track ngắn, áp dụng thời gian chờ có giới hạn; khi ID đổi hoặc ghép sai, không nối tùy tiện hai chuỗi pose khác người.
- [ ] Khi camera PTZ đổi góc/khung cảnh, reset tracking và các chuỗi pose liên quan hoặc áp dụng kiểm tra đổi cảnh đủ tin cậy.

### Pose Quality Gate (lọc dữ liệu trước khi phân tích)

- [x] Quy định tập keypoint tối thiểu cho từng phép đo (ví dụ vai/hông cho góc thân; hông/đầu gối cho tư thế).
- [x] Kiểm tra confidence keypoint, tỷ lệ keypoint hợp lệ, tọa độ trong ảnh và biến thiên bất thường giữa frame.
- [x] Đánh dấu keypoint bị che khuất/mất bằng **mask**; không gán 0 rồi coi là tọa độ thực.
- [x] Trả về `VALID`, `PARTIAL`, `UNKNOWN` hoặc các mức tương đương; ghi lý do dữ liệu bị loại.
- [x] Không để `UNKNOWN` kích hoạt cảnh báo té ngã/bất động hay được tính là người đã hồi phục.
- [x] Kiểm thử thiếu vai/hông/chân, bbox sai, hai pose chồng lên nhau, nhiều frame lỗi liên tiếp.

**Qua M2 khi:** tracking liên tục ở các kịch bản mục tiêu và mọi trường hợp dữ liệu pose kém chất lượng có trạng thái xử lý rõ ràng, không suy luận sai âm thầm.

## 6. M3 — Temporal Pose Buffer (theo dõi lịch sử theo người)

- [x] Thiết kế buffer theo `(camera_id, track_id)` chứa: `frame_id`, `sample_time`, `captured_at_utc`, bbox, keypoints, confidence/mask, tracking quality.
- [x] Cấu hình **cửa sổ thời gian theo giây**; không mặc định số frame tương đương thời gian cố định khi FPS thay đổi.
- [ ] Chuẩn hóa keypoint theo bbox/kích thước cơ thể (có lưu thông tin tọa độ gốc nếu cần); kiểm tra ảnh hưởng PTZ/góc camera.
- [x] Xử lý frame bỏ qua, timestamp trùng, frame đến muộn, gap và reconnect; không đếm một frame hai lần.
- [x] Quy định cách nội suy/đệm chuỗi ngắn cùng **missing-data mask**; gap dài trả `UNKNOWN`/reset.
- [x] Buffer, features và FSM dùng **`sample_time` tính bằng giây**: online lấy mốc nhận frame monotonic trong phiên; offline lấy timestamp trên timeline video (PTS, hoặc chỉ số frame/FPS nếu video có FPS cố định được xác minh). Không dùng thời gian máy xử lý replay để tính thời lượng hành vi; không tái dùng mốc monotonic sau restart/reconnect reset.
- [x] Watchdog, timeout và đo hiệu năng xử lý dùng monotonic của máy chạy. Lưu thời gian sự kiện UTC để hiển thị/DB; replay ánh xạ từ thời điểm bắt đầu bản ghi nếu có, không giả thời điểm replay là thời điểm camera chụp.
- [ ] Ghi rõ reader V1 hiện gán `captured_at`/`received_mono` lúc đọc frame từ FFmpeg, chưa xác minh thời điểm camera chụp. Kiểm tra tuổi frame cục bộ không phát hiện được mọi backlog RTSP/FFmpeg; đo trễ nguồn ở M1, chốt giới hạn tại mục 10 và thử backlog/reconnect trước khi bật V2. Nếu không xác minh được độ mới hoặc vượt giới hạn, dừng suy luận cảnh báo V2 và hiển thị giới hạn/trạng thái `UNKNOWN`.
- [ ] Reset hoặc đóng băng trạng thái đúng khi: camera mất hình, đổi góc PTZ, restart, thay model, thay ROI, thay cấu hình liên quan.
- [x] Tạo bộ kiểm thử chuỗi pose giả: bỏ frame, đổi ID, hai người, gián đoạn 15 giây, quay camera, trùng timestamp; replay cùng chuỗi với tốc độ xử lý khác nhau phải cho cùng chuyển trạng thái/timestamp sự kiện trên timeline mẫu.

**Qua M3 khi:** tái chạy cùng video cho cùng chuỗi đầu ra, không trộn người, không dùng frame cũ và mọi khoảng mất dữ liệu được đánh dấu rõ ràng.

## 7. M4 — Baseline té ngã/bất động + Debounced State Machine

### 7.1. Motion & Geometry Features

- [x] Tính và kiểm thử: **torso angle, hip vertical velocity, body aspect ratio, thay đổi tư thế theo thời gian, motion sau sự kiện**.
- [x] Chuẩn hóa biến thiên tọa độ theo kích thước người/thời gian để giảm phụ thuộc khoảng cách tới camera và FPS.
- [ ] Với khoảng cách tới sàn, chỉ dùng ước lượng 2D khi góc camera cho phép; không coi đó là tọa độ 3D chính xác.
- [x] Phân biệt **chuyển động ngã nhanh** và **nằm yên kéo dài**; xây dựng hai nhánh logic độc lập.
- [ ] Đối chiếu tín hiệu pose với motion ảnh khi cần để giảm hiểu nhầm “thiếu keypoint = bất động”.

### 7.2. Debounced State Machine theo từng người/từng loại sự kiện

- [x] Xây dựng state tối thiểu: `NORMAL`, `SUSPECTED`, `CONFIRMED`, `RECOVERING`, `UNKNOWN` (có thể thêm trạng thái kỹ thuật nếu cần).
- [x] Có **FSM riêng cho nghi té ngã và nghi bất động**, mỗi FSM dùng `track_id`, timestamp và chất lượng dữ liệu.
- [x] Quy định số mẫu/thời gian xác nhận; thời gian phục hồi; cooldown; chính sách báo lại, **theo giây trên timeline mẫu tại M3** chứ không chỉ đếm frame hay thời gian xử lý replay.
- [x] Cho phép xác nhận **nghi té ngã** dựa trên chuyển động ngã; không bắt buộc người phải bất động lâu mới được báo.
- [x] Chỉ báo **nghi bất động** theo định nghĩa/tư thế/ROI và trường hợp loại trừ đã chốt tại M0, khi thời gian quan sát hợp lệ đủ dài; không suy ra bất động trong lúc camera mất hình hoặc người bị che khuất hoàn toàn. Gap không được cộng vào timer; chốt giới hạn gap ngắn và điều kiện reset để không nối các đoạn rời thành một đợt bất động liên tục.
- [x] Không báo lặp khi trạng thái chưa đổi; xử lý trường hợp ngã → đứng dậy → ngã lần nữa như đợt mới khi đạt điều kiện.
- [x] Khi pose kém chất lượng/mất camera: chuyển `UNKNOWN` hoặc tạm dừng timer phù hợp; **không** tự coi là bình thường/đã hồi phục.
- [x] Tôn trọng ROI, lịch hoạt động, nút tạm dừng và cài đặt bật/tắt **riêng** từng cảnh báo V2.
- [x] Viết unit test với clock giả cho các chuyển trạng thái, restart, timeout, mất ID và lỗi đồng bộ.

### 7.3. Đánh giá baseline

- [ ] Chạy offline trên dữ liệu đã gán nhãn; lưu timeline, `track_id`, pose quality, feature score, trạng thái FSM và quyết định cuối.
- [ ] Áp dụng quy trình đánh giá đã chốt ở M0: ghép **một cảnh báo với một sự kiện thật** cùng người/loại trong cửa sổ thời gian cho phép; đối chiếu người theo nhãn, không coi ID tracker là nhãn thật. Báo ngoài cửa sổ/nhầm người/nhầm loại là báo giả; sự kiện không được ghép là bỏ sót; báo thêm trong cùng đợt tính riêng là báo trùng. Chốt cửa sổ ghép và cách xử lý đoạn `unobservable` trước khi mở test.
- [ ] Báo cáo theo từng loại: **số sự kiện đúng/bỏ sót, tỷ lệ bỏ sót trên tổng sự kiện thật đủ điều kiện, số báo giả/giờ hoặc ngày, số báo trùng, độ trễ phát hiện p50/p95**. Công bố cả số sự kiện và tổng giờ dữ liệu, tách ngày/đêm; báo giả tính trên thời gian đủ điều kiện giám sát, không tính thời gian pause/ngoài lịch.
- [ ] Báo cáo tỷ lệ thời gian `UNKNOWN` trên thời gian có người thật trong ROI/lịch theo nhãn; tách mất camera, che khuất và lỗi pipeline. Công bố số sự kiện rơi vào `UNKNOWN` và kết quả trên toàn bộ sự kiện thật đủ điều kiện, không loại chúng chỉ vì pipeline không kết luận; không dùng tỷ lệ báo giả thấp do ít dữ liệu hợp lệ để kết luận PASS.
- [ ] Đo trễ phát hiện từ mốc sự kiện thật đã định nghĩa ở M0; đo riêng thời gian từ xác nhận đến Telegram nhận được. Với bất động, công bố cả thời lượng chờ theo quy tắc và trễ sau khi đã đủ thời lượng; không gộp thành một số p95 inference.
- [ ] Phân tích riêng các tình huống dễ nhầm: ngồi nhanh, cúi nhặt đồ, nằm nghỉ, ngã khuất một phần, ánh sáng yếu, nhiều người.
- [ ] Hoàn tất **các ngưỡng đánh giá baseline M4 tại mục 10 và khóa cấu hình trước khi mở tập test cuối của M4**, dùng validation để chọn ngưỡng; bộ test phải đủ quy mô đã chốt tại M0. Các tiêu chí tích hợp M6/M7 chốt theo hạn riêng trong bảng. Kết quả thiếu dữ liệu là `NEEDS_WORK`, không tự coi là PASS; nếu sửa ngưỡng sau khi xem test, cần bộ test độc lập mới.
- [ ] Lưu cấu hình baseline và báo cáo làm chuẩn so sánh với Transformer/Autoencoder.

**Qua M4 khi:** baseline có thể giải thích, kiểm thử được, không tạo cảnh báo từ dữ liệu `UNKNOWN`, có thống kê báo giả/bỏ sót/độ trễ riêng cho té ngã và bất động.

## 8. M5 — Spatial-Temporal Transformer + Pose Autoencoder (**nghiên cứu, không chặn mọi bản V2**)

- [ ] Xác định rõ nhiệm vụ: Transformer dự đoán **xác suất/hành vi theo chuỗi**; Pose Autoencoder cung cấp **anomaly_score**, không tự đồng nhất bất thường với té ngã.
- [ ] So sánh với baseline nhẹ như **TCN / ST-GCN hoặc classifier đơn giản** trước khi chọn Transformer.
- [ ] Chuẩn hóa tensor input gồm: keypoints, confidence/mask, timestamps hoặc delta-time, metadata cần thiết; tránh phụ thuộc cứng vào FPS.
- [ ] Tách train/validation/test theo buổi/người/kịch bản phù hợp, tránh rò rỉ khung hình hoặc cùng sự kiện giữa tập.
- [ ] Thử các chế độ mất keypoint, che khuất, người nằm, nhiều người và chuỗi ngắn.
- [ ] Đo false alarms, missed events, latency phát hiện, FPS, p95 inference, VRAM/RAM trên máy đích khi chạy cùng RTMO-s.
- [ ] Chỉ tích hợp model nếu **cải thiện có ý nghĩa** so với M4 theo tiêu chí đã chốt mà vẫn trong ngân sách độ trễ/tài nguyên.
- [ ] Nếu không đạt: giữ baseline M4, ghi rõ `experimental/disabled`, không đưa model mới vào luồng cảnh báo thật.
- [ ] Nếu đạt: export/so sánh ONNX, khóa version/checksum và có cơ chế quay lại baseline khi model lỗi.

**Qua M5 khi:** có báo cáo A/B baseline vs. mô hình học sâu, quyết định **giữ / bỏ / tiếp tục nghiên cứu** dựa trên test độc lập — không dựa vào cảm nhận qua vài video.

## 9. M6 — Clip sự kiện, web, SQLite, Telegram và tích hợp

### Clip + phản hồi báo nhầm

- [x] Tạo ring buffer clip trước/sau sự kiện từ **luồng RTSP đang có**, không mở reader thứ hai.
- [ ] Chốt thời lượng trước/sau và quota theo dung lượng ổ đĩa thực tế; hỗ trợ sự kiện gần nhau và camera ngắt giữa clip.
- [x] Lưu ảnh hoàn chỉnh → ghi event/outbox cùng transaction → cho phép gửi ảnh **ngay khi xác nhận**, không chờ thu phần sau sự kiện hoặc encode clip. Clip hoàn thiện bất đồng bộ gắn với `event_id` đã có; chỉ cập nhật tham chiếu file trong SQLite sau khi ghi/đổi tên file hoàn chỉnh, quản lý file mồ côi sau crash.
- [x] Clip có trạng thái riêng `pending / ready / failed / expired`, độc lập trạng thái gửi cảnh báo. Encode không chặn reader/inference/outbox; giới hạn RAM ring buffer và số clip đang xử lý. Camera ngắt, hết đĩa hoặc encode lỗi phải giữ được event/ảnh đã có; clip thiếu phần trước/sau phải hiển thị rõ.
- [x] Web cho xem/tải clip **sau xác thực**; hiển thị rõ khi clip đang tạo, lỗi, thiếu đoạn, hết hạn hoặc không tồn tại.
- [x] Thêm nút **Báo đúng / Báo nhầm** có thời gian phản hồi và loại sự kiện; không tự huấn luyện lại từ một phản hồi.
- [x] Giữ retention/quota; không xóa media của sự kiện đang chờ gửi hợp lệ.

### Dữ liệu và dịch vụ cảnh báo

- [x] Thêm migration SQLite có version; bảo toàn sự kiện, outbox và lịch sử gửi của V1.
- [ ] Thử chế độ V1 trong bản mới trên DB đã migration. Chạy binary V1 cũ chỉ sau khi kiểm thử quy trình tương thích/khôi phục; nếu dùng backup trước nâng cấp, giữ nguyên DB/media hiện tại và thử đối soát/chuyển dữ liệu phát sinh sau backup trước khi chuyển vận hành. Không ghi đè DB mới bằng backup cũ như thao tác rollback mặc định.
- [x] Event tối thiểu có `event_id`, `camera_id`, `event_type`, `track_ref` (nếu có), timestamp UTC, trạng thái, photo/clip refs, model/rule version.
- [x] Không cho ID của tracker trở thành định danh cá nhân lâu dài; xử lý sự kiện khi mất/đổi track.
- [x] Giữ ghi sự kiện + outbox cùng transaction sau khi ảnh hoàn chỉnh đối với sự kiện có ảnh. Mỗi media chỉ được phục vụ/gửi khi chính file đó hoàn chỉnh; trạng thái clip `pending/failed` không trì hoãn hoặc gửi lại thông báo ảnh đã thành công.
- [ ] Giữ sự kiện `camera_offline` của V1.1 không cần ảnh/clip, gửi được khi tạm dừng cảnh báo người hoặc ngoài lịch; kiểm thử lại chống báo lặp qua restart khi thêm các công tắc V2.
- [x] Telegram dùng nội dung rõ: **“Nghi té ngã”** / **“Nghi bất động”**, tên camera, thời gian, mã sự kiện và ảnh; clip là tùy chọn.
- [x] Giữ retry/timeout/giới hạn outbox như V1; gửi cảnh báo ảnh độc lập clip. Nếu có gửi clip tùy chọn, chỉ gửi khi clip hoàn chỉnh và xử lý retry riêng, không tạo lại cảnh báo ảnh.
- [x] Không tạo một loạt thông báo cho cùng một người/trạng thái; test sự kiện khác người xảy ra gần nhau.

### Web và bảo mật

- [x] Thêm loại cảnh báo và bộ lọc sự kiện, xem ảnh/clip, phản hồi báo nhầm.
- [x] Nút bật/tắt **riêng** `person_present` V1, `suspected_fall`, `suspected_inactivity`; tắt V2 không tắt V1.
- [x] Hiển thị chất lượng pipeline (RTMO backend, FPS, dropped frames, `UNKNOWN`, lỗi camera/GPU) ở phần chẩn đoán.
- [x] Giữ login/session, CSRF, phân quyền media, tránh lộ token/RTSP URL, không mount trực tiếp thư mục `data/`.
- [x] Cập nhật API/DB/config theo migration, mặc định cảnh báo mới `disabled` cho bản nâng cấp từ V1.

**Qua M6 khi:** clip và phản hồi hoạt động, sự kiện đúng loại và đúng người trong kịch bản kiểm thử; tạo clip không trì hoãn cảnh báo ảnh; chức năng V1 vẫn chạy trên DB mới; đường quay lại được thử với cả dữ liệu phát sinh sau nâng cấp.

## 10. M7 — Nghiệm thu thực địa và phát hành

### Kiểm thử bắt buộc

- [ ] Test đủ các kịch bản ngày/đêm, ngồi nhanh, cúi, nằm nghỉ, nhiều người, che khuất, ngã mô phỏng an toàn, bất động mô phỏng an toàn.
- [ ] Test camera mất mạng/reconnect, FFmpeg restart, GPU/DirectML lỗi, thiếu keypoint, thay đổi PTZ, đổi `track_id`, máy restart, mất Internet khi gửi Telegram.
- [ ] Test backlog RTSP/FFmpeg, độ trễ nguồn, người sát biên ROI, gap trong đợt bất động và replay ở các tốc độ xử lý khác nhau theo M1–M3.
- [ ] Test clip đang thu phần sau/encode chậm/camera ngắt/hết đĩa/crash: cảnh báo ảnh vẫn được đưa vào outbox ngay sau xác nhận, không bị chặn bởi clip, không báo lại chỉ vì clip đổi trạng thái.
- [ ] Test V1 và V2 chạy đồng thời; không tăng bộ nhớ không giới hạn, không tích lũy frame cũ, không làm sai ROI/lịch/tạm dừng.
- [ ] Chạy ít nhất **72 giờ** trên máy và camera thật; ghi CPU/RAM/VRAM, FPS, p95 latency, lỗi/restart, báo giả, bỏ sót.
- [ ] Chạy thử cả web máy tính và điện thoại cùng LAN; mở thêm tab không tạo thêm RTSP connection hoặc ONNX session.
- [ ] Kiểm thử cài sạch, nâng cấp từ database V1, backup/restore, chế độ V1 trong bản mới, quy trình quay về binary cũ nếu có và Task Scheduler sau reboot; đối soát sự kiện/outbox/media phát sinh sau nâng cấp.
- [ ] Đánh giá riêng `suspected_fall` và `suspected_inactivity`; **chỉ bật loại cảnh báo đạt ngưỡng đã chốt**.
- [ ] Kiểm tra Telegram thông báo khẩn đến đúng người nhận đã cấu hình; nêu rõ hệ thống chỉ hỗ trợ cảnh báo, không thay thế giám sát trực tiếp.

### Phiếu tiêu chí nghiệm thu — chốt theo mốc, hoàn tất trước test cuối

Các giá trị còn TBD được chốt trong `docs/benchmarks.md` cùng lý do, bộ validation dùng để chọn và phiên bản cấu hình. Không đánh dấu PASS khi tiêu chí của mốc đó còn TBD; không điều chỉnh mục tiêu chỉ để khớp kết quả test cuối.

| Chỉ số | Mục tiêu chốt | Hạn chốt | Kết quả thực đo | Đạt? |
|---|---|---|---|---|
| Quy mô bộ đánh giá | TBD số sự kiện mỗi loại, giờ bình thường ngày/đêm; quy trình ghép tại mục 7.3 | M0, trước khóa bộ test | — | [ ] |
| Processed FPS và khoảng cách mẫu (V2, 1 camera) | TBD theo validation; đối chiếu **mục tiêu** 5 FPS V1 chưa nghiệm thu | Trước PASS M1 | — | [ ] |
| p95 nhận frame → kết quả | TBD; tách khỏi độ trễ nguồn | Trước PASS M1 | — | [ ] |
| Độ trễ camera → kết quả / giới hạn độ mới | TBD bằng mốc thời gian trong cảnh hoặc timestamp nguồn đã xác minh | Trước PASS M1 | — | [ ] |
| Ngân sách VRAM/RAM/CPU và kiểm tra tăng bộ nhớ trong 72 giờ | TBD theo máy thực tế khi chạy các thành phần được bật | M1; xác nhận lại M6 trước test cuối | — | [ ] |
| Tỷ lệ bỏ sót nghi té ngã | TBD, kèm số sự kiện thật | Trước test cuối M4 | — | [ ] |
| Báo nhầm nghi té ngã / giờ hoặc ngày | TBD, kèm tổng giờ đủ điều kiện giám sát | Trước test cuối M4 | — | [ ] |
| Độ trễ phát hiện nghi té ngã p50/p95 | TBD từ mốc bắt đầu ngã đã gán nhãn | Trước test cuối M4 | — | [ ] |
| Tỷ lệ bỏ sót nghi bất động | TBD, kèm số sự kiện thật theo định nghĩa M0 | Trước test cuối M4 | — | [ ] |
| Báo nhầm nghi bất động / giờ hoặc ngày | TBD, kèm tổng giờ đủ điều kiện giám sát | Trước test cuối M4 | — | [ ] |
| Độ trễ phát hiện nghi bất động p50/p95 | TBD sau khi đủ thời lượng; công bố riêng thời lượng chờ | Trước test cuối M4 | — | [ ] |
| Tỷ lệ thời gian UNKNOWN và sự kiện bị ảnh hưởng | TBD theo từng loại, tách nguyên nhân theo mục 7.3 | Trước test cuối M4 | — | [ ] |
| Báo trùng trong cùng đợt | 0 trong kiểm thử FSM/offline; tách khả năng Telegram gửi trùng do timeout phía server như V1 | Trước PASS M4 | — | [ ] |
| p95 xác nhận → Telegram nhận ảnh | TBD; đo độc lập phần thu/encode clip | M6, trước test cuối M7 | — | [ ] |
| Reconnect, restart, recovery và đường quay lại | Không mất tính toàn vẹn sự kiện/outbox/media, gồm dữ liệu sau nâng cấp | M0 xác định đường quay lại; M6 kiểm thử | — | [ ] |

> **Lưu ý:** `TBD` là tiêu chí **chưa được chốt**, không phải mục tiêu đã đo hoặc đã cam kết. Nghiệm thu phải dùng bộ video/góc camera thực tế; test không được dùng để hiệu chỉnh model, quy tắc hoặc ngưỡng. Báo cáo thiếu số sự kiện/giờ quan sát đã chốt là `NEEDS_WORK`.

### Phát hành

- [ ] Cập nhật `README.md`, `docs/architecture.md`, `docs/benchmarks.md`, `docs/operations.md`, `docs/web.md`.
- [ ] Cập nhật `models/manifest.json`, khóa bản model/ONNX runtime/dependency, lưu checksum và cách export.
- [ ] Viết hướng dẫn đường quay lại chính: tắt alert V2 → chuyển inference về V1 **trong bản ứng dụng mới**, giữ DB đã migration. Hướng dẫn quay về binary V1 cũ phải nêu tương thích schema/config, cách giữ/đối soát dữ liệu phát sinh sau backup và bằng chứng khôi phục đã thử; không tuyên bố rollback không mất dữ liệu nếu chưa chứng minh.
- [ ] Lưu biên bản phát hành: phiên bản, cấu hình, benchmark, cảnh báo nào đang **enabled/experimental/disabled**, giới hạn đã biết.
- [ ] Chỉ công bố **hoàn thành V2** khi các tính năng bật thật đã qua nghiệm thu; phần Transformer/Autoencoder có thể vẫn ở trạng thái nghiên cứu.

---

## 11. Module dự kiến thay đổi (không tạo cây dự án v2 riêng)

| Vùng code hiện có | Thay đổi dự kiến |
|---|---|
| `capture/` | Reuse RTSP/FFmpeg, timestamp, clip ring buffer |
| `inference/pose.py` | RTMO-s adapter, ONNX DirectML, pose quality |
| `inference/tracking.py` | ByteTrack, track lifecycle, ID reset |
| `domain/types.py` | `PersonPose`, `TrackPose`, `PoseSequence`, `AlertCandidate` |
| `rules/fall.py` | Motion/geometry features, fall classifier/score, fall FSM |
| `rules/inactivity.py` | Inactivity features, inactivity FSM |
| `inference/` hoặc package phân tích phù hợp | Temporal pose buffer, Transformer/AE adapter (chỉ tạo khi triển khai) |
| `events/`, `storage/` | Loại event V2, clip/feedback, SQLite migrations |
| `notifications/` | Nội dung Telegram theo loại sự kiện |
| `api/`, `web/` | Clip viewer, feedback, bật/tắt cảnh báo, trạng thái chất lượng |
| `scripts/`, `tests/`, `docs/` | Export/benchmark/replay, unit/integration/E2E, báo cáo |

**Không tạo trước các module rỗng** chỉ để đủ cây thư mục. Tạo module khi có mã và kiểm thử thực tế.

## 12. Checklist công việc gần nhất (bắt đầu từ đây)

- [ ] **Việc 1:** Nghiệm thu nền V1, thử backup/restore và xác định đường quay lại; chốt định nghĩa bất động, quy tắc gán nhãn/đánh giá và quy mô bộ test trước khi chuẩn bị bộ video C6N có nhãn.
- [ ] **Việc 2:** Export RTMO-s sang ONNX, kiểm tra schema keypoint và so sánh kết quả model gốc.
- [ ] **Việc 3:** Benchmark RTMO-s/DirectML trên GTX 1060 bằng video ngày/đêm, so với YOLO26s V1; thử pose toàn ảnh và ROI cảnh báo, đo độ trễ nguồn/khoảng cách mẫu.
- [ ] **Việc 4:** Chốt ngưỡng PASS M1 từ validation và quyết định RTMO-s có đạt yêu cầu để làm nền V2 hay cần đổi input size/model/backend; không dùng test cuối để chọn cấu hình.
- [ ] **Việc 5:** Sau khi M1 PASS, mới ghép ByteTrack + Pose Quality Gate; chưa huấn luyện Transformer ở giai đoạn này.

---

**Điều kiện dừng an toàn:** Nếu video không quan sát được người, pose mất tin cậy, tracking sai người, hoặc GPU lỗi, hệ thống phải thể hiện trạng thái không đủ dữ liệu / suy giảm chức năng; **không tự tạo kết luận y tế**. Phần giám sát V1 tiếp tục hoạt động nếu backend V1 còn khả dụng.
