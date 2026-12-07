# Kết quả kiểm tra nền tảng — 2026-10-01

## Cập nhật thu dữ liệu — 2026-10-25

Người dùng xác nhận bước vận hành ngắn V1+V2 đã ổn định và yêu cầu chuyển sang thu video C6N qua RTSP trên máy tính. Ghi nhận xác nhận người dùng, chưa có thời lượng/log mới để thay nghiệm thu 72 giờ. Công cụ `scripts/record_benchmark.py` dùng khóa instance, ghi video gốc không âm thanh và metadata, không inference/Telegram. Hướng dẫn và danh sách tình huống tại [thu video C6N](v2-recording.md). Chưa bắt đầu ghi hoặc có video mới trong đợt chuẩn bị này.

Máy kiểm tra: Intel Core i5-10400F, GTX 1060 6 GB, driver 581.57, Windows; ONNX Runtime DirectML 1.24.4. Ultralytics 8.4.170 xuất YOLO26s và YOLO26n với `nms=False`, opset 17, shape cố định 640 × 640. Cả hai ONNX có đầu ra `[1,300,6]` và được ghi SHA-256 trong `models/manifest.json`.

Kiểm tra trên ảnh mẫu `bus.jpg` và `zidane.jpg` trong Ultralytics: số detection PT/ONNX bằng nhau; IoU thấp nhất lần lượt 0.980/0.908 trên bus và 0.980/0.950 trên zidane cho s/n. Sai khác score lớn nhất 0.2033 cho s và 0.1310 cho n trên bus; cần đánh giá lại confidence trên video C6N. Adapter của ứng dụng khớp tọa độ người với kết quả ONNX Ultralytics trên hai ảnh, lỗi tối đa 0 px.

Đo sơ bộ trên 60 lần lặp cùng ảnh `bus.jpg`, sau 5 lần warmup; bao gồm tiền xử lý, inference và hậu xử lý:

| Model | Backend | FPS | p95 |
|---|---|---:|---:|
| YOLO26s | DirectML | 39.01 | 27.2 ms |
| YOLO26n | DirectML | 63.82 | 17.1 ms |
| YOLO26n | CPU | 26.26 | 39.6 ms |

Đây là phép đo ảnh lặp, không đại diện cho FPS luồng RTSP, tải máy thực tế hoặc chất lượng nhận diện C6N ngày/đêm. Chưa nghiệm thu 5 FPS pipeline, 30 lượt xuất hiện, độ trễ Telegram, báo giả, RAM/VRAM hay 72 giờ vận hành.

## V2 M0 — kiểm chứng ngày 2026-10-20

Quyết định: **NEEDS_WORK**; chưa chuyển M1. Quy tắc dữ liệu và tiêu chí còn thiếu nằm trong [hồ sơ M0](v2-m0.md). Người dùng đã chốt ngồi yên/ngủ/nằm nghỉ là bình thường; các ngưỡng và bối cảnh cho bất động cần cảnh báo vẫn chưa đủ để gán nhãn dương.

| Kiểm tra | Kết quả thực tế |
|---|---|
| `.venv\Scripts\python -m pytest -q` | **45 passed**, gồm 8 test backup/restore và 2 test frame mới nhất/frame cũ; 1 cảnh báo deprecation có sẵn của Starlette/httpx |
| `scripts/check_environment.py` | PASS: Python 3.11.15; FFmpeg/ffprobe; DirectML provider khả dụng; checksum hai model V1 khớp; cấu hình và 4 biến bí mật đã đặt (không ghi giá trị) |
| `scripts/check_rtsp.py` | Đọc được metadata RTSP: H.264, **2304 × 1296**; không ghi video, không đo FPS hay reconnect |
| Backup thực tế | `C:/Users/PC/Desktop/rtsp-backups/v1-m0-20261020-verified`; backup và verify thành công, có mã nguồn/config/data/models/lock và checksum từng file |
| Restore thực tế | `C:/Users/PC/Desktop/rtsp-restore-m0-20261020`; khôi phục vào thư mục mới, đổi đường dẫn data/model/ảnh; không ghi đè môi trường gốc |
| Đối chiếu sau restore | **21 sự kiện** khớp toàn bộ trường sau khi đổi đường dẫn ảnh; outbox/attempts/trạng thái gửi, state và sessions khớp; các ảnh tham chiếu tồn tại |
| Mã nguồn/model phục hồi | Import trực tiếp từ `src/` của bản phục hồi; SHA-256 hai ONNX khớp manifest; inference trên ảnh đen 640 × 640 chạy được với backend **DirectML**, không có detection |

