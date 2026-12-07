# Checklist V1.1: cảnh báo mất camera và giới hạn vùng quét

## Hiện trạng trước V1.1

- Web đã hiển thị `camera_offline` khi ảnh mới nhất quá 2 giây; `CameraReader` tự kết nối lại nhưng chưa gửi Telegram khi mất tín hiệu.
- Cấu hình và web đã hỗ trợ ROI đa giác. Pipeline hiện nhận diện trên **toàn ảnh**, rồi mới dùng `in_roi` để lọc người trước khi tạo cảnh báo. ROI chưa giới hạn phần ảnh đưa vào model.

## 1. Thông báo camera mất kết nối qua Telegram

- [x] Theo dõi thời điểm nhận frame cuối bằng đồng hồ đơn điệu; xác nhận mất tín hiệu sau một khoảng chờ ngắn để tránh báo vì gián đoạn thoáng qua. Áp dụng cả trường hợp chưa nhận được frame nào sau khi khởi động hoặc thiếu `RTSP_URL`.
- [x] Tạo đúng một sự kiện `camera_offline` cho mỗi đợt mất tín hiệu, gồm tên/ID camera và thời điểm phát hiện; chỉ cho phép tạo đợt mới sau khi camera nhận lại frame mới. Không gửi lặp theo mỗi lần FFmpeg thử kết nối lại.
- [x] Gửi sự kiện dạng tin nhắn văn bản qua Telegram bằng hàng đợi/retry hiện có. Sự kiện mất camera không cần ảnh và vẫn được gửi khi người dùng tạm dừng cảnh báo người hoặc ngoài lịch giám sát; điều chỉnh logic hủy/lấy hàng đợi tương ứng.
- [x] Giữ lịch sử và trạng thái gửi của sự kiện trên web; hiển thị rõ loại “Mất kết nối camera”, không mở ảnh cho sự kiện không có ảnh. Giữ nguyên luồng gửi ảnh của sự kiện phát hiện người.
- [x] Kiểm tra mất tín hiệu ngắn, mất tín hiệu kéo dài, mất ngay từ lúc khởi động, khôi phục rồi mất tiếp, restart ứng dụng, lỗi mạng Telegram và thao tác tạm dừng giám sát. Xác nhận không gửi lặp hoặc mất cảnh báo ngoài ý muốn.

## 2. Giới hạn vùng quét của camera

- [x] Tận dụng ROI đa giác và giao diện chọn vùng hiện có. `roi: []` tiếp tục nghĩa là quét toàn khung hình; giữ cách chỉnh ROI bằng chuột/chạm và JSON.
- [x] Khi có ROI, chỉ đưa phần ảnh trong khung bao của ROI vào model, che phần ngoài đa giác trong khung bao. Ánh xạ tọa độ phát hiện về ảnh gốc trước khi lọc bằng `in_roi`, vẽ khung và lưu ảnh cảnh báo.
- [x] Kiểm tra ROI sát mép ảnh, ROI nhỏ, ảnh có kích thước khác nhau và người nằm trên ranh giới vùng. Đảm bảo người ngoài ROI không tạo cảnh báo, người trong ROI vẫn được phát hiện, ảnh xem trước/ảnh cảnh báo vẫn đúng tọa độ.
- [ ] Đo FPS và số cảnh báo đúng/sai trên cùng đoạn video trước và sau thay đổi; điều chỉnh ROI thực tế nếu cắt vùng làm bỏ sót người cần theo dõi.

## 3. Hoàn tất

- [x] Cập nhật các bài kiểm tra liên quan đến `CameraGuard`, `Store`, `DeliveryWorker`, Telegram, ROI và API/web; chạy bộ kiểm tra hiện có.
- [x] Cập nhật README và hướng dẫn vận hành: thời điểm báo mất camera, cách chọn/xóa vùng quét và ý nghĩa của ROI.
- [ ] Thử thực tế trên Ezviz C6N: ngắt/kết nối lại RTSP và xác nhận tin Telegram chỉ đến một lần mỗi đợt; chọn ROI rồi xác nhận cảnh báo người chỉ phát sinh trong vùng đã chọn.

## Kết quả triển khai — 2026-10-20

- Hoàn tất phần mềm; 35 bài pytest đạt, kiểm tra cú pháp JavaScript và assert render lịch sử sự kiện đạt. Các mục kiểm tra đã đánh dấu dùng frame/detector/Telegram giả lập, chưa xác nhận chất lượng model trên camera thật.
- Ngưỡng tạo sự kiện mất camera: 5 giây theo đồng hồ đơn điệu, kiểm tra mỗi giây; cờ đợt mất lưu cùng giao dịch tạo sự kiện để giữ qua restart. Web vẫn báo ảnh cũ sau 2 giây như trước.
- Giữ giới hạn hàng đợi/retry hiện có (100 sự kiện, 15 phút). Một đợt mất tạo một sự kiện; Telegram có thể nhận lại cùng mã khi phản hồi gửi bị mất hoặc restart giữa lần gửi. Không thể bảo đảm gửi đúng một lần qua API Telegram hiện có.
- Chưa có video C6N trong workspace để đo FPS/đúng/sai trước và sau; chưa thử RTSP và Telegram thật. Hai mục nghiệm thu thực tế phía trên còn mở; quy trình thử nằm trong `docs/operations.md`.
