# Web V1

- **Tổng quan:** ảnh JPEG cập nhật khoảng 1 giây, thời gian chụp, trạng thái camera/cảnh báo/Telegram, bật hoặc tạm dừng cảnh báo. Ảnh quá 2 giây được ghi rõ là cũ.
- **Sự kiện:** 20 mục/trang, lọc ngày địa phương và trạng thái gửi, xem ảnh qua route xác thực. Khi retention đã xóa ảnh, web báo ảnh hết hạn.
- **Cài đặt:** tên camera, confidence, frame xác nhận, thời gian vắng, ROI đa giác chuẩn hóa và lịch. ROI có thao tác chuột/chạm cùng ô JSON để sửa bằng bàn phím. Lịch có trình sửa giờ/ngày trong tuần, hỗ trợ qua nửa đêm, cùng ô JSON nâng cao. Nút TEST gửi ảnh mẫu thật đến Telegram, giới hạn 30 giây.

Session được lưu tại server, cookie HttpOnly/SameSite Strict; thao tác thay đổi yêu cầu CSRF. Đăng nhập tối đa năm lần sai trong năm phút trên mỗi địa chỉ IP. Web không hiển thị RTSP URL, bot token, chat ID hoặc hash mật khẩu. Bật HTTPS khi dùng mạng không tin cậy và bật `secure_cookie`.

Để vẽ khung quét: mở **Cài đặt → Vùng cần quét**, giữ kiểu **Khung chữ nhật**, kéo chuột/ngón tay từ một góc sang góc đối diện trên ảnh camera. Khung tô xanh cập nhật trong lúc kéo; thả ra rồi bấm **Lưu cấu hình** để áp dụng. Kéo lại để thay khung, **Hoàn tác** để quay lại vùng trước hoặc **Toàn khung hình** để xóa giới hạn. Kiểu **Đa giác** vẫn cho phép nhấp thêm từng điểm; ô JSON hỗ trợ nhập bằng bàn phím. Khung chữ nhật được lưu thành ROI bốn điểm, dùng cùng pipeline giới hạn vùng quét.

Kiểm tra thao tác vẽ không cần camera: `node tests/test_roi_editor.cjs`.
