# E2E upload 3 PDF thật — 07/11/2026

## Trạng thái
- Kết nối frontend: POST /api/v1/documents/upload, multipart file/docType/productId, JWT qua interceptor.
- Upload được tiếp nhận sẽ invalidate query key ['documents'].
- Unit/integration test dùng Axios adapter giả lập; không thay thế E2E Docker.
- E2E 3 PDF thật: CHƯA CHẠY. Chưa xác định bộ PDF/model; khi kiểm tra Docker mới có PostgreSQL healthy.
- Không tạo nhánh/commit. Người phụ trách tự quản lý nhánh feat/w2-tv3-kb-chat-ui-skeleton.

## Chuẩn bị cùng TV1/TV2
TV1 cung cấp 3 PDF thật có nội dung văn bản (ưu tiên hướng dẫn sử dụng), mỗi file kèm tên model chính xác và loại tài liệu.
TV2 kiểm tra backend, AI service và PostgreSQL trên Docker, route /api/v1/documents/upload, /documents, /documents/:id/status, CORS cho http://localhost:5173 và tài khoản admin dùng được.
Chính sách bảo hành chung có thể không chọn model. Không gắn tùy ý một tài liệu vào model không liên quan.
Các PDF trong backend/src/modules/documents/__fixtures__ là dữ liệu test parser, chưa được chọn làm bộ tài liệu sản phẩm nghiệm thu.

Frontend dùng:
VITE_API_URL=http://localhost:3000/api/v1
VITE_MOCK_AUTH=false
VITE_MOCK_DOCUMENTS=false

Khởi động lại Vite nếu đổi biến môi trường; không dùng cổng demo 5174 để nghiệm thu API thật.

## Thực hiện trên trình duyệt
1. Đăng nhập admin thật, mở /admin/documents.
2. Với mỗi PDF: kéo-thả một file, kiểm tra tên/dung lượng, chọn đúng model và loại, bấm Tải lên & Xử lý.
3. Network phải có POST /api/v1/documents/upload, HTTP 202 và FormData đúng file/docType/productId (bỏ productId nếu tài liệu bảo hành chung). Không chụp/lưu JWT.
4. Danh sách tự cập nhật không cần reload. Ghi document id, tên file và thời gian.
5. Theo dõi GET /documents/:id/status. Nếu mục tiêu gồm xử lý tri thức, phải đạt completed và 100%; 202 chỉ chứng minh backend tiếp nhận.
6. Nếu failed: ghi errorMessage và nhờ TV2/TV1 kiểm tra parser/ingest/embedding. Không coi failed là E2E thành công.
7. Kiểm tra bộ lọc, tìm tên file, reload vẫn thấy tài liệu, kiểm tra console không lỗi.
8. Lặp lại đủ 3 file. Form hiện nhận một file mỗi lượt; task này kiểm thử ba lượt upload, không phải upload hàng loạt.

| File | Model / loại | HTTP upload | Document ID | Trạng thái cuối / % | Kết quả |
|---|---|---|---|---|---|
| Chưa cung cấp 1 | | | | | Chưa chạy |
| Chưa cung cấp 2 | | | | | Chưa chạy |
| Chưa cung cấp 3 | | | | | Chưa chạy |

## Phân biệt kiểm chứng
npm.cmd run lint
npm.cmd run test
npm.cmd run build

Các lệnh trên bảo vệ frontend. Chỉ đánh dấu hoàn tất task 100% sau khi ghi đủ bằng chứng E2E thật và nhóm xác nhận.