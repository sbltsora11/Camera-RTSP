# Kế hoạch V1: Giám sát Ezviz C6N, web tương tác và cảnh báo Telegram

## 1. Mục tiêu và phạm vi đã chốt

V1 giám sát một camera Ezviz C6N qua RTSP, xử lý tại máy và gửi ảnh khi xuất hiện người trong vùng theo dõi.

- Máy triển khai: Intel Core i5-10400F, NVIDIA GTX 1060 6 GB, Windows 10 Pro 64-bit.
- Kênh thông báo duy nhất: Telegram; tạo bot bằng BotFather, bot gửi ảnh vào chat cá nhân hoặc nhóm đã cấu hình.
- Chỉ gửi và lưu ảnh; chưa ghi hoặc gửi clip.
- Báo một lần cho mỗi đợt có người, không nhắc liên tục khi người vẫn ở trong vùng.
- Tự kết nối lại camera, thử gửi lại khi lỗi mạng và lưu lịch sử sự kiện tại máy.
- Có web tương tác trong V1: xem ảnh camera cập nhật, xem sự kiện, bật/tắt cảnh báo và chỉnh cấu hình theo dõi.
- Web phục vụ máy tính và điện thoại cùng mạng Wi-Fi/LAN, theo lựa chọn đã chốt. Truy cập từ ngoài nhà không thuộc V1.
- V1 không có Zalo, nhận diện danh tính, té ngã hoặc phân tích dấu hiệu nghi đột quỵ.

## 2. Lựa chọn model và cấu hình máy

### Model chính: YOLO26s

Dùng model detection pretrained `yolo26s.pt`, xuất sang ONNX để chạy nhận diện. Không huấn luyện model trong V1. Chỉ giữ kết quả thuộc lớp `person`; việc lọc lớp không đồng nghĩa model chỉ tính toán cho một lớp.

