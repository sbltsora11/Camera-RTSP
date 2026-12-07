# Vận hành

## Tải clip sự kiện V2

Clip nghi té ngã và nghi bất động mới dài khoảng 45 giây: 5 giây trước và 40 giây sau cảnh báo, MP4 5 FPS, tối đa 640×360. Trong Lịch sử sự kiện, chờ clip tạo xong rồi bấm Tải clip. Thời gian chờ gồm 40 giây thu hình sau cảnh báo và thời gian encode; ảnh cảnh báo Telegram vẫn gửi ngay theo luồng hiện có. Clip cũ không được kéo dài. Camera mất hình, reset hoặc chạm giới hạn tài nguyên có thể làm clip thiếu đoạn và được đánh dấu trên web. Khởi động lại ứng dụng sau khi cập nhật code để áp dụng.

## Trước khi chạy

Chạy `scripts/check_environment.py` trước; script chỉ báo biến bí mật đã được đặt hay chưa, không in giá trị. Sau đó kiểm tra `RTSP_URL` bằng `scripts/check_rtsp.py`, gửi ảnh thử chủ động bằng `scripts/check_telegram.py`, và đo cả hai model với video ngày/đêm C6N bằng `scripts/benchmark.py`. Cấu hình thực tế ở `config/config.yaml`, secret ở `.env`, model ở `models/weights/`. Không đưa các file này vào Git.

## Đổi mật khẩu web

Trong dashboard, mở **Cài đặt → Đổi mật khẩu đăng nhập** rồi nhập mật khẩu hiện tại và mật khẩu mới (12–1024 ký tự). Sau khi lưu, mọi phiên đăng nhập của dashboard bị đóng. Đăng nhập lại bằng mật khẩu mới.

Hash mới nằm trong SQLite và có hiệu lực sau khi khởi động lại. Nếu quên mật khẩu, dùng `python -m camera_guard --hash-password` để tạo hash mới, thay giá trị `WEB_ADMIN_PASSWORD_HASH` đang dùng và khởi động lại ứng dụng. Khi giá trị cấu hình thay đổi, ứng dụng áp dụng hash cấu hình mới và thu hồi các phiên hiện có. Bản sao lưu SQLite chứa hash quản trị và cần được lưu riêng tư.

## Trạng thái và lỗi

- **Mất camera:** kiểm tra nguồn, Wi-Fi/LAN, RTSP URL và quyền RTSP. Reader tự khởi động lại FFmpeg sau 10 giây thiếu frame và reconnect theo backoff tối đa 30 giây.
- **Lỗi model:** kiểm tra manifest, file ONNX và DirectML. Nếu DirectML lỗi khi inference, ứng dụng thử YOLO26n trên CPU. Xem backend thực tế trong Chẩn đoán.
- **Telegram lỗi:** kiểm tra token/chat tại máy. 401/403 dừng retry đến khi sửa và khởi động lại. 429 và lỗi mạng được retry trong tối đa 15 phút; gửi TEST là hành động chủ động.
- **Ảnh đã hết hạn:** metadata sự kiện vẫn còn tối đa 30 ngày. Ảnh tối đa 7 ngày và 1 GB, trừ ảnh của hàng đợi gửi còn hiệu lực.

Log xoay vòng trong `data/logs/`, tối đa 5 bản sao × 10 MB. SQLite trong `data/events.sqlite3`; trước khi nâng cấp bản phát hành, sao lưu cả `data/` và `config/config.yaml`. Máy phải bật và không sleep.

## Sao lưu V1 và khôi phục thử trước V2

Dừng ứng dụng và tạm dừng tác vụ tự khởi động trong thời gian sao lưu. Chạy từ thư mục dự án; script dùng khóa instance hiện có và từ chối khi ứng dụng còn chạy. Đích phải là thư mục mới ngoài dự án và ngoài thư mục data; không ghi đè backup cũ.

```powershell
.venv\Scripts\python scripts/backup_v1.py backup ..\rtsp-backups\v1-before-v2
.venv\Scripts\python scripts/backup_v1.py verify ..\rtsp-backups\v1-before-v2
.venv\Scripts\python scripts/backup_v1.py restore ..\rtsp-backups\v1-before-v2 ..\rtsp-restore-test
```

Backup gồm data (SQLite nhất quán với WAL và media), cấu hình thực tế, mã nguồn/scripts/tests/deploy, lock dependency và thư mục models. Mỗi file có SHA-256 trong `backup.json`; SQLite phải qua integrity/foreign-key check, schema 1/2 và kiểm tra ảnh/clip được tham chiếu. `.env` và virtualenv không được sao chép. Thư mục backup chứa ảnh, log và dữ liệu phiên đăng nhập; giữ trong nơi riêng có quyền truy cập phù hợp, không đưa vào Git hoặc chia sẻ công khai.

Restore kiểm tra backup trước, tạo thư mục mới và đổi đường dẫn data/model/ảnh/clip sang bản phục hồi; không chạy dịch vụ hoặc gửi thông báo. Để thử chạy web/model, cài lock vào venv mới và dùng secret thử được quản lý riêng. Không dùng bot/chat thật khi thử worker với outbox phục hồi. Sau khi đổi đường dẫn, bản làm việc giữ manifest nguồn dưới tên `restored-from.json`; dùng lệnh verify trên backup gốc bất biến.

Không dùng restore để ghi đè môi trường đang vận hành. Sự kiện phát sinh sau backup vẫn ở DB hiện tại và không được tự hợp nhất vào bản phục hồi. Việc quay lại binary V1 sau migration V2 cần quy trình tương thích/đối soát riêng; xem [hồ sơ M0](v2-m0.md).

## Đo camera trực tiếp cho M0

`scripts/benchmark_live.py` dùng một reader FFmpeg và detector V1 với ROI/confidence hiện tại. Chạy riêng khi ứng dụng đã dừng; dùng khóa thư mục data để tránh mở thêm reader song song. Không mở web, ghi ảnh/video, tạo event hoặc gửi Telegram. Đợt này đo đọc frame, crop/ROI và nhận diện, chưa phải phép chạy toàn ứng dụng.

```powershell
# Kiểm tra ngắn hoặc một giờ; mỗi lần dùng một thư mục output mới.
.venv\Scripts\python scripts/benchmark_live.py --seconds 60 --output data/m0-smoke
.venv\Scripts\python scripts/benchmark_live.py --seconds 3600 --output data/m0-one-hour
```

Thời lượng tối đa một giờ. Công cụ ghi `samples.jsonl`, `resources.jsonl` và `summary.json` cập nhật khoảng 10 giây/lần. Sau 30 giây nhận luồng, thử dừng đúng FFmpeg con do phép đo tạo một lần và ghi thời gian reader tự kết nối lại. Không ngắt nguồn/mạng camera, không thay thế phép thử mất mạng hoặc reboot thật.

Số liệu gồm FPS đã xử lý, p50/p95 nhận frame → kết quả, thời gian inference, khoảng cách mẫu, frame cũ, lỗi inference; RAM Python/FFmpeg trên Windows, CPU Python theo phần trăm một lõi, mức dùng GPU/VRAM toàn GPU. CPU chưa gồm FFmpeg; VRAM/GPU có thể gồm ứng dụng khác. Latency nhận frame không phản ánh backlog/độ trễ từ nguồn camera. Thời gian đầu nạp luồng và reconnect được tính trong FPS trung bình toàn đợt.

Để dừng sớm, tạo file tên `STOP` trong đúng thư mục output, ví dụ `New-Item -ItemType File data/m0-one-hour/STOP`. Công cụ sẽ đóng reader và nhả khóa; không xóa dữ liệu. Giữ máy/camera bật, không sleep trong đợt đo. `completed` chỉ nghĩa là kết thúc thời lượng, không tự đánh dấu PASS M0; kiểm tra số frame, lỗi và các tiêu chí còn lại.

M1 dùng thêm `--pose-model models/weights/rtmo-s.onnx` để đo RTMO toàn ảnh. Chế độ này bỏ giới hạn 5 FPS V1, đo khả năng xử lý frame mới; ROI chỉ dùng đếm sau pose, không cắt ảnh inference. Ghi profile ORT, không tạo alert. Không đánh dấu đạt nếu camera không trả frame dù summary đã `completed`. Xem `docs/v2-m1.md` cho tiêu chí và kết quả.

Để đo bộ nhớ khi không thu sự kiện profiling ORT, thêm `--no-profile`. Giữ nguyên model/camera, dùng thư mục mới; `profiling_enabled` trong summary phải là `false`. Vẫn ghi timings và tài nguyên mỗi 10 giây. So sánh RSS/commit sau thời gian khởi động, không dùng mẫu trước frame đầu làm mức ổn định. Đợt ngắn chỉ phát hiện mức tăng rõ rệt, chưa xác nhận ổn định dài hạn.

```powershell
.venv\Scripts\python scripts/benchmark_live.py --seconds 300 --pose-model models/weights/rtmo-s.onnx --no-profile --output data/m1-memory-new-run
```

### Đo độ trễ nguồn C6N

Đo này cần mốc thời gian nhìn thấy trong cảnh, không lấy `received_mono` làm thời điểm camera chụp. Có thể dùng đồng hồ hiển thị mili giây trên màn hình trước C6N, đồng bộ với máy chạy ứng dụng; ghi lại sai số đồng bộ trước khi đo. Nếu không biết sai số đồng hồ, chỉ ghi phép đo tham khảo, chưa kết luận PASS.

Lấy ít nhất 20 cặp thời gian trong điều kiện bình thường, và lấy lại sau reconnect: thời gian đồng hồ trong frame, thời gian máy khi nhận frame và khi pose hoàn tất. Tính camera → kết quả bằng thời gian hoàn tất trừ thời gian nhìn thấy trong frame, báo p50/p95/max cùng sai số đọc/đồng bộ. Không lấy đồng hồ trên trang web đã tải trước hoặc OSD camera chưa kiểm chứng làm nguồn đáng tin cậy. Chốt giới hạn độ mới trước đợt nghiệm thu; frame vượt giới hạn hoặc không xác minh được độ mới phải là `UNKNOWN` trước khi bật cảnh báo V2.

## Lỗi kết nối web trên Windows

### Bật V2 rồi web báo Failed to fetch

Kiểm tra trước tiến trình cổng 8000 có còn chạy không. Ngày 2026-10-24 đã ghi nhận Windows Application Error 1000: `onnxruntime_pybind11_state.pyd`, exception `0xc0000005`, làm chết tiến trình web khi dùng pose V2. Đây là lỗi native nên `try/except` Python không giữ được tiến trình.

V2 hiện chạy trong một tiến trình pose riêng, nhận từng frame từ reader có sẵn qua IPC; không mở camera thứ hai. Chỉ có một yêu cầu pose đang xử lý; chờ nạp model tối đa 20 giây, inference tối đa 2 giây. Worker chết/hết thời gian chờ sẽ bị đóng, V2 chuyển UNKNOWN và hiển thị lỗi, web/V1 tiếp tục vận hành. Bật/tắt V2 hoặc lưu cấu hình đóng worker cũ trước khi tạo worker mới; shutdown dọn tiến trình con. Không tự suy luận pose từ YOLO hay ngầm đổi sang CPU. Có thể tắt/bật lại phân tích V2 để thử nạp lại sau lỗi.

Diagnostic full-app ghi thêm RAM `pose_worker` bên cạnh `python` và `ffmpeg`; phải cộng cả ba khi đánh giá ngân sách RAM mới. Kiểm thử dùng tiến trình con thoát ngay, bị terminate và treo inference; test API xác nhận `/api/v1/status` vẫn trả 200 sau lỗi worker. Cô lập tiến trình giảm phạm vi ảnh hưởng của lỗi pose, chưa chứng minh mọi lỗi driver/GPU hoặc chạy dài hạn đã được xử lý.

