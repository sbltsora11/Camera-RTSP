# Thu video C6N tại góc lắp thực tế

Ngày 2026-10-25: người dùng xác nhận bước kiểm tra vận hành ngắn đã ổn định và chọn ghi RTSP trực tiếp trên máy tính. Chuyển sang thu dữ liệu; xác nhận này không thay bằng chứng chạy bền 72 giờ hoặc nghiệm thu chất lượng cảnh báo.

## Chuẩn bị

- Người xuất hiện đồng ý được ghi hình. Giữ góc lắp thật, tắt tự bám người/PTZ trong buổi quay góc cố định; ghi chú nếu không tắt được.
- Dừng Camera Guard bằng Ctrl+C ở terminal đang chạy, đóng trình xem RTSP khác. Nút tạm dừng giám sát trên web không đóng reader nên chưa đủ. Công cụ giữ cùng instance lock và từ chối khi ứng dụng còn chạy; không tự dừng app hoặc thay cấu hình.
- Chạy từ thư mục repo, dùng `.env` và `config/config.yaml` hiện có; không dán URL/mật khẩu vào lệnh. Chỉ ghi video, không âm thanh, không AI, không sự kiện/Telegram.
- Lưu dưới `data/benchmark/c6n/`, đã được Git bỏ qua. Kiểm tra dung lượng trống trước mỗi buổi; mỗi lần ghi tối đa 15 phút, không có quota tổng tự động.

## Clip đầu tiên: kiểm tra hình và góc quay

Chuẩn bị đứng trong khung hình; chạy:

```powershell
.venv\Scripts\python -m scripts.record_benchmark --seconds 30 --scenario framing --lighting day --output data/benchmark/c6n/day-s01-framing
```

Trong 30 giây: đứng rõ toàn thân, đi qua ROI rồi ra ngoài. Mở `day-s01-framing.mkv` để kiểm tra có hình mới, đúng góc, thấy thân người và sàn. Metadata ghi codec, kích thước, FPS khai báo và thời lượng; FPS khai báo không chứng minh mọi khoảng mẫu đều nhau. Nếu quay tối dùng `--lighting night` và tên `night-s01-framing`.

Mỗi lần dùng output mới, không ghi đè. Thời lượng theo video FFmpeg nhận được; có thể bắt đầu trễ khi chờ keyframe. Console báo bắt đầu tiến trình chưa chứng minh đã có frame: chờ vài giây trước hành động và xem lại sau quay. Ctrl+C dừng sớm, giữ clip có thể đọc được và đánh dấu interrupted. Lỗi/ngắt mạng/clip ngắn được ghi vào metadata; không tự reconnect hoặc nối thành cảnh liên tục.

## Bộ tình huống ban đầu

Quay riêng từng dòng, lặp ở buổi ngày và đêm. Đây là bộ phát triển thí điểm, chưa phải quy mô test nghiệm thu đã chốt. Các hành động ngắn để khoảng 5 giây tư thế rõ trước/sau, thực hiện 2–3 lần có nghỉ giữa các lần.

| Scenario | Giây | Nội dung | Ý nghĩa khi gán nhãn |
|---|---:|---|---|
| walk_roi | 60 | Đứng, đi chậm/nhanh, vào/ra ROI, gần/xa | Bình thường |
| sit_down | 60 | Ngồi xuống nhanh rồi đứng dậy | Bình thường, dễ nhầm ngã |
| bend_pickup | 60 | Cúi nhặt đồ rồi đứng lại | Bình thường, dễ nhầm ngã |
| lie_rest | 120 | Chủ động nằm nghỉ rồi đứng dậy | Bình thường, không phải bất động sau ngã |
| sit_still | 120 | Ngồi yên tự nhiên | Bình thường |
| occlusion | 60 | Đi qua vật che khuất, sát biên rồi trở lại | Đoạn không đủ thấy là unobservable |
| two_people | 90 | Hai người cắt ngang nhau, một người ngồi | Kiểm tra nhầm track nếu có người thứ hai |
| fall_simulated | 60 | Ngã mô phỏng trên đệm, có người hỗ trợ, rồi hồi phục | Chỉ thực hiện khi có điều kiện an toàn |
| fall_then_still | 90 | Ngã mô phỏng, nằm ít chuyển động ít nhất 40 giây rồi hồi phục | Gán ngã và bất động sau ngã riêng |

Không cần làm hai ca ngã trong buổi đầu nếu chưa có điều kiện an toàn. Hạ người có kiểm soát xuống đệm có thể khác ngã thật; ghi đúng mô tả, không coi là bằng chứng phát hiện mọi kiểu ngã. Baseline chỉ xét bất động sau lần nghi ngã quan sát được; bắt đầu clip khi người đã nằm không kiểm tra được nhánh này. Thời gian chờ mặc định 30 giây hợp lệ liên tục, chưa phải ngưỡng nghiệm thu.

Ví dụ clip tiếp theo:

```powershell
.venv\Scripts\python -m scripts.record_benchmark --seconds 60 --scenario walk_roi --lighting day --output data/benchmark/c6n/day-s01-walk-roi
```

## Metadata và chia buổi

Mỗi thư mục có video cùng tên và `metadata.json`: UTC khởi chạy/kết thúc trên máy, camera ID, ROI, scenario, lighting, thời lượng và video stream. UTC lúc chạy lệnh không phải timestamp camera chụp; chưa đo độ trễ nguồn.

Ghi thêm `notes.txt` mỗi clip: session_id (ví dụ day-s01), góc camera, đèn/IR, người p1/p2 theo buổi (không cần tên thật), PTZ nếu có, hành động đã làm, sự cố và xác nhận đồng ý ghi hình. Không ghi URL RTSP hoặc thông tin cá nhân không cần thiết.

Xem lại sau mỗi buổi và giữ video gốc. Scenario là ý định quay, không thay nhãn ground truth. Bước sau gán nhãn từng người/thời điểm dựa trên nội dung thật.

`split` mặc định unassigned. Buổi s01 dùng phát triển/validation; thu buổi độc lập s02 trở đi cho test, toàn bộ frame cùng buổi nằm cùng tập. Chốt quy mô/tiêu chí trước khóa test; không dùng kết quả test để chỉnh ngưỡng rồi gọi lại là test độc lập.

Kết thúc thu hình, khởi động Camera Guard theo README. Công cụ không tự bật lại ứng dụng.
