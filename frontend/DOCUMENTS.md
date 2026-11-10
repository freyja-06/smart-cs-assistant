# Kho tài liệu Admin

Trang /admin/documents gồm form upload và bảng tài liệu.

- Chế độ thật (mặc định): GET /documents, POST /documents/upload (multipart: file, docType, productId), GET /documents/:id/status.
- React Query cập nhật trạng thái tài liệu pending/processing mỗi 2,5 giây. Dừng polling khi completed/failed; không tự tăng phần trăm ở chế độ thật.
- Bộ lọc sản phẩm, loại, trạng thái và tìm kiếm tên file kết hợp tại frontend. Upload thành công làm mới bảng.
- Demo trong Vite development: đặt VITE_MOCK_DOCUMENTS=true trong .env.local rồi khởi động lại Vite. VITE_MOCK_AUTH=true cũng bật demo tài liệu. Không cần đổi cấu hình đang nối backend để dùng chế độ thật.
- Demo dùng MOCK_DOCUMENTS và sản phẩm mẫu riêng, không gọi API tài liệu/sản phẩm của trang này. Upload demo lưu trong bộ nhớ và tăng tiến độ mô phỏng; tải lại trang sẽ mất dữ liệu demo vừa thêm.
- Production luôn dùng API thật. Không hỗ trợ xóa/tải xuống tài liệu trong task này.