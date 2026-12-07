# Checklist phát triển Camera Guard V2

## Mục tiêu và phạm vi

V2 giúp người dùng hiểu rõ sự kiện qua clip, ghi nhận báo nhầm và thử nghiệm cảnh báo **nghi té ngã/bất động** trên một camera Ezviz C6N. Chỉ bật cảnh báo mới sau khi đánh giá trên video của góc camera thực tế. Giữ ứng dụng Python, web nội bộ, SQLite và Telegram hiện có; mở rộng trong các module hiện tại, không tạo bản sao `v2`.

Tham chiếu [kế hoạch V1](plan.md), [kiến trúc](../docs/architecture.md), [kết quả đo hiện có](../docs/benchmarks.md) và [vận hành](../docs/operations.md).

## 0. Chốt nền V1 trước khi mở rộng

- [x] Quay/tập hợp video C6N ngày và đêm tại góc lắp thật; tách tập để hiệu chỉnh và tập để đánh giá, ghi thời điểm xuất hiện người và các tình huống khó.
- [x] Chạy lại tiêu chí nghiệm thu V1 ở [mục 8](plan.md): phát hiện người, độ trễ Telegram, báo giả, FPS, CPU/RAM/VRAM, mất kết nối và vận hành 72 giờ.
- [x] Chọn model/ngưỡng V1 từ kết quả trên video thật; ghi cấu hình, phiên bản model, máy và kết quả vào `docs/benchmarks.md`.
- [x] Sao lưu `data/` và `config/config.yaml`, xác nhận có thể khôi phục trước khi thay schema hoặc triển khai v2.
- [x] **Qua mốc:** V1 đạt tiêu chí đã chốt hoặc các lỗi nền được sửa và đo lại; có số liệu làm mốc so sánh v2.

## 1. Clip sự kiện và phản hồi báo nhầm

- [ ] Chốt độ dài clip trước/sau sự kiện và dung lượng lưu tối đa theo ổ đĩa thực tế; giữ ảnh cảnh báo hiện có.
- [ ] Dùng luồng RTSP hiện tại để giữ đoạn video ngắn gần sự kiện; không mở thêm kết nối camera chỉ để làm clip.
- [ ] Gắn clip với `event_id`; ghi file hoàn chỉnh trước khi lưu tham chiếu trong SQLite, có migration tăng số và đường khôi phục dữ liệu cũ.
- [ ] Web cho xem/tải clip qua route yêu cầu đăng nhập; sự kiện cũ hoặc clip đã hết hạn hiển thị trạng thái rõ ràng.
- [ ] Thêm thao tác đánh dấu **báo đúng/báo nhầm** trên sự kiện, lưu thời điểm phản hồi; không tự đổi model hoặc ngưỡng từ phản hồi này.
- [ ] Áp dụng tuổi lưu và quota cho clip; không xóa media còn thuộc hàng đợi gửi hợp lệ; thử trường hợp hết dung lượng và lỗi ghi file.
- [ ] Kiểm tra clip đúng sự kiện, bao gồm tình huống mất camera, ứng dụng khởi động lại và nhiều sự kiện sát nhau.
- [ ] **Qua mốc:** mở được clip của sự kiện mới trên máy tính/điện thoại; ảnh và gửi Telegram V1 vẫn hoạt động; phản hồi được lưu và truy vấn được.

## 2. Dữ liệu và bản thử nghiệm té ngã/bất động

- [ ] Xác định riêng hai loại sự kiện: **nghi té ngã** và **nghi bất động**; mô tả rõ hành động mong đợi, vùng theo dõi, thời gian xác nhận và cách hủy cảnh báo khi người đứng dậy/di chuyển.
- [ ] Thu thập video có đồng ý sử dụng, gồm tình huống thật hoặc dàn dựng an toàn và tình huống dễ nhầm: ngồi, nằm nghỉ, cúi nhặt đồ, khuất người, nhiều người, ánh sáng yếu.
- [ ] Gán nhãn thời điểm bắt đầu/kết thúc và từng người; tách tập hiệu chỉnh và tập đánh giá theo buổi quay để tránh dùng lại cảnh gần giống nhau.
- [ ] Thử model pose trên clip C6N; so sánh kết quả xuất ONNX với model nguồn, đo FPS, độ trễ, RAM/VRAM cùng luồng nhận diện hiện tại trên GTX 1060 và CPU dự phòng.
- [ ] Theo dõi trạng thái **theo từng người**, tách theo camera và xóa/reset trạng thái khi mất hình hoặc đổi cảnh; không suy ra bất động từ trạng thái hiện diện chung của camera.
- [ ] Tạo rule theo thời gian cho té ngã/bất động và chạy offline trên video đã gán nhãn; lưu kết quả đúng, bỏ sót, báo nhầm và độ trễ theo từng tình huống.
- [ ] Chốt ngưỡng nghiệm thu cho hai cảnh báo theo nhu cầu sử dụng **trước khi chạy tập đánh giá**; dùng tập hiệu chỉnh để chỉnh rule và chỉ dùng tập đánh giá để quyết định bật cảnh báo thật. Ghi rõ trường hợp camera không quan sát được thì không kết luận.
- [ ] **Qua mốc:** có báo cáo đánh giá riêng cho từng loại sự kiện và quyết định bật, điều chỉnh hoặc dừng từng loại; chưa đạt thì tiếp tục ở chế độ thử nghiệm.

## 3. Tích hợp cảnh báo v2

- [ ] Thêm loại sự kiện mới vào SQLite bằng migration, giữ nguyên sự kiện V1 và trạng thái gửi cũ; sao lưu và thử nâng cấp từ DB V1.
- [ ] Trong pipeline hiện tại, áp dụng ROI/lịch/tạm dừng đúng cho từng loại cảnh báo; giới hạn số cảnh báo lặp khi một người vẫn ở cùng trạng thái.
- [ ] Telegram ghi rõ **“nghi té ngã”** hoặc **“nghi bất động”**, kèm thời điểm, tên camera, mã sự kiện và ảnh; nếu chọn gửi clip, kiểm tra giới hạn kích thước và vẫn gửi được ảnh khi clip lỗi.
- [ ] Web hiển thị loại sự kiện, clip/ảnh, trạng thái gửi và phản hồi báo nhầm; cho bật/tắt riêng từng cảnh báo mới mà không làm đổi cảnh báo người V1.
- [ ] Xử lý mất camera, thiếu keypoint, đổi ID người, restart và lỗi GPU bằng trạng thái rõ ràng; không phát cảnh báo dựa trên frame cũ.
- [ ] Kiểm tra quyền truy cập media, CSRF cho thao tác ghi, dữ liệu bí mật trong log và retention trước khi mở v2 trên LAN.
- [ ] **Qua mốc:** chạy thử tại góc camera thật, đo lại tỷ lệ báo nhầm/bỏ sót, độ trễ, tài nguyên và khả năng hoạt động liên tục; chỉ bật loại cảnh báo đạt ngưỡng đã chốt.

## 4. Phát hành và vận hành

- [ ] Viết hướng dẫn nâng cấp: sao lưu, migration, cấu hình mặc định của cảnh báo mới, cách quay về bản trước khi cần.
- [ ] Cập nhật README, `docs/web.md`, `docs/operations.md` và manifest model theo chức năng/model thực tế được phát hành.
- [ ] Thử cài đặt sạch và nâng cấp từ dữ liệu V1, khởi động lại Windows Task Scheduler, mất mạng/camera rồi khôi phục.
- [ ] Ghi phiên bản phát hành, cấu hình cuối, số đo nghiệm thu và các giới hạn quan sát được.
- [ ] **Hoàn thành V2:** các chức năng đã bật đạt tiêu chí đã chốt trên camera thật; dữ liệu V1 còn truy cập được và có bản sao lưu khôi phục được.

## Nhánh mở rộng khi có nhu cầu cụ thể

- [ ] **Nhiều camera:** chỉ triển khai khi có camera thứ hai; mỗi camera có buffer, ROI, lịch và trạng thái riêng, còn GPU được chia lượt xử lý và đo lại độ trễ của từng camera.
- [ ] **Kênh gửi khác hoặc truy cập ngoài LAN:** lập yêu cầu và tiêu chí bảo mật riêng trước khi đưa vào phạm vi phát hành.

Giới hạn sản phẩm: cảnh báo v2 là tín hiệu cần kiểm tra, không phải kết luận y tế. Không dùng kết quả thử trên video dàn dựng để tuyên bố độ chính xác trong mọi bối cảnh.