Các thử nghiệm trên không khởi chạy worker Telegram hoặc gửi thông báo thật; không chứng minh mọi operator chạy GPU. Backup không chứa `.env` hoặc venv; đọc hướng dẫn bảo quản và phục hồi trong [vận hành](operations.md). Bản phục hồi là bản thử cách ly, không hợp nhất dữ liệu phát sinh sau thời điểm backup. Backup sơ bộ trước đó tại `C:/Users/PC/Desktop/rtsp-backups/v1-m0-20261020` cũng được giữ, dùng bản có hậu tố `-verified` cho kết quả nêu trên.

**Còn thiếu trước PASS M0:** video C6N ngày/đêm có nhãn người/thời gian và các kịch bản của kế hoạch; định nghĩa đầy đủ inactivity (giữ các trường hợp bình thường đã chốt), quy mô bộ đánh giá/cửa sổ ghép và split độc lập; phép đo pipeline FPS/p50/p95/tài nguyên/Telegram; kiểm tra mất mạng/reconnect/restart camera thật và 72 giờ vận hành. Chưa khóa tập test và chưa đặt ngưỡng tùy ý để đánh dấu PASS.

## Video bổ sung — 2026-10-21

Đã kiểm tra 5 video trong `data/benchmark/`: 720 frame / 24 giây, tất cả giải mã được. Các file ghép ảnh dạng độ sâu với RGB (RGB chỉ 320 × 240). Đã chạy detector V1 trên toàn bộ phần RGB và lưu ảnh/bbox/thống kê; có trường hợp bỏ sót người nằm/cắt mép và hai bbox trên cùng người. Chưa xác nhận nguồn video hoặc góc C6N; chưa đủ điều kiện PASS M0. Chi tiết tại [báo cáo kiểm tra video](benchmark-video-review-2026-10-21.md).

## Đợt đo camera trực tiếp rút gọn — bắt đầu 2026-10-21 20:25 (UTC+7)

Theo yêu cầu người dùng, đợt M0 hiện tại đo **1 giờ sơ bộ**, không yêu cầu chờ 72 giờ cho đợt này. Chưa kết luận PASS M0; tiêu chí phát hành M7 và các dữ liệu/nhãn/Telegram còn thiếu được giữ riêng.

Đã bổ sung `scripts/benchmark_live.py`, kiểm tra toàn bộ: **53 test passed** (1 cảnh báo deprecation có sẵn). Môi trường và RTSP kiểm tra lại thành công: H.264 2304 × 1296, hai model đúng checksum, DirectML khả dụng. Trước khi đo không thấy ứng dụng lắng nghe cổng 8000; công cụ đã lấy được khóa instance data.

Đợt đo tại `data/m0-live-20261021-202458/` đã **completed**, từ **20:25 đến khoảng 21:25** cùng ngày, thời lượng **3600,03 giây**. Trạng thái và số liệu nằm trong `summary.json`, `samples.jsonl`, `resources.jsonl`.

**Kết quả cuối đủ một giờ:**

| Chỉ số | Giá trị |
|---|---:|
| Backend | DirectML |
| Frame reader đã nhận | 53.883 |
| Frame đã xử lý | 15.785 |
| FPS trung bình toàn đợt, gồm mở luồng/reconnect | 4,38 |
| Nhận frame → kết quả p50 / p95 | 31 / 32 ms |
| Crop/ROI + inference + hậu xử lý p50 / p95 | 31 / 32 ms |
| Khoảng cách mẫu p50 / p95 | 219 / 266 ms |
| Lỗi inference / frame cũ bị loại | 0 / 0 |
| Thời gian nhận frame đầu | 4,30 giây |
| Tự hồi phục sau dừng FFmpeg con thử một lần | 5,23 giây |
| CPU Python trung bình, phần trăm một lõi | 25,49% |
| RAM RSS Python nhỏ nhất / lớn nhất | 170,41 / 379,85 MiB |
| Commit Python đầu / cuối | 698,37 / 855,29 MiB |
| RAM RSS FFmpeg nhỏ nhất / lớn nhất | 210,25 / 244,64 MiB |
| GPU utilization trung vị / lớn nhất (toàn GPU) | 15 / 20% |
| VRAM nhỏ nhất / lớn nhất (toàn GPU) | 1.388 / 2.306 MiB |

FPS đo được hiện **chưa đạt mục tiêu 5 FPS**, không tự kết luận PASS dựa vào tốc độ inference riêng. ROI hiện tại chỉ ở phần dưới bên phải ảnh (x chuẩn hóa 0,6826–0,9981, y 0,6886–0,9975), confidence 0,5; người ngoài ROI không được tính. Số frame có người chưa có nhãn đối chiếu nên không dùng làm độ chính xác hoặc báo giả.

Tài nguyên được ghi khoảng 10 giây/lần, có 359 mẫu GPU: RAM riêng Python/FFmpeg; CPU Python theo phần trăm một lõi; mức dùng GPU/VRAM toàn GPU. Stderr trống. Commit Python có tăng trong đợt; số liệu này chưa đủ để xác nhận hoặc bác bỏ rò rỉ bộ nhớ dài hạn. Đây là phép đo reader/ROI/detector, không gồm web, presence rules, ghi event/ảnh, outbox hoặc Telegram. Không ghi video/ảnh và chưa gửi tin TEST. Dừng FFmpeg con chỉ thử đường tự restart của reader, chưa phải thử ngắt mạng/nguồn camera thật. p95 tính từ lúc ứng dụng nhận frame, không đo được độ trễ nguồn camera. Đã hoàn thành đợt đo một giờ, **M0 tổng thể vẫn NEEDS_WORK** do FPS dưới mục tiêu và các hạng mục dữ liệu/nghiệm thu khác chưa đủ.

## Thử luồng cảnh báo V1 trực tiếp — 2026-10-21 21:35 (UTC+7)

Theo yêu cầu thử luồng V1, đã khởi động ứng dụng thật bằng `python -m camera_guard --config config/config.yaml` tại `http://127.0.0.1:8000`. Trước khi chạy: 21 sự kiện, outbox rỗng, monitoring đã bật, presence chưa active; không thay đổi ROI, lịch hoặc ngưỡng. Cấu hình hiện tại cần 10 frame xác nhận, vắng người liên tục 30 giây mới kết thúc đợt. Web trả 200 ở trang chủ và API status trả 401 khi chưa đăng nhập.

- Đã gửi một ảnh TEST; hàm Telegram trả thành công. Lệnh sau đó lỗi console cp1252 khi in tiếng Việt, không phải lỗi gửi. Đã đổi riêng thông báo CLI sang ASCII và không gửi lại TEST.
- Pipeline thật tạo sự kiện `9c14108c03764f7b97a4be696711c1a9`, `person_present`, lúc **21:35:27,449**. Ảnh JPEG **2304 × 1296** tồn tại và kiểm tra đọc được; outbox chuyển **sent**, **1 lần thử**, không có last_error.
- Thời gian từ timestamp frame nhận tại ứng dụng đến thời điểm ghi trạng thái sent sau phản hồi Telegram: **10,915 giây**. Chỉ một mẫu, chưa phải p50/p95; không phải thời gian từ camera phát hình hoặc điện thoại hiển thị thông báo.
- Ngày **2026-10-22**, người dùng xác nhận đã thực hiện đủ bước 1–4: kiểm tra ảnh TEST/cảnh báo, ra khỏi ROI ít nhất 40 giây, quay lại và ở lại thêm 15 giây không nhận thêm thông báo. Ghi nhận **PASS cho kịch bản tương tác này** theo xác nhận người dùng, không suy rộng thành độ chính xác toàn bộ dữ liệu hoặc bảo đảm Telegram luôn gửi đúng một lần.
- Đối chiếu SQLite ngày 2026-10-22: hai sự kiện người gần nhất lúc **21:10:58,786** (`6be91fa85cd44b2d857e25b5b6cace68`) và **21:12:11,451** (`7662d3e3751b48f3b42cb317dceeae8e`) đều `sent`, mỗi sự kiện 1 lần thử, không last_error và ảnh còn tồn tại. Không có timeline gán nhãn liên tục để tự đối chiếu chính xác toàn bộ 15 giây; bằng chứng không báo thêm trong khoảng ở lại là xác nhận trực tiếp của người dùng.

Ứng dụng được để chạy cho bước thử tương tác. Log khởi động ở `data/v1-flow-test.stderr.log`, log ứng dụng ở `data/logs/`. Đây là vận hành thật: các đợt có người tiếp theo và camera offline có thể gửi Telegram theo cấu hình V1. Đã đạt kịch bản vào/ra ROI và không báo thêm trong 15 giây ở lại; còn kiểm thử có kiểm soát ngắt/reconnect camera và restart ứng dụng, cùng các hạng mục M0 khác. Các sự kiện camera_offline trong lịch sử chưa có xác nhận thao tác/thời gian đối chiếu nên chưa tự tính là PASS thử lỗi mạng/restart.

## Chuyển M1 theo ngoại lệ phát triển — 2026-10-22

Người dùng xác nhận mất kết nối camera đã đạt; yêu cầu bỏ qua thử restart và hoãn quay video C6N, cho phép phát triển tiếp bằng 5 video mẫu. Ghi restart **waived**, dữ liệu tại chỗ **deferred**, không chuyển thành kết quả PASS đã kiểm chứng. M0 vẫn thiếu bằng chứng nghiệm thu, được cho phép vượt mốc riêng để làm M1 offline.

Đã chuẩn bị ONNX SDK RTMO-s chính thức, khóa checksum, thêm adapter 17 keypoint, kiểm tra checker/schema, CPU/DirectML parity và profiling DML/CPU thật. Thử 150 frame từ 5 clip mẫu, 2 ảnh nhiều người và 2 ảnh sự kiện C6N có sẵn. RTMO DML khoảng 27–32 FPS trên clip mẫu (chỉ preprocessing/inference/postprocessing); kết quả detector so với V1 thay đổi tùy góc, chưa thay V1. **63 pytest passed**, Node ROI checks passed. Chi tiết, nguồn và các mục M1 chưa đủ PASS ở [hồ sơ M1](v2-m1.md).

## M1 bổ sung — local export và checkpoint parity

Đã xuất tại máy static batch=1 cho 640 và 480, full ONNX checker và ORT CPU đạt, khóa riêng `requirements/requirements-pose-export.lock`. Checkpoint gốc đúng SHA-256; numerical PyTorch/ONNX parity đạt trên cùng 150 frame ở mỗi kích thước, cùng ảnh nhiều người/không người. Đây là đối chiếu chuyển đổi model, chưa phải đánh giá accuracy trên nhãn thực tế. Bản 480 đạt DML **35,84–37,95 FPS** trên mẫu so với khoảng 27–32 FPS ở 640; chưa chọn thay model V1 do chất lượng tùy góc chưa đủ kết luận. **70 pytest passed**, Node checks passed.

Thử live RTMO 120 giây tại `data/m1-live-pose-20261022/`: **0 frame**, camera và kết nối TCP RTSP timeout. Không tính là PASS; cần camera kết nối lại để đo FPS/latency/tài nguyên. Đã hỏi người dùng kiểm tra camera. Các phần numerical parity/export đã hoàn tất, không chạy lại chỉ vì camera chưa sẵn sàng. [Báo cáo M1](v2-m1.md) ghi các ngưỡng, hash và phần còn thiếu.

## Kiểm tra lại C6N — 2026-10-24

`scripts/check_rtsp.py` chạy ngoài sandbox đã đọc được stream **H.264, 2304 × 1296**. Lần gọi trong sandbox bị timeout, không dùng kết quả đó kết luận camera hỏng. Kết nối RTSP đã khôi phục.

Thử khởi động phép đo RTMO 120 giây ban đầu bị khóa instance trước khi tạo output; ứng dụng V1 đang lắng nghe tại `127.0.0.1:8000` (PID quan sát 16024). Người dùng sau đó xác nhận đã dừng V1; chạy lại thành công bằng một reader, giữ nguyên cấu hình camera/ROI.

### Kết quả RTMO-s 640 DirectML live

**PASS cho chẩn đoán pipeline kỹ thuật**, theo ngưỡng đã ghi trước ở `data/m1-live-criteria.json`. Báo cáo và 12 mẫu tài nguyên ở `data/m1-live-pose-20261024/`.

