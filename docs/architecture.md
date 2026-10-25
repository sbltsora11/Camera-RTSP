# Kiến trúc V1

Một tiến trình Uvicorn chạy FastAPI với đúng một lifespan. Lifespan tạo bốn thread: FFmpeg reader, inference, Telegram outbox và retention. `LatestFrame` chỉ giữ frame mới nhất; inference bỏ frame quá 2 giây. Web dùng JPEG cache được tạo từ cùng luồng, không mở thêm camera.

Detection ONNX nhận ảnh letterbox 640 × 640, trả `[x1,y1,x2,y2,score,class]`; adapter ánh xạ tọa độ về ảnh gốc. Quy tắc hiện diện, ROI và lịch nằm riêng khỏi IO. Khi xác nhận người, ứng dụng ghi JPEG hoàn chỉnh rồi tạo event, trạng thái đợt và outbox trong một SQLite transaction.

`manual_enabled` và trạng thái đợt nằm trong SQLite, sống qua restart. Tạm dừng được tuần tự hóa với bước tạo event/lấy outbox; một yêu cầu Telegram đã bắt đầu có thể vẫn đến nơi. Telegram có thể gửi trùng khi timeout xảy ra sau khi phía server đã nhận ảnh; caption có mã event để đối chiếu.

API, preview và ảnh sự kiện yêu cầu session. Secret chỉ đọc từ `.env` tại máy. Web chỉ nhận các trường cấu hình V1 cho phép, kiểm tra revision trước khi ghi YAML nguyên tử.

## Nhánh M1 offline

`inference/pose.py` nhận `FramePacket`, xử lý toàn ảnh và trả danh sách `PersonPose` với bbox, detection score, 17 keypoint COCO và confidence riêng. RTMO-s dùng ảnh BGR 0–255, affine giữ tỷ lệ và pad giữa theo input model 480 hoặc 640; không dùng tiền xử lý RGB/255 hay crop ROI của detector V1. Tọa độ trả về trên ảnh gốc; giữ keypoint ngoài ảnh để M2 đánh dấu mask sau này. Không tạo pose giả khi không phát hiện người.

`sample_time` lấy `received_mono` cho frame live; benchmark offline dùng thời gian media `frame_index/FPS`. UTC lưu riêng để hiển thị, không dùng làm thời lượng tracking/rules. Session DirectML chạy tuần tự, tắt memory pattern, khóa batch=1 và khóa `run()`; yêu cầu GPU mà không tạo được GPU session thì báo lỗi, không ngầm coi CPU là GPU. CPU vẫn có thể xử lý một số operator trong cùng graph và được ghi trong profile.

Nhánh này hiện được gọi từ `scripts/benchmark_pose.py`, `scripts/compare_pose_source.py` và chế độ `--pose-model` của benchmark live; chưa nối vào `CameraGuard`, API, DB hoặc Telegram. Model/source checksum và export metadata ở `models/pose-manifest.json`/`models/pose-validation.json`; manifest/config/model V1 giữ nguyên. Xem `docs/v2-m1.md` để biết các giới hạn chưa nghiệm thu.