Lý do chọn: V1 chỉ có một camera và mục tiêu 5 FPS, nên ưu tiên chất lượng phát hiện hơn tốc độ tối đa. Theo benchmark COCO chính thức, YOLO26s đạt mAP50–95 end-to-end 47.8, so với 40.1 của YOLO26n. Đây là số đo trên toàn bộ lớp COCO, không phải tỷ lệ nhận đúng người trên camera C6N. [Nguồn Ultralytics](https://docs.ultralytics.com/models/yolo26/).

| Hạng mục | Cấu hình khởi điểm |
|---|---|
| Model chính | YOLO26s detection, pretrained COCO |
| Model nhẹ dự phòng | YOLO26n detection |
| Đầu vào AI | Letterbox 640 × 640, batch 1 |
| Định dạng | ONNX FP32, shape cố định, opset 17 |
| Chế độ đầu ra | End-to-end không NMS; xác minh đầu ra `[1, 300, 6]` khi export |
| Runtime GPU | ONNX Runtime DirectML trên GTX 1060 |
| Tốc độ mục tiêu | 5 frame/giây được xử lý trên GPU |
| Khi GPU lỗi | YOLO26n trên CPU, mục tiêu 2 frame/giây |

Xuất rõ chế độ end-to-end theo phiên bản Ultralytics được khóa; tài liệu hiện tại dùng `nms=False`. Kiểm tra đầu ra gồm tọa độ, score và class; không áp dụng lại bộ giải mã hoặc NMS của YOLOv8 cho đầu ra này. So sánh ONNX với model gốc trên cùng tập ảnh trước khi tích hợp. [Tài liệu đầu ra YOLO26](https://docs.ultralytics.com/models/yolo26/#dual-head-architecture).

DirectML yêu cầu Windows 10 từ phiên bản 1903 và GPU DirectX 12. Dùng một worker inference, `ORT_SEQUENTIAL`, `enable_mem_pattern=False`; không gọi đồng thời cùng một inference session. Xác minh GTX 1060 được sử dụng trong bước kiểm tra môi trường. [Tài liệu ONNX Runtime DirectML](https://onnxruntime.ai/docs/execution-providers/DirectML-ExecutionProvider.html).

### Điều kiện giữ YOLO26s làm cấu hình vận hành

- Benchmark cả YOLO26s và YOLO26n với cùng clip C6N ngày/đêm, cùng runtime, đầu vào và chế độ đầu ra.
- Giữ YOLO26s nếu đạt 5 FPS ổn định, p95 thời gian tiền xử lý + inference + hậu xử lý không quá 200 ms, không hết VRAM và đạt tiêu chí nhận diện ở mục 8.
- Nếu YOLO26s không đạt tốc độ hoặc gây lỗi tài nguyên trong mức sử dụng máy bình thường, chọn YOLO26n nếu model này vượt qua cùng tiêu chí nghiệm thu.
- Nếu cả hai không đạt, xử lý nguyên nhân về luồng, góc camera, ánh sáng hoặc cấu hình trước khi vận hành chính thức.
- Ghi CPU, RAM, VRAM, FPS, độ trễ, số lần báo sai/bỏ sót; không lấy tốc độ trên T4/TensorRT của nhà cung cấp làm tốc độ dự kiến trên GTX 1060/DirectML.
- Khóa phiên bản Python, thư viện, tham số export, file model và checksum sau khi kiểm thử thành công.

Chưa có benchmark thực tế trên máy này. YOLO26s là lựa chọn ưu tiên có bước kiểm chứng, không phải cam kết hiệu năng đã đo.

## 3. Kiến trúc và công nghệ

```text
Ezviz C6N — RTSP/TCP
    → FFmpeg đọc và giải mã luồng
    → Bộ đệm chỉ giữ frame mới nhất
    → YOLO26s / ONNX Runtime DirectML
    → Bộ quản lý đợt xuất hiện
    → Lưu ảnh + SQLite
    → Hàng đợi gửi ảnh Telegram

Trình duyệt máy tính/điện thoại
    ↔ Web + API FastAPI
        ↔ Trạng thái pipeline, bộ đệm ảnh xem trước, SQLite
        → Dịch vụ điều khiển cảnh báo và cấu hình
```

- Python 3.11, môi trường ảo riêng trên Windows; không dùng môi trường Python của ứng dụng khác.
- FFmpeg giải mã trên CPU; OpenCV/NumPy phục vụ tiền xử lý, vẽ khung và tạo JPEG.
- Một kết nối RTSP đã xác minh, dùng chung cho phát hiện và ảnh cảnh báo. Giữ ảnh theo độ phân giải luồng, ánh xạ bounding box từ ảnh letterbox về tọa độ gốc.
- Không giả định đường dẫn RTSP hoặc sub-stream của mọi firmware C6N đều giống nhau. Kiểm tra thực tế bằng VLC/FFmpeg trước.
- Reader, inference và gửi Telegram chạy tách biệt; xử lý chậm hoặc tải ảnh lên không làm tích lũy frame cũ.
- Chạy AI định kỳ cả khi không có chuyển động, để vẫn nhận biết người đứng/ngồi yên. V1 không dùng motion filter làm điều kiện bắt buộc trước AI.
- Telegram dùng HTTP Bot API `sendPhoto`; SQLite lưu sự kiện, trạng thái đợt và hàng đợi gửi.
- Chạy trực tiếp trên Windows; không yêu cầu Docker, go2rtc, CUDA hoặc TensorRT trong V1.

### 3.1. Web tương tác trong V1

Giao diện tiếng Việt, responsive cho máy tính và điện thoại; ba mục điều hướng chính, kèm trang đăng nhập.

| Màn hình | Chức năng V1 |
|---|---|
| Tổng quan | Ảnh camera cập nhật khoảng 1 FPS có thời gian chụp; trạng thái camera, cảnh báo, Telegram; nút bật/tạm dừng cảnh báo; sự kiện gần nhất |
| Sự kiện | Danh sách ảnh có phân trang 20 mục, lọc theo khoảng ngày và trạng thái gửi; mở ảnh lớn, xem thời gian và kết quả gửi Telegram; báo rõ khi ảnh đã hết hạn lưu |
| Cài đặt | Sửa tên camera, confidence, số frame xác nhận, thời gian vắng người, ROI và lịch hoạt động; xem trạng thái cấu hình Telegram và chủ động gửi ảnh thử |

- **Tổng quan:** ưu tiên ảnh camera và trạng thái hoạt động. Thông số model, FPS và backend đặt trong khu vực chẩn đoán mở rộng. Phân biệt rõ đang giám sát, tạm dừng thủ công, ngoài lịch, mất camera và Telegram lỗi.
- **Bật/tạm dừng:** chỉ điều khiển cảnh báo, reader và preview vẫn chạy. Khi tạm dừng, không tạo sự kiện người mới và hủy các thông báo người còn chờ; yêu cầu gửi đang thực hiện có thể đã tới Telegram. Trạng thái tạm dừng được lưu qua restart. Khi bật lại trong lịch, bắt đầu xác nhận người từ đầu; ngoài lịch thì hiện trạng thái chờ lịch.
- **ROI:** vẽ một đa giác trên ảnh tĩnh bằng chuột hoặc chạm, có hoàn tác, xóa vùng và dùng toàn khung hình. Có cách nhập/sửa các điểm bằng bàn phím. Tọa độ lưu chuẩn hóa 0–1 và không đổi khi kích thước màn hình thay đổi.
- **Cài đặt:** nút Lưu chỉ thành công sau khi backend kiểm tra và lưu cấu hình. Ghi YAML theo cách thay file nguyên tử, giữ bản trước nếu ghi lỗi; tuần tự hóa thao tác lưu và phát hiện bản cấu hình cũ để tránh hai tab ghi đè. Cấu hình mới áp dụng ở ranh giới frame tiếp theo; thay ROI/lịch/ngưỡng thì khởi tạo lại trạng thái xác nhận, có thông báo rõ trên form.
- **Thông tin bí mật:** URL RTSP, mật khẩu và bot token được cấu hình tại máy qua `.env`; web chỉ cho biết đã cấu hình hay chưa. V1 không sửa bí mật, đổi model/backend hoặc thêm camera qua web.
- **Gửi ảnh thử:** thao tác chủ động bằng nút có nhãn rõ, tối đa một lần mỗi 30 giây. Dùng ảnh mẫu có chữ TEST, không phụ thuộc camera và không tạo một đợt hiện diện; hiển thị kết quả gửi thật, không báo thành công chỉ vì đã xếp hàng.
- **Bố cục:** nền sáng trung tính, chữ rõ, màu xanh cho thao tác chính; trạng thái luôn có nhãn chữ cùng màu. Nút cảm ứng tối thiểu 44 × 44 px, có focus bàn phím, lỗi đặt cạnh trường và phản hồi đang lưu/đang gửi. Có trạng thái chưa có dữ liệu, mất kết nối và đang tải; không dùng riêng màu sắc để biểu đạt trạng thái.

### 3.2. Công nghệ và cách phục vụ web

- Chọn FastAPI + Uvicorn cho API, Jinja2 + HTML/CSS/JavaScript cho giao diện, phục vụ cùng origin. Tài nguyên giao diện được đóng gói cùng ứng dụng để web vẫn hoạt động khi mất Internet. [FastAPI templates](https://fastapi.tiangolo.com/advanced/templates/).
- Chạy đúng **một Uvicorn worker**, không bật reload khi vận hành. Dùng lifespan để khởi tạo/dừng pipeline đúng một lần; inference và đọc camera chạy ngoài event loop HTTP. Mở thêm tab không tạo thêm model, FFmpeg hoặc kết nối RTSP. [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/).
- Preview là ảnh JPEG cập nhật khoảng 1 FPS, không phải video có âm thanh. Backend tạo ảnh xem trước cạnh dài tối đa 1280 px và dùng chung bản JPEG đã mã hóa cho các trình duyệt. Nếu vẽ bounding box, phải dùng kết quả của đúng frame đó.
- Trạng thái được lấy mỗi 3 giây, danh sách sự kiện mỗi 10 giây khi màn hình tương ứng đang mở. Tạm ngưng polling khi tab bị ẩn; không chồng yêu cầu khi mạng chậm. Nếu frame quá 2 giây, hiển thị ảnh cũ với nhãn mất cập nhật, không gắn nhãn đang trực tiếp.
- Đóng trình duyệt không dừng giám sát. Web mất kết nối phải báo trạng thái chưa xác định, không tự suy ra camera đang bình thường hay đã dừng.
- Mặc định bind `127.0.0.1:8000`; hướng dẫn bật chế độ LAN bằng cấu hình host và firewall Windows trong mạng Private. Không tự mở cổng Internet/router. Tối thiểu kiểm thử đồng thời một máy tính và một điện thoại.
- Một tài khoản quản trị, mật khẩu hash trong `WEB_ADMIN_PASSWORD_HASH`; dùng phiên đăng nhập phía server, cookie HttpOnly/SameSite, CSRF cho thao tác thay đổi và giới hạn thử đăng nhập. Không có mật khẩu mặc định. Khóa truy cập API, ảnh và preview khi chưa đăng nhập; đăng xuất hủy phiên. Dùng HTTPS nếu triển khai trên mạng không tin cậy, cookie Secure khi chạy HTTPS.
- Chỉ mount thư mục tài nguyên giao diện làm static. Ảnh camera đi qua route xác thực, được tra theo mã sự kiện/media; không nhận đường dẫn file tùy ý từ trình duyệt, không mount toàn bộ `data/`. Không đưa token, RTSP URL hoặc ảnh vào log HTTP.

### 3.3. Giao diện API tối thiểu

API ứng dụng có prefix `/api/v1`; số phiên bản API độc lập với phiên bản phát hành sản phẩm. Các route dưới đây đều yêu cầu đăng nhập, ngoài route đăng nhập; thay đổi trạng thái không dùng GET.

| Nhóm | Route | Mục đích |
|---|---|---|
| Phiên đăng nhập | `POST /api/v1/auth/login`, `POST /api/v1/auth/logout` | Tạo/hủy phiên; đăng nhập cũng kiểm tra nguồn yêu cầu |
| Trạng thái | `GET /api/v1/status` | Trạng thái pipeline, lần cập nhật, manual enabled, lịch và trạng thái cảnh báo thực tế |
| Xem trước | `GET /api/v1/cameras/{camera_id}/preview.jpg` | Ảnh JPEG mới nhất; không ghi ảnh preview thành sự kiện |
| Cảnh báo | `PUT /api/v1/cameras/{camera_id}/monitoring` | Đặt trạng thái bật/tạm dừng rõ ràng, không dùng lệnh toggle dễ bị đảo hai lần khi retry |
| Sự kiện | `GET /api/v1/events`, `GET /api/v1/events/{event_id}` | Lọc, phân trang và xem chi tiết |
| Ảnh sự kiện | `GET /api/v1/events/{event_id}/photo` | Ảnh có xác thực; trả trạng thái ảnh không còn khi đã dọn |
| Cấu hình | `GET /api/v1/settings`, `PUT /api/v1/settings` | Chỉ đọc/ghi các trường V1 cho phép; có revision chống ghi đè |
| Telegram | `POST /api/v1/notifications/telegram/test` | Gửi ảnh TEST, trả kết quả hoặc lỗi có thể hiểu được |

Lệnh từ web đi qua dịch vụ điều khiển chung; không thao tác trực tiếp vào worker, file YAML hoặc bảng SQLite trong route. Trạng thái bật cảnh báo thực tế bằng bật thủ công AND đang trong lịch; phát hiện còn phụ thuộc luồng hợp lệ. Bật/tắt được tuần tự hóa với việc tạo sự kiện và lấy mục từ outbox để tránh gửi thêm mục đang chờ sau khi đã tạm dừng.

## 4. Quy tắc phát hiện và thông báo

| Tham số | Mặc định |
|---|---|
| Confidence tối thiểu | 0.5, hiệu chỉnh bằng dữ liệu thực tế trước nghiệm thu |
| Xác nhận có người | 3 frame mới được xử lý liên tiếp có người hợp lệ |
| Kết thúc đợt | Vắng người trong 10 giây liên tục có dữ liệu camera hợp lệ |
| ROI | Toàn khung hình; hỗ trợ một đa giác cấu hình bằng tọa độ chuẩn hóa 0–1 |
| Người thuộc ROI | Tâm cạnh dưới bounding box nằm trong hoặc trên biên ROI |
| Lịch | 24/7; hỗ trợ khung giờ cấu hình, kể cả qua nửa đêm |
| Múi giờ hiển thị | Asia/Ho_Chi_Minh |

1. Khi đang chờ và đủ điều kiện xác nhận, tạo một mã sự kiện, lưu ảnh của frame xác nhận và xếp hàng gửi Telegram.
2. Ảnh có khung quanh người hợp lệ; caption gồm mã sự kiện, tên camera và thời gian chụp. Lưu thời gian UTC trong dữ liệu, đổi múi giờ khi hiển thị.
3. Khi đợt còn hoạt động, không tạo thêm cảnh báo dù có nhiều người hoặc người thứ hai đi vào. V1 theo dõi hiện diện trong vùng, không theo dõi danh tính từng người.
4. Sau khi vắng người đủ 10 giây, kết thúc đợt và sẵn sàng báo lần tiếp theo. Không thêm cooldown 60 giây chặn đợt mới.
5. Mất frame hoặc mất kết nối không được tính là vắng người. Khi luồng trở lại, thời gian xác nhận vắng người phải tính lại từ dữ liệu hợp lệ.
6. Lưu trạng thái đợt qua lần khởi động lại để tránh tự báo trùng khi người vẫn hiện diện. Ở lần chạy đầu tiên, nếu đã có người thì vẫn xác nhận và báo bình thường.
7. Ngoài lịch hoạt động không tạo cảnh báo người; khi bắt đầu khung giờ mới, bắt đầu xác nhận hiện diện lại.

## 5. Khôi phục lỗi và lưu trữ

### Camera và tiến trình

- Bộ đệm frame có kích thước 1, frame mới thay frame cũ; bỏ frame có tuổi quá 2 giây theo thời điểm reader nhận được.
- Watchdog khởi động lại FFmpeg nếu không có frame trong 10 giây. Đọc và xử lý stderr mà không ghi lộ thông tin đăng nhập.
- Reconnect theo backoff 1, 2, 4, 8, 16, tối đa 30 giây; reset sau khi luồng hoạt động ổn định.
- Khi DirectML lỗi, chuyển sang YOLO26n/CPU và ghi rõ chế độ đang chạy. Không âm thầm báo rằng GPU đang hoạt động.
- Dùng Windows Task Scheduler tự chạy khi máy khởi động, chỉ một instance, thử khởi động lại sau 1 phút khi tiến trình thoát lỗi. Kiểm thử dưới đúng tài khoản chạy tác vụ.
- Máy phải bật và không sleep trong thời gian giám sát; việc cấu hình tự chạy cần được nghiệm thu sau reboot.

### Telegram

- Một worker gửi ảnh, trạng thái hàng đợi lưu trong SQLite và khôi phục sau restart.
- Tối đa 100 sự kiện chờ, gồm cả mục đang gửi; khi đầy, hết hạn mục chờ cũ nhất và ghi nguyên nhân. Sự kiện quá 15 phút không gửi muộn nhưng vẫn giữ lịch sử.
- Timeout kết nối 5 giây, timeout đọc phản hồi 15 giây; lỗi mạng/5xx thử lại với backoff từ 1 đến tối đa 30 giây trong thời hạn sự kiện.
- HTTP 429 chờ theo `retry_after`. Lỗi token/quyền truy cập 401/403 ghi rõ và dừng thử gửi cho đến khi sửa cấu hình và khởi động lại; các lỗi 4xx khác đánh dấu sự kiện gửi thất bại.
- Không hứa gửi đúng một lần tuyệt đối: Telegram có thể đã nhận ảnh khi phía gửi bị timeout; retry có thể gây bản trùng. Mã sự kiện trong caption giúp đối chiếu.
- Dùng `sendPhoto` với ảnh JPEG tối đa 2 MB để tải nhanh, giảm chất lượng/kích thước khi cần. [Telegram Bot API](https://core.telegram.org/bots/api#sendphoto).

### Dữ liệu tại máy

- Ảnh lưu tối đa 7 ngày và tổng dung lượng tối đa 1 GB; xóa ảnh cũ nhất khi vượt giới hạn.
- Không xóa ảnh của sự kiện còn chờ gửi hợp lệ; hết hạn các mục cũ trước khi dọn, ghi trạng thái ảnh đã xóa trong lịch sử.
- Metadata sự kiện giữ 30 ngày. Log xoay vòng, tối đa 5 file × 10 MB.
- SQLite tối thiểu lưu mã sự kiện, camera, thời gian, đường dẫn ảnh, trạng thái gửi, số lần thử, lỗi cuối và trạng thái đợt.

## 6. Cấu hình và cấu trúc triển khai

### 6.1. Nguyên tắc tổ chức

Dùng một ứng dụng Python chia module theo trách nhiệm. V1 chạy trong một tiến trình, gồm web server và các worker đọc camera, inference, gửi thông báo; chưa cần microservice, message broker hoặc hệ plugin động. Cấu trúc dùng chung qua các phiên bản, không tạo các bản sao `src/v1`, `src/v2`.

Cây dưới đây là cấu trúc mục tiêu khi triển khai. Các mục ghi `[V1.x]`, `[V2]` hoặc `[sau này]` chỉ là vị trí mở rộng; chưa tạo module rỗng hoặc viết chức năng tương ứng trong V1. Các file dữ liệu, cấu hình cá nhân và trọng số được sinh hoặc tải khi cài đặt/chạy, không đưa vào Git.

### 6.2. Cấu trúc thư mục

```text
rtsp/
├── plan.md
├── README.md                          # Cài đặt và chạy nhanh
├── pyproject.toml                     # Package, dependency và cấu hình công cụ
├── requirements.lock                  # Phiên bản runtime đã kiểm thử
├── .gitignore
├── .env.example                       # Tên biến môi trường, chỉ có placeholder
├── .env                               # Bí mật tại máy; không commit
├── config/
│   ├── config.example.yaml            # Cấu hình mẫu được commit
│   └── config.yaml                    # Cấu hình thực tế; không commit
├── src/
│   └── camera_guard/
│       ├── __init__.py
│       ├── __main__.py                 # Entry point: python -m camera_guard
│       ├── app.py                      # Khởi tạo, nối module, start/stop worker
│       ├── config.py                   # Đọc YAML/env, kiểm tra cấu hình
│       ├── services/
│       │   ├── monitoring.py           # Điều khiển cảnh báo dùng chung cho CLI/API
│       │   └── settings.py             # Kiểm tra, lưu, áp dụng cấu hình có revision
│       ├── domain/
│       │   ├── types.py                # FramePacket, Detection, Event, MediaRef
│       │   └── contracts.py            # Hợp đồng nguồn ảnh, detector, notifier, store
│       ├── capture/
│       │   ├── ffmpeg.py               # RTSP reader, watchdog, reconnect
│       │   └── buffer.py               # Bộ đệm frame mới nhất theo camera
│       ├── inference/
│       │   ├── person.py               # Phát hiện người, trả Detection chuẩn
│       │   ├── preprocessing.py        # Letterbox và ánh xạ tọa độ
│       │   ├── postprocessing.py       # Giải mã đầu ra YOLO26, lọc lớp/ngưỡng
│       │   ├── backends/
│       │   │   └── onnx.py             # Session DirectML/CPU, chuyển backend khi lỗi
│       │   ├── tracking.py             # [V2] Theo dõi từng người qua nhiều frame
│       │   └── pose.py                 # [V2] Keypoint cơ thể
│       ├── rules/
│       │   ├── presence.py             # Máy trạng thái từng đợt xuất hiện
│       │   ├── roi.py                  # Quy tắc thuộc vùng theo dõi
│       │   ├── schedule.py             # Lịch theo múi giờ
│       │   ├── fall.py                 # [V2] Quy tắc nghi té ngã
│       │   └── inactivity.py           # [V2] Quy tắc bất động
│       ├── events/
│       │   └── manager.py              # Tạo sự kiện, lưu trạng thái, đưa vào outbox
│       ├── notifications/
│       │   ├── telegram.py             # Chuyển Event thành yêu cầu Telegram
│       │   ├── worker.py               # Đọc outbox, timeout/retry/hết hạn
│       │   └── zalo.py                 # [V1.x] Thêm kênh khi có nhu cầu
│       ├── storage/
│       │   ├── sqlite.py               # Sự kiện, trạng thái đợt, outbox
│       │   ├── photos.py               # Vẽ khung, tạo JPEG, lưu ảnh
│       │   ├── retention.py            # Dọn dữ liệu theo tuổi và quota
│       │   └── migrations/
│       │       └── 001_initial.sql     # Schema ban đầu, lưu phiên bản DB
│       ├── recording/                 # [V1.x] Bộ đệm và xuất clip trước/sau sự kiện
│       ├── api/                       # API web trong V1
│       │   ├── app.py                 # FastAPI factory, lifespan, middleware
│       │   ├── auth.py                # Đăng nhập, phiên và CSRF
│       │   ├── schemas.py             # Request/response, không lộ cấu hình bí mật
│       │   └── routes/
│       │       ├── status.py
│       │       ├── cameras.py         # Preview và điều khiển cảnh báo
│       │       ├── events.py          # Lịch sử và ảnh có xác thực
│       │       ├── settings.py
│       │       └── notifications.py   # Gửi thử Telegram
│       └── web/
│           ├── pages.py               # Route trả trang HTML
│           ├── preview.py             # Cache JPEG dùng chung, không mở RTSP riêng
│           ├── templates/             # Login, tổng quan, sự kiện, cài đặt
│           └── static/
│               ├── css/
│               └── js/                # Polling, form và trình sửa ROI
├── models/
│   ├── manifest.json                  # Model, nguồn, checksum, export, schema đầu ra
│   └── weights/                       # File .pt/.onnx; không commit
├── data/                              # Dữ liệu runtime; không commit
│   ├── events.sqlite3
│   ├── snapshots/                     # <camera_id>/<YYYY-MM-DD>/<event_id>.jpg
│   ├── logs/
│   └── clips/                         # [V1.x] Clip sự kiện
├── tests/
│   ├── unit/                          # Quy tắc, buffer, cấu hình, retry, retention
│   ├── integration/                   # Nối module, SQLite, migration, HTTP giả lập
│   ├── e2e/                           # Trình duyệt: đăng nhập, cấu hình, bật/tắt, ROI
│   └── fixtures/                      # Dữ liệu nhỏ, tổng hợp/đã loại thông tin riêng
├── scripts/
│   ├── export_model.py                # Xuất ONNX và ghi manifest
│   ├── benchmark.py                   # Đo model trên cùng video đầu vào
│   ├── check_rtsp.py                  # Kiểm tra camera khi được chạy chủ động
│   └── check_telegram.py              # Gửi ảnh thử khi được chạy chủ động
├── deploy/
│   └── windows/
│       ├── run.ps1                    # Chọn venv, config và working directory
│       ├── install_task.ps1           # Đăng ký Task Scheduler
│       └── uninstall_task.ps1         # Gỡ tác vụ của ứng dụng
└── docs/
    ├── architecture.md                # Luồng dữ liệu và hợp đồng giữa module
    ├── operations.md                  # Vận hành, phục hồi, lỗi thường gặp
    ├── web.md                         # Màn hình, API, truy cập LAN và tài khoản
    └── benchmarks.md                  # Kết quả đo và cấu hình được chọn
```

Các thư mục mã Python có `__init__.py`; cây lược bỏ các file này ở package con cho dễ đọc. `scripts/` chỉ gọi lại chức năng từ package, không chứa một bản triển khai pipeline khác. Tách dependency phục vụ export/test khỏi runtime; PyTorch/Ultralytics phục vụ xuất và đối chiếu model không bắt buộc phải cài trên môi trường chỉ chạy ONNX.

### 6.3. Ranh giới giữa các module

| Thành phần | Trách nhiệm | Quy tắc phụ thuộc |
|---|---|---|
| `domain` | Kiểu dữ liệu và các hợp đồng tối thiểu | Không import FFmpeg, ONNX Runtime, Telegram hoặc SQLite |
| `capture` | Cung cấp frame mới cùng định danh camera/thời gian | Không quyết định có cảnh báo hay không |
| `inference` | Chuyển frame thành detection/keypoint chuẩn | Không gửi tin hoặc ghi sự kiện; che chi tiết tensor/model khỏi phần còn lại |
| `rules` | Đánh giá hiện diện, ROI, lịch và sau này té ngã/bất động | Nhận dữ liệu chuẩn và thời gian đầu vào; không gọi mạng, DB hoặc GPU |
| `events` | Điều phối quy tắc, tạo Event, khôi phục trạng thái | Dùng hợp đồng lưu trữ; ghi metadata sự kiện, trạng thái đợt và outbox trong cùng transaction SQLite |
| `notifications` | Định dạng thông báo, gửi và quản lý kết quả thử gửi | Nhận Event/MediaRef, không tự đọc RTSP hoặc chạy model |
| `storage` | Cài đặt lưu ảnh, SQLite và dọn dữ liệu | Không chứa quy tắc quyết định người xuất hiện/té ngã |
| `services` | Điều khiển cảnh báo và cập nhật cấu hình | Dùng chung cho API/CLI; tuần tự hóa cập nhật với pipeline và storage |
| `api` | Xác thực, kiểm tra request, trả dữ liệu | Gọi dịch vụ ứng dụng; không tạo model/reader trong mỗi request |
| `web` | Trang HTML, tương tác và preview | Dùng API/dịch vụ chung; không truy cập RTSP trực tiếp từ trình duyệt |
| `app` | Nối các thành phần, quản lý vòng đời và lỗi worker | Là nơi chọn adapter/backend cụ thể; không nhồi thuật toán nhận diện vào đây |

Ảnh được ghi hoàn chỉnh trước khi transaction tạo sự kiện/outbox được commit, để worker không gửi file đang ghi dở. File không được sự kiện nào tham chiếu sau một lần crash được xử lý bởi tác vụ dọn dữ liệu.

### 6.4. Các điểm mở rộng dành cho phiên bản sau

- **Nhiều camera:** `FramePacket`, kết quả nhận diện, trạng thái quy tắc và `Event` luôn có `camera_id` ổn định. Buffer và trạng thái được cô lập theo camera; inference GPU vẫn chỉ có một worker trong V1. Phiên bản nhiều camera bổ sung bộ lập lịch chia lượt GPU, không tự tạo một session/model cho mỗi camera.
- **Cấu hình camera:** YAML dùng danh sách camera có ID, tên, tên biến môi trường chứa URL, ROI và lịch riêng. V1 yêu cầu đúng một camera được bật; camera đầu tiên tham chiếu `RTSP_URL`. Cách tổ chức này giữ đường mở rộng nhưng không ngầm tuyên bố V1 đã hỗ trợ nhiều luồng.
- **Đổi model/backend:** `Detector` trả cùng kiểu `Detection`, với bounding box theo pixel của ảnh gốc. Thay YOLO26s bằng model khác chỉ tác động `inference` và manifest; mỗi định dạng đầu ra phải có bộ giải mã và kiểm thử riêng.
- **Thêm sự kiện:** `Event` có ID, `camera_id`, loại sự kiện, thời gian và tham chiếu media. V1 chỉ phát loại `person_present`; V2 thêm loại té ngã/bất động qua các rule mới. Timer dùng đồng hồ monotonic trong phiên chạy; không tái sử dụng giá trị monotonic đã lưu từ lần chạy trước.
- **Thêm clip/kênh gửi:** `MediaRef` mô tả loại media và đường dẫn; V1 chỉ hỗ trợ ảnh JPEG. Notifier nhận Event cùng media, Telegram V1 dùng `sendPhoto`. Việc thêm video hoặc Zalo triển khai ở module tương ứng, kèm migration trạng thái gửi theo cặp sự kiện/kênh nếu cần.
- **V2 pose và theo dõi người:** bổ sung bước tracking/pose sau person detection, rồi đưa kết quả vào rule té ngã/bất động. Trạng thái theo từng người là phần triển khai V2; không dùng trạng thái hiện diện chung của camera để suy ra một người cụ thể bất động.
- **Mở rộng dashboard:** web và API đã có trong V1. Sau này thêm lưới nhiều camera, xem clip, phản hồi báo nhầm và xác nhận cảnh báo khẩn qua cùng dịch vụ ứng dụng; dashboard không tạo thêm pipeline AI. Có thể thay giao diện bằng frontend riêng trong tương lai mà giữ API.
- **Nâng cấp dữ liệu:** migration SQL đánh số tăng dần, có kiểm thử nâng cấp và sao lưu DB trước khi áp dụng. Không sửa lại migration đã phát hành hoặc xóa DB để nâng phiên bản.

### 6.5. Cấu hình và dữ liệu riêng tư

- `config/config.yaml` chứa cấu hình thực tế; `config/config.example.yaml` là mẫu để commit. Thư mục dữ liệu/model cấu hình được để sau này chuyển sang ổ đĩa khác mà không sửa mã nguồn.
- `.env` chứa `RTSP_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `WEB_ADMIN_PASSWORD_HASH`; `.env.example` chỉ chứa placeholder. Cấu hình web host/port nằm trong YAML; setup tại máy tạo hash mật khẩu trước khi mở web.
- `models/manifest.json` được commit để truy vết model và bộ export. Trọng số thực tế, dữ liệu runtime, `.env`, cấu hình cá nhân và `.venv` không commit.
- Video C6N thật dùng để benchmark đặt tại `data/benchmark/`, không đưa vào `tests/fixtures/` hoặc Git. Kiểm thử tự động không tự kết nối camera hay gửi tin Telegram thật.
- README hướng dẫn cài package, tạo tài khoản quản trị và chạy `python -m camera_guard --config config/config.yaml` để khởi động cả pipeline lẫn web. Script Windows đặt đúng working directory và dùng đường dẫn tuyệt đối khi đăng ký tác vụ.
- Không ghi URL RTSP có mật khẩu hoặc URL Telegram có bot token vào log.

Thông tin đăng nhập thật trong bản kế hoạch cũ được loại bỏ. Xác minh lại thông tin tại máy; thay thông tin đăng nhập đã bị chia sẻ ngoài phạm vi tin cậy trước khi vận hành.

## 7. Các mốc triển khai

| Mốc | Công việc | Điều kiện qua mốc |
|---|---|---|
| 1. Kiểm tra nền tảng | Xác minh RTSP, Windows/DirectML, export YOLO26s và YOLO26n, gửi thử một ảnh Telegram | Đọc được ảnh, GPU chạy được model, Telegram nhận ảnh |
| 2. Hoàn thiện luồng chính | Đọc camera → nhận diện → quản lý đợt → lưu → gửi ảnh | Các kịch bản xuất hiện, ở lại, rời đi và quay lại hoạt động đúng |
| 3. Web tương tác | Đăng nhập, tổng quan/preview, lịch sử ảnh, điều khiển cảnh báo, cấu hình ROI/lịch và thử Telegram | Thao tác được trên máy tính/điện thoại, không tạo thêm pipeline hoặc lộ bí mật |
| 4. Hoàn thiện vận hành | Reconnect, CPU dự phòng, hàng đợi bền vững, dọn dữ liệu, Task Scheduler và truy cập LAN | Vượt qua kiểm thử lỗi, reboot và khôi phục cấu hình/trạng thái từ web |
| 5. Nghiệm thu | So sánh model trên C6N, hiệu chỉnh ngưỡng, chạy 72 giờ có sử dụng web và khóa phiên bản | Đạt mục 8 và ghi lại cấu hình thực tế được chọn |

Không tích hợp Zalo hoặc phát triển V2 trong các mốc này.

## 8. Kiểm thử và tiêu chí hoàn thành V1

- Nhận diện: tối thiểu 30 lượt xuất hiện có ghi nhận thời điểm, chia đều ngày/đêm; phát hiện ít nhất 29 lượt trong vùng và điều kiện đã thống nhất để kiểm thử. Kết quả chỉ đại diện cho môi trường thử nghiệm.
- Độ trễ: ít nhất 95% lượt nhận ảnh Telegram trong 10 giây từ lúc người xuất hiện, khi camera và Internet hoạt động bình thường.
- Sự kiện: kiểm tra đứng/ngồi yên, nhiều người, ra vào nhanh, bỏ sót vài frame, khởi động khi đã có người và vắng người đủ 10 giây. Mỗi frame chỉ được dùng một lần để xác nhận.
- ROI/lịch: kiểm tra điểm trên biên vùng, người ngoài vùng, lịch qua nửa đêm và khởi động lại ngoài giờ hoạt động.
- Lỗi: camera reboot, Wi-Fi mất, Internet mất, reader treo, ứng dụng restart khi còn hàng đợi, GPU lỗi, HTTP 429 và token sai.
- ONNX: đầu ra đúng schema, tọa độ đúng ảnh gốc và kết quả tương đương model nguồn trên tập ảnh kiểm tra; không tái sử dụng hậu xử lý sai định dạng.
- Lưu trữ: kiểm tra quota, retention, hàng đợi đầy/hết hạn và quyền ghi thư mục; không xóa nhầm ảnh đang chờ gửi hợp lệ.
- Vận hành: chạy liên tục 72 giờ không crash/treo, không tích lũy frame cũ hoặc tăng bộ nhớ liên tục; báo giả dưới 5 lần/ngày trong môi trường thử nghiệm.
- Hiệu năng: cấu hình GPU được chọn đạt 5 FPS tại 640 × 640; CPU dự phòng đạt 2 FPS. Ghi lại p95 độ trễ xử lý, CPU, RAM và VRAM dưới mức sử dụng máy bình thường.
- Tự chạy: sau reboot, ứng dụng tự hoạt động dưới tài khoản cấu hình, gửi được ảnh và ghi đúng backend sử dụng.
- Web: kiểm tra ở chiều rộng 375/768/1440 px, thao tác bằng bàn phím và cảm ứng; đăng nhập, xem ảnh, lọc/phân trang sự kiện, lưu cấu hình và sửa ROI đúng tọa độ sau resize.
- Điều khiển: tạm dừng không tạo sự kiện mới, hủy mục chưa gửi, giữ trạng thái sau reboot; bật lại xác nhận từ đầu và vẫn tôn trọng lịch. Thử retry cùng lệnh bật/tắt và thao tác từ hai tab.
- Cấu hình web: dữ liệu sai không được áp dụng; lỗi ghi file giữ cấu hình cũ; bản revision cũ không ghi đè bản mới; cấu hình hợp lệ được dùng sau restart. Không trả bí mật trong HTML/JSON.
- Truy cập: API, preview và ảnh không mở khi chưa đăng nhập; đăng xuất vô hiệu phiên; kiểm tra CSRF, giới hạn đăng nhập và giới hạn gửi TEST; không tải được file ngoài ảnh sự kiện đã cho phép.
- Tải web: mở đồng thời một máy tính và một điện thoại trong 30 phút vẫn chỉ có một reader và một inference worker, đạt mục tiêu AI 5 FPS và độ trễ cảnh báo đã nêu. Đóng/ẩn tab dừng polling tương ứng, giám sát vẫn chạy.
- Mất kết nối: web hiển thị thời điểm ảnh cuối và trạng thái cũ/mất tín hiệu; mất Internet vẫn dùng web trong LAN được. TEST Telegram lỗi phải hiện lỗi thật, không làm thay đổi trạng thái đợt hiện diện.

Các kiểm thử logic dùng frame/video mẫu, đồng hồ giả lập và HTTP giả lập; E2E web dùng backend camera/Telegram giả lập để không gửi tin thật. Kiểm thử camera, GPU, trình duyệt trên LAN và Telegram thật thực hiện ở mốc nghiệm thu.

## 9. Định hướng sau V1

- V1.x: clip trước/sau sự kiện, thêm camera hoặc kênh Zalo khi có nhu cầu cụ thể.
- Web sau V1: lưới nhiều camera, xem clip và phân quyền nhiều tài khoản. Truy cập ngoài nhà cần kế hoạch truy cập riêng có xác thực và HTTPS/VPN, không tự mở public từ cấu hình LAN.
- V2: nghiên cứu cảnh báo té ngã và bất động bằng model pose cùng quy tắc theo thời gian; cần dữ liệu và bộ tiêu chí đánh giá riêng.
- Phân tích dấu hiệu nghi đột quỵ là hướng nghiên cứu sau đó. Camera thông thường không đủ để chẩn đoán; không đưa tuyên bố chẩn đoán hoặc độ chính xác y tế vào V1.