| Chỉ số | Kết quả | Ngưỡng chẩn đoán |
|---|---:|---:|
| Thời lượng gồm kết thúc profiling | 122,672 giây | ≥120 giây |
| Frame nhận / xử lý | 1.683 / 1.659 | Có frame thực |
| Processed FPS | 13,52 | ≥5 |
| Nhận frame → kết quả p50 / p95 | 32 / 47 ms | p95 ≤200 ms |
| Lỗi inference / frame cũ | 0 / 0 | 0 / 0 |
| Phục hồi sau restart FFmpeg | 5,203 giây | ≤15 giây |
| RSS Python+FFmpeg lớn nhất | 1.361,41 MiB | ≤2.048 MiB |
| VRAM toàn GPU lớn nhất | 1.894 MiB | ≤5.500 MiB |

Frame đầu sau 4,187 giây, reader không có lỗi. CPU Python trung bình 64,82% một lõi. Khoảng cách mẫu p50/p95 78/94 ms; lớn nhất 5,234 giây do chủ động restart FFmpeg. Profile có 255.486 sự kiện DML và 24.885 CPU; không tuyên bố mọi operator đều chạy GPU. Pose trên toàn ảnh, ROI chỉ để đếm; không tạo event/ảnh hoặc gửi Telegram. Phép đo đã kết thúc, chưa tự khởi động lại V1.

RSS Python tăng 299,95 → 1.109,81 MiB trong đợt có profiling; cần phép đo dài hơn không profiling để đánh giá bộ nhớ. Độ trễ trên tính từ nhận frame, chưa đo camera → kết quả. Chưa có nhãn chất lượng ngày/đêm, nên kết quả này không thay PASS nghiệm thu toàn M1 hoặc độ chính xác cảnh báo.

### Đối chiếu không profiling cùng ngày

Chạy `--no-profile --seconds 300`, báo cáo tại `data/m1-live-memory-20261024/`: **4.335 frame**, **14,45 FPS**, p95 **47 ms**, không lỗi inference/frame cũ/reader; phục hồi FFmpeg **5,25 giây**. 30 mẫu tài nguyên: RSS Python+FFmpeg tối đa **631,19 MiB**, VRAM toàn GPU tối đa **1.942 MiB**. Sau giây 60, RSS Python dao động **370,51–387,24 MiB**, đầu/cuối **386,38/370,51 MiB**, commit đầu/cuối **952,02/950,37 MiB**. Không thấy tăng liên tục trong đợt ngắn; chưa đủ kết luận nhiều giờ. Phép đo đạt các ngưỡng chẩn đoán live đã ghi trước; không thay nghiệm thu chất lượng/độ trễ nguồn. **72 pytest passed**, Node ROI checks passed sau thay đổi tùy chọn profiling.

## Baseline V2 tích hợp — 2026-10-24

Theo yêu cầu tiếp tục, phần độ trễ nguồn được ghi waived cho phát triển. Đã triển khai ByteTrack, quality gate, temporal/FSM, clip H.264, migration schema 2, công tắc cảnh báo, feedback và các API có xác thực. [Hồ sơ V2](v2-implementation.md) ghi ngưỡng phát triển, giới hạn, cách vận hành và bằng chứng.

Replay cuối `data/v2-replay-20261024-r3/`: 122 mẫu/5 clip, tạo một nghi ngã ở fall-01-cam0 lúc 3,4 giây và một ở fall-02-cam1 lúc 2,2 giây; sit_down không tạo nghi ngã. Hai góc còn lại không xác nhận được, chưa đủ PASS chất lượng. Không tính bốn video là bốn sự kiện độc lập, không dùng số này làm recall test cuối; dữ liệu đã dùng phát triển baseline.

Full-app diagnostic tại `data/v2-integrated-live-20261024-6fps/`: **654 frame pose / 120,890 giây = 5,41 FPS** toàn đợt gồm khởi động luồng/reconnect. V2 status sau frame đầu báo 5,7 FPS, p95 nhận frame → kết quả **47 ms** trên tối đa 300 mẫu gần nhất. V1+V2 đều DirectML, một reader; restart FFmpeg phục hồi, không model error được polling. RSS Python+FFmpeg tối đa **747,82 MiB**, VRAM toàn GPU **2.054 MiB** (12 mẫu). Có một ảnh giả lập gửi trong DB riêng, không gọi Telegram mạng. **97 pytest passed**, Node ROI/syntax và pip check đạt. Replay decoder timestamps tại `data/v2-replay-20261024-pts/` khớp kết quả trên mẫu CFR. Chưa PASS nghiệm thu thực địa, không tự bật gửi V2 trong cấu hình thật.