### Ảnh đứng yên nhưng timestamp nhận vẫn tăng

Không dùng riêng thời điểm nhận hoặc HTTP 200 làm bằng chứng hình đang cập nhật. So sánh nội dung JPEG ở nhiều thời điểm, đối chiếu đồng hồ OSD nếu có. Reader xuất rawvideo với `-fps_mode passthrough` để FFmpeg không tự nhân bản frame khi timestamp nguồn nhảy; watchdog vẫn xử lý trường hợp không đọc được frame. Timestamp nhận tại máy không phải timestamp camera chụp.

Ngày 2026-10-24, preview C6N có cùng SHA-256 trong 6 mẫu liên tiếp, OSD giữ 21:20:49 dù timestamp nhận đã tới 21:25. Sau cập nhật tùy chọn và khởi động lại đúng app/FFmpeg con, 8 mẫu liên tiếp khác nhau; kiểm tra tiếp vẫn thay đổi. Bằng chứng cục bộ ở `data/freeze-diagnostic/result.json`. Test FFmpeg tổng hợp hai frame cách timestamp 5 giây xác nhận chỉ nhận hai frame, không sinh frame lặp. Không coi đây là kiểm chứng mọi dạng treo từ phần cứng camera.

### Request HTTP sai hoặc client ngắt kết nối

Truy cập trực tiếp bằng **http://127.0.0.1:8000**, không dùng https trên cổng HTTP này. `Invalid HTTP request received` nghĩa là server không phân tích được request; TLS/HTTPS gửi vào cổng HTTP là một trường hợp tái hiện được. Cảnh báo không tự chứng minh camera hoặc model lỗi. Nếu dùng HTTPS, cần reverse proxy TLS theo hướng dẫn LAN thay vì đổi riêng tiền tố URL.

Trên Windows, entrypoint `python -m camera_guard` dùng SelectorEventLoop cho web để tránh traceback Proactor khi phía client reset kết nối. FFmpeg/camera vẫn chạy bằng thread/Popen. Sau khi cập nhật code, Ctrl+C rồi chạy lại app để tiến trình dùng vòng lặp mới. Không tắt toàn bộ cảnh báo mạng: request sai vẫn được báo 400 và server tiếp tục nhận HTTP hợp lệ. Kiểm thử hồi quy có TLS gửi nhầm cổng và 10 kết nối bị reset, sau đó HTTP vẫn trả 200 mà không xuất hiện callback WinError 10054.

HTTP protocol nhận diện riêng TLS ClientHello gửi nhầm cổng, kể cả bị chia thành nhiều gói TCP. Lần đầu ghi cảnh báo rõ `HTTPS/TLS received on HTTP port` kèm địa chỉ client; các probe HTTPS lặp vẫn bị từ chối 400 nhưng không in dồn cảnh báo. Request HTTP sai kiểu khác vẫn giữ cảnh báo của Uvicorn. Không ghi nội dung request. Log web đi cùng `data/logs/camera-guard.log`, không dùng mã màu ANSI trong cửa sổ start.bat. Thay đổi này không bật HTTPS; nếu trình duyệt tự nâng cấp địa chỉ, cần truy cập HTTP hoặc cấu hình reverse proxy TLS.

### Reverse proxy và Thử video

Chỉ chuyển tiếp các đường dẫn phục vụ giám sát `/` (khớp chính xác), `/static/` và `/api/v1/`. Từ chối các đường dẫn còn lại, bao gồm `/demo` và toàn bộ `/demo/`, sau khi chuẩn hóa URL. Giữ hostname công khai khi chuyển tiếp và đặt `web.secure_cookie: true` nếu proxy phục vụ HTTPS. Để mở **Thử video**, dùng trình duyệt trên máy chủ và truy cập trực tiếp qua `http://127.0.0.1:8000` hoặc điểm cuối HTTPS trực tiếp tương ứng khi cookie yêu cầu HTTPS.

Khi nghiệm thu trên máy đích, ghi FPS V1 tại **Tổng quan → Chẩn đoán** trong cùng điều kiện trước và trong khi phát MP4. Nếu giám sát bật V2, ghi thêm FPS V2 và số frame bị bỏ qua. Ghi model, clip, thời lượng mẫu và tình trạng kết nối RTSP để so sánh hai đợt đo. Nếu thiếu camera, model hoặc clip phù hợp, ghi điều kiện còn thiếu.

Ngày 2026-12-07, RTMO chạy bằng DirectML và xử lý 28 mẫu từ clip kiểm tra cục bộ. Nguồn RTSP trả `TimeoutExpired` trước và trong lúc phát MP4. Phép so sánh FPS cần chạy lại khi camera trả khung hình.

## Cảnh báo mất tín hiệu và vùng quét V1.1

Web báo mất camera khi frame cũ hơn 2 giây. Sau 5 giây không có frame (kiểm tra mỗi giây), ứng dụng tạo một sự kiện `camera_offline` và gửi văn bản Telegram gồm tên/ID camera, thời gian và mã sự kiện. Áp dụng cả khi khởi động chưa có frame hoặc thiếu RTSP_URL, không phụ thuộc nút tạm dừng hay lịch cảnh báo người. Trạng thái đợt mất được lưu SQLite: restart khi vẫn mất camera không tạo thêm sự kiện; nhận frame mới rồi mất tiếp mới tạo đợt mới. Hàng đợi vẫn giới hạn 100 sự kiện và retry trong 15 phút; sự kiện hết hạn/lỗi vẫn hiện trong lịch sử. Telegram không có khóa chống trùng: nếu server nhận tin nhưng phản hồi bị mất, retry hoặc khôi phục lần gửi đang dở có thể gửi lại cùng mã sự kiện.

Chọn vùng tại Cài đặt → Vùng theo dõi bằng nhấp/chạm, Hoàn tác hoặc JSON tọa độ 0–1, rồi **Lưu cấu hình**. Chọn **Toàn khung hình** rồi lưu để dùng `roi: []`. Với đa giác, chỉ khung bao được đưa vào model và phần ngoài đa giác bị che; kết quả được đưa về tọa độ ảnh gốc trước khi lọc tâm cạnh đáy khung người, kể cả điểm trên biên. Ảnh xem trước và ảnh cảnh báo giữ toàn khung hình. ROI nhỏ có thể cắt mất ngữ cảnh hoặc cơ thể người; thử cùng video ngày/đêm để đo FPS, báo đúng/sai và điều chỉnh vùng trước khi dùng.

Nghiệm thu trên C6N: ngắt RTSP dưới 5 giây rồi lâu hơn 5 giây; xác nhận chỉ một sự kiện mỗi đợt dài. Restart trong lúc mất tín hiệu, kết nối lại rồi ngắt tiếp; lặp lại khi tạm dừng và ngoài lịch. Kiểm tra retry khi mạng Telegram lỗi. Chọn ROI sát mép và vùng nhỏ, cho người đi qua biên, đối chiếu ảnh và lịch sử. Các kiểm thử tự động không thay thế bước thử camera thật này.

## LAN và Task Scheduler

Mặc định web chỉ bind `127.0.0.1:8000`. Sau khi tạo mật khẩu quản trị, đặt host LAN và chỉ mở Windows Firewall ở profile Private. Không chuyển tiếp port router.

Chạy `deploy/windows/install_task.ps1` trong PowerShell bằng đúng tài khoản Windows sẽ vận hành ứng dụng. Script sẽ yêu cầu credential một lần để Task Scheduler có thể chạy sau reboot ngay cả khi chưa đăng nhập; không in mật khẩu ra màn hình. Kiểm tra bằng `Start-ScheduledTask -TaskName CameraGuard`, sau đó xem `Get-ScheduledTaskInfo -TaskName CameraGuard`. Chỉ xác nhận hoàn tất sau khi đã thử dưới đúng tài khoản và reboot thực tế.
