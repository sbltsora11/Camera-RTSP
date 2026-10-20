# Kiến trúc V1

Một tiến trình Uvicorn chạy FastAPI với đúng một lifespan. Lifespan tạo bốn thread: FFmpeg reader, inference, Telegram outbox và retention. `LatestFrame` chỉ giữ frame mới nhất; inference bỏ frame quá 2 giây. Web dùng JPEG cache được tạo từ cùng luồng, không mở thêm camera.

Detection ONNX nhận ảnh letterbox 640 × 640, trả `[x1,y1,x2,y2,score,class]`; adapter ánh xạ tọa độ về ảnh gốc. Quy tắc hiện diện, ROI và lịch nằm riêng khỏi IO. Khi xác nhận người, ứng dụng ghi JPEG hoàn chỉnh rồi tạo event, trạng thái đợt và outbox trong một SQLite transaction.

`manual_enabled` và trạng thái đợt nằm trong SQLite, sống qua restart. Tạm dừng được tuần tự hóa với bước tạo event/lấy outbox; một yêu cầu Telegram đã bắt đầu có thể vẫn đến nơi. Telegram có thể gửi trùng khi timeout xảy ra sau khi phía server đã nhận ảnh; caption có mã event để đối chiếu.

API, preview và ảnh sự kiện yêu cầu session. Secret chỉ đọc từ `.env` tại máy. Web chỉ nhận các trường cấu hình V1 cho phép, kiểm tra revision trước khi ghi YAML nguyên tử.
