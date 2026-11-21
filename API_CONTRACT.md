# API CONTRACT — SMART CS ASSISTANT

> **Phiên bản:** v2.0.0 (Cập nhật tuần 10/11 - 17/11/2026)  
> **Trạng thái:** Chốt kiến trúc và hợp đồng tích hợp chính thức (Single Source of Truth)  
> **Base URL Backend (NestJS):** `http://localhost:3000/api/v1`  
> **Base URL AI Service (FastAPI):** `http://localhost:8000/api/v1` (Internal Service-to-Service)  
> **Kiểu dữ liệu:** JSON (`application/json`) hoặc Multipart (`multipart/form-data`) hoặc Server-Sent Events (`text/event-stream; charset=utf-8`).

---

## MỤC LỤC
1. [Quy ước chung & Mã phản hồi HTTP](#1-quy-ước-chung--mã-phản-hồi-http)
2. [Nhóm 1: Authentication & Users (`AuthModule`)](#nhóm-1-authentication--users-authmodule)
3. [Nhóm 2: Quản lý Sản phẩm Điện máy (`ProductsModule`)](#nhóm-2-quản-lý-sản-phẩm-điện-máy-productsmodule)
4. [Nhóm 3: Quản lý Tài liệu Tri thức (`DocumentsModule`)](#nhóm-3-quản-lý-tài-liệu-tri-thức-documentsmodule)
5. [Nhóm 4: Quản lý Phiên Đa Hội thoại (`ConversationsModule`)](#nhóm-4-quản-lý-phiên-đa-hội-thoại-conversationsmodule)
6. [Nhóm 5: Chat Đa Hội thoại Streaming SSE (`ChatModule`)](#nhóm-5-chat-đa-hội-thoại-streaming-sse-chatmodule)
7. [Nhóm 6: Quản lý Phiếu Hỗ trợ Kỹ thuật (`TicketsModule`)](#nhóm-6-quản-lý-phiếu-hỗ-trợ-kỹ-thuật-ticketsmodule)
8. [Nhóm 7: Internal API giữa Backend & AI Service (`ai-service`)](#nhóm-7-internal-api-giữa-backend--ai-service-ai-service)
9. [Nhóm 8: MCP Tools Schemas (AI Service Model Context Protocol)](#nhóm-8-mcp-tools-schemas-ai-service-model-context-protocol)

---

## 1. QUY ƯỚC CHUNG & MÃ PHẢN HỒI HTTP

### 1.1. Headers chuẩn
- **API yêu cầu xác thực:**
  ```http
  Authorization: Bearer <JWT_ACCESS_TOKEN>
  ```
- **API trả về JSON:**
  ```http
  Content-Type: application/json; charset=utf-8
  ```
- **API Streaming SSE (Zero-Buffering):**
  ```http
  Content-Type: text/event-stream; charset=utf-8
  Cache-Control: no-cache, no-transform
  Connection: keep-alive
  X-Accel-Buffering: no
  ```

### 1.2. Mã lỗi HTTP chuẩn (Standard Error Envelope)
Tất cả lỗi từ Backend hoặc AI Service tuân thủ cấu trúc envelope:
```json
{
  "statusCode": 400,
  "message": "Chi tiết thông báo lỗi hoặc danh sách lỗi validation",
  "error": "Bad Request",
  "timestamp": "2026-11-11T08:30:00.000Z",
  "path": "/api/v1/documents/upload"
}
```

| HTTP Code | Ý nghĩa | Mô tả |
| :--- | :--- | :--- |
| `200 OK` | Thành công | Trả về dữ liệu cho truy vấn đọc hoặc sửa |
| `201 Created` | Đã tạo | Bản ghi mới đã được tạo thành công |
| `202 Accepted` | Đã tiếp nhận | Tác vụ nền (Async / Batch) đã được tiếp nhận và xử lý ngầm |
| `204 No Content`| Xóa thành công | Thao tác xóa hoàn tất, không có nội dung body trả về |
| `400 Bad Request`| Dữ liệu sai | Vi phạm ràng buộc validation DTO (`class-validator` / Pydantic) |
| `401 Unauthorized`| Chưa đăng nhập | Thiếu token, sai token hoặc token JWT hết hạn |
| `403 Forbidden` | Không có quyền | Người dùng không đủ quyền truy cập tài nguyên (VD: `user` gọi API `@Roles('admin')`) |
| `404 Not Found` | Không tìm thấy | Bản ghi hoặc tài nguyên yêu cầu không tồn tại |
| `409 Conflict` | Xung đột dữ liệu | Trùng khóa duy nhất (unique constraint: email, model_code) |
| `413 Payload Too Large` | Dung lượng vượt ngưỡng | File upload vượt quá 50MB |
| `500 Internal Error` | Lỗi máy chủ | Lỗi nội bộ không mong muốn |
| `502 Bad Gateway` | Lỗi dịch vụ ngoài | LLM provider hoặc MCP upstream thất bại |
| `504 Gateway Timeout` | Quá thời gian | LLM provider không phản hồi trong deadline |

**AI Service error envelope (`POST /api/v1/chat`):**
```json
{
  "error": "LLM_ERROR",
  "detail": "Hiện tại mình chưa thể hoàn thành yêu cầu tra cứu này. Bạn vui lòng thử lại sau.",
  "retryable": true,
  "request_id": "req-..."
}
```
`error` có thể là `RATE_LIMITED`, `LLM_ERROR`, `LLM_TIMEOUT` hoặc `MCP_TOOL_ERROR`; `detail` không được chứa lỗi upstream/credential. `Retry-After` chỉ được chuyển tiếp khi provider trả về giá trị hợp lệ trong giới hạn cấu hình.

**Backend SSE error event:**
```sse
event: error
data: {"message":"Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát.","code":"LLM_ERROR","retryable":true,"request_id":"req-..."}
```
Một lượt stream chỉ phát đúng một terminal event: `done` hoặc `error`.

---

## NHÓM 1: AUTHENTICATION & USERS (`AuthModule`)

### 1.1. Đăng ký tài khoản khách hàng mới
- **Method & Path:** `POST /api/v1/auth/register`
- **Mô tả:** Khách hàng mới tự tạo tài khoản. Mặc định gán vai trò `role = 'user'`.
- **Phân quyền:** Public (Không yêu cầu đăng nhập).
- **Request Headers:** `Content-Type: application/json`
- **Request Body Schema (`RegisterDto`):**
  ```json
  {
    "full_name": "Nguyễn Văn A",
    "email": "nguyenvana@gmail.com",
    "password": "Password@123"
  }
  ```
  *Validation Constraints:*
  - `full_name`: `string`, không rỗng, tối đa 255 ký tự.
  - `email`: `string`, chuẩn RFC Email, tối đa 255 ký tự.
  - `password`: `string`, tối thiểu 6 ký tự.
- **Response Success (`201 Created`):**
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer",
    "user": {
      "id": "c1a2b3c4-d5e6-7f8a-9b0c-1d2e3f4a5b6c",
      "email": "nguyenvana@gmail.com",
      "full_name": "Nguyễn Văn A",
      "role": "user"
    }
  }
  ```
- **Response Errors:**
  - `400 Bad Request`: Email không hợp lệ hoặc mật khẩu quá ngắn.
  - `409 Conflict`: `{"statusCode": 409, "message": "Email already registered"}`

---

### 1.2. Đăng nhập hệ thống
- **Method & Path:** `POST /api/v1/auth/login`
- **Mô tả:** Đăng nhập bằng email và mật khẩu (cho cả `user` và `admin`).
- **Phân quyền:** Public.
- **Request Body Schema (`LoginDto`):**
  ```json
  {
    "email": "admin@smartcs.com",
    "password": "AdminPassword@123"
  }
  ```
- **Response Success (`200 OK`):**
  ```json
  {
    "access_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...",
    "token_type": "bearer",
    "user": {
      "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
      "email": "admin@smartcs.com",
      "full_name": "System Administrator",
      "role": "admin"
    }
  }
  ```
- **Response Errors:**
  - `401 Unauthorized`: `{"statusCode": 401, "message": "Invalid email or password"}`
  - `429 Too Many Requests`: Vượt quá số lần thử đăng nhập (Rate limit Throttler).

---

### 1.3. Lấy thông tin tài khoản hiện tại
- **Method & Path:** `GET /api/v1/auth/me`
- **Mô tả:** Lấy thông tin profile người dùng đang đăng nhập từ access token.
- **Phân quyền:** `@UseGuards(JwtAuthGuard)` (`user`, `admin`).
- **Request Headers:** `Authorization: Bearer <token>`
- **Response Success (`200 OK`):**
  ```json
  {
    "id": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
    "email": "admin@smartcs.com",
    "full_name": "System Administrator",
    "role": "admin",
    "created_at": "2026-10-24T10:00:00.000Z"
  }
  ```
- **Response Errors:**
  - `401 Unauthorized`: Token không hợp lệ hoặc đã hết hạn.

---

## NHÓM 2: QUẢN LÝ SẢN PHẨM ĐIỆN MÁY (`ProductsModule`)

### 2.1. Lấy danh sách sản phẩm
- **Method & Path:** `GET /api/v1/products`
- **Mô tả:** Danh sách các sản phẩm điện máy có hỗ trợ tài liệu và chẩn đoán kỹ thuật.
- **Phân quyền:** `@UseGuards(JwtAuthGuard)` (`user`, `admin`).
- **Query Params:**
  - `category` (optional, string enum: `washing_machine`, `air_conditioner`, `fryer`, `network_device`)
  - `search` (optional, string: tìm theo tên hoặc `modelCode`)
- **Response Success (`200 OK`):**
  ```json
  [
    {
      "id": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
      "modelCode": "T2310VBTN",
      "name": "Máy giặt LG Inverter 10kg T2310VBTN",
      "category": "washing_machine",
      "description": "Máy giặt lồng đứng Smart Inverter tiết kiệm điện",
      "manufacturer": "LG",
      "createdAt": "2026-10-24T10:00:00.000Z",
      "updatedAt": "2026-10-24T10:00:00.000Z"
    }
  ]
  ```

---

### 2.2. Lấy thông tin chi tiết một sản phẩm
- **Method & Path:** `GET /api/v1/products/:id`
- **Mô tả:** Lấy thông tin chi tiết 1 sản phẩm theo UUID.
- **Phân quyền:** `@UseGuards(JwtAuthGuard)` (`user`, `admin`).
- **Path Params:** `id`: UUID của sản phẩm.
- **Response Success (`200 OK`):**
  ```json
  {
    "id": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
    "modelCode": "T2310VBTN",
    "name": "Máy giặt LG Inverter 10kg T2310VBTN",
    "category": "washing_machine",
    "description": "Máy giặt lồng đứng Smart Inverter tiết kiệm điện",
    "manufacturer": "LG",
    "createdAt": "2026-10-24T10:00:00.000Z",
    "updatedAt": "2026-10-24T10:00:00.000Z"
  }
  ```
- **Response Errors:**
  - `400 Bad Request`: `:id` không phải UUID hợp lệ.
  - `404 Not Found`: Không tìm thấy sản phẩm.

---

### 2.3. Tạo mới sản phẩm điện máy
- **Method & Path:** `POST /api/v1/products`
- **Mô tả:** Thêm mới thiết bị điện máy vào danh mục quản lý.
- **Phân quyền:** `@UseGuards(JwtAuthGuard, RolesGuard)` + `@Roles('admin')`.
- **Request Body Schema (`CreateProductDto`):**
  ```json
  {
    "modelCode": "FV1409S4W",
    "name": "Máy giặt LG AI DD 9kg FV1409S4W",
    "category": "washing_machine",
    "description": "Máy giặt lồng ngang AI DD chăm sóc sợi vải",
    "manufacturer": "LG"
  }
  ```
  *Validation Constraints:*
  - `modelCode`: `string`, bắt buộc, duy nhất (unique), tối đa 100 ký tự.
  - `name`: `string`, bắt buộc, tối đa 255 ký tự.
  - `category`: `enum` (`washing_machine`, `air_conditioner`, `fryer`, `network_device`).
  - `description`: `string`, tùy chọn.
  - `manufacturer`: `string`, tùy chọn, tối đa 255 ký tự.
- **Response Success (`201 Created`):** Trả về đối tượng `Product` vừa tạo.
- **Response Errors:**
  - `403 Forbidden`: Người dùng thường (`user`) cố tình gọi API này.
  - `409 Conflict`: `modelCode` đã tồn tại trong cơ sở dữ liệu.

---

### 2.4. Cập nhật thông tin sản phẩm
- **Method & Path:** `PATCH /api/v1/products/:id`
- **Mô tả:** Cập nhật thông tin một sản phẩm.
- **Phân quyền:** `@Roles('admin')`.
- **Path Params:** `id`: UUID.
- **Request Body Schema (`UpdateProductDto`):** Các trường tùy chọn của `CreateProductDto`.
- **Response Success (`200 OK`):** Đối tượng `Product` sau khi sửa.
- **Response Errors:** `400`, `403`, `404`, `409`.

---

### 2.5. Xóa sản phẩm
- **Method & Path:** `DELETE /api/v1/products/:id`
- **Mô tả:** Xóa một sản phẩm. Nếu sản phẩm đã được gắn vào tài liệu `knowledge_documents` thì `product_id` trong tài liệu được set `NULL`. Nếu sản phẩm đã bị tham chiếu trong `support_tickets` thì chặn xóa để đảm bảo toàn vẹn (`409 Conflict`).
- **Phân quyền:** `@Roles('admin')`.
- **Path Params:** `id`: UUID.
- **Response Success (`204 No Content`):** Rỗng.
- **Response Errors:**
  - `403 Forbidden`: Không có quyền admin.
  - `404 Not Found`: Không tìm thấy sản phẩm.
  - `409 Conflict`: Sản phẩm đang được tham chiếu bởi Support Tickets.

---

## NHÓM 3: QUẢN LÝ TÀI LIỆU TRI THỨC (`DocumentsModule`)

### 3.1. Upload tài liệu tri thức (Ingestion Chunk-First)
- **Method & Path:** `POST /api/v1/documents/upload`
- **Mô tả:** Admin tải lên file hướng dẫn hoặc chính sách (`.pdf`, `.docx`, tối đa 50MB).
  1. Backend bóc tách nội dung bằng `pdf-parse` / `mammoth`.
  2. Cắt chunk theo cấu trúc tiêu đề (section_title) kèm đủ 6 metadata (`product_model`, `category`, `doc_type`, `page_number`, `file_name`, `section_title`).
  3. Lưu các chunk thô (`embedding = null`) vào bảng `document_chunks`.
  4. Trả về `202 Accepted` ngay lập tức để không treo UI.
  5. Kích hoạt ngầm batch embedding sang AI Service (`POST /api/v1/ingest/trigger`).
- **Phân quyền:** `@Roles('admin')`.
- **Request Headers:** `Content-Type: multipart/form-data`
- **Form Data Fields:**
  - `file`: File nhị phân (`.pdf` hoặc `.docx`, tối đa 50MB).
  - `docType`: `enum` (`manual`, `guide`, `faq`, `safety`, `catalog`, `dimensions`, `warranty_policy`, `other`).
  - `productId` (optional): `uuid` của sản phẩm liên kết.
- **Response Success (`202 Accepted`):**
  ```json
  {
    "id": "b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22",
    "fileName": "HDSD_May_Giat_LG_T2310VBTN.pdf",
    "docType": "manual",
    "productId": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
    "status": "pending",
    "progress": 0,
    "errorMessage": null,
    "uploadedById": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
    "createdAt": "2026-11-11T09:00:00.000Z",
    "updatedAt": "2026-11-11T09:00:00.000Z"
  }
  ```
- **Response Errors:**
  - `400 Bad Request`: Định dạng file không hỗ trợ hoặc `docType` sai.
  - `413 Payload Too Large`: Kích thước file > 50MB.

---

### 3.2. Lấy danh sách tài liệu tri thức
- **Method & Path:** `GET /api/v1/documents`
- **Mô tả:** Lấy danh sách tài liệu đã upload phục vụ quản trị và theo dõi tiến độ nạp vector.
- **Phân quyền:** `@Roles('admin')`.
- **Query Params:**
  - `productId` (optional, UUID)
  - `docType` (optional, DocType enum)
  - `status` (optional, enum: `pending`, `processing`, `completed`, `failed`)
  - `page` (optional, default: 1)
  - `limit` (optional, default: 20)
- **Response Success (`200 OK`):**
  ```json
  {
    "data": [
      {
        "id": "b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22",
        "fileName": "HDSD_May_Giat_LG_T2310VBTN.pdf",
        "docType": "manual",
        "productId": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
        "status": "completed",
        "progress": 100,
        "errorMessage": null,
        "uploadedById": "9b1deb4d-3b7d-4bad-9bdd-2b0d7b3dcb6d",
        "createdAt": "2026-11-11T09:00:00.000Z",
        "updatedAt": "2026-11-11T09:05:00.000Z"
      }
    ],
    "total": 1
  }
  ```

---

### 3.3. Xem trạng thái tiến độ nạp tài liệu (Polling)
- **Method & Path:** `GET /api/v1/documents/:id/status`
- **Mô tả:** Xem trạng thái và % tiến độ xử lý hiện tại của tài liệu.
- **Phân quyền:** `@Roles('admin')`.
- **Path Params:** `id`: UUID của tài liệu.
- **Response Success (`200 OK`):**
  ```json
  {
    "id": "b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22",
    "status": "processing",
    "progress": 65,
    "errorMessage": null
  }
  ```

---

### 3.4. Luồng SSE theo dõi tiến độ Ingestion thời gian thực
- **Method & Path:** `GET /api/v1/documents/:id/progress-stream`
- **Mô tả:** Mở kết nối SSE để Frontend nhận tiến độ embedding trực tiếp mà không cần polling liên tục.
- **Phân quyền:** `@Roles('admin')`.
- **Headers trả về:**
  ```http
  Content-Type: text/event-stream; charset=utf-8
  Cache-Control: no-cache, no-transform
  Connection: keep-alive
  ```
- **Các sự kiện SSE phát ra:**
  - `event: started` -> `data: {"document_id": "b1eebc99...", "total_chunks": 40}`
  - `event: progress` -> `data: {"document_id": "b1eebc99...", "progress": 50, "embedded_chunks": 20, "total_chunks": 40}`
  - `event: completed` -> `data: {"document_id": "b1eebc99...", "status": "completed", "progress": 100}`
  - `event: error` -> `data: {"document_id": "b1eebc99...", "error": "Embedding API timeout"}`

---

### 3.5. Xóa tài liệu tri thức (Cascade Clean & File Unlink)
- **Method & Path:** `DELETE /api/v1/documents/:id`
- **Mô tả:**
  1. Kiểm tra tài liệu trong bảng `knowledge_documents`. Nếu không thấy trả `404 Not Found`.
  2. Tự động xóa sạch toàn bộ các chunk liên kết trong `document_chunks` (qua cơ chế `ON DELETE CASCADE` của Foreign Key hoặc xóa tường minh) để loại bỏ 100% chunk vector mồ côi làm nhiễu kết quả Hybrid Search.
  3. Xóa bản ghi `knowledge_documents`.
  4. Thực hiện xóa file vật lý tại `./uploads/<file_path>` bằng `fs.promises.unlink` bọc trong khối `try/catch` (ghi warning log nếu file không tồn tại, tuyệt đối không làm crash API).
- **Phân quyền:** `@Roles('admin')`.
- **Path Params:** `id`: UUID của tài liệu.
- **Response Success (`200 OK` hoặc `204 No Content`):**
  ```json
  {
    "success": true,
    "message": "Document and associated vector chunks deleted successfully"
  }
  ```
- **Response Errors:**
  - `400 Bad Request`: UUID không hợp lệ.
  - `403 Forbidden`: Không có quyền admin.
  - `404 Not Found`: Không tìm thấy tài liệu.

---

### 3.6. Tải/Xem file tài liệu gốc (Document Viewer - Backlog giai đoạn sau)
- **Method & Path:** `GET /api/v1/documents/:id/download`
- **Mô tả:** Trả về file nhị phân PDF/DOCX gốc để phục vụ tính năng mở trang tài liệu tham chiếu (Document Preview theo trang trích dẫn).
- **Phân quyền:** `@UseGuards(JwtAuthGuard)` (`user`, `admin`).
- **Path Params:** `id`: UUID.
- **Response:** File stream binary với header `Content-Disposition: inline; filename="..."`.

---

## NHÓM 4: QUẢN LÝ PHIÊN ĐA HỘI THOẠI (`ConversationsModule`)

Mỗi cuộc trò chuyện gắn liền với một phiên trong bảng `chat_conversations` thuộc sở hữu của `req.user.id`. Khách hàng (`role: 'user'`) hoặc Quản trị viên (`role: 'admin'`) có thể quản lý, chuyển đổi giữa các phiên hội thoại cũ hoặc mở phiên mới bất kỳ lúc nào.

### 4.1. Lấy danh sách phiên hội thoại của tôi
- **Method & Path:** `GET /api/v1/conversations`
- **Mô tả:** Lấy danh sách các cuộc hội thoại của người dùng đang đăng nhập (`req.user.id`), sắp xếp theo thời gian cập nhật mới nhất (`ORDER BY updated_at DESC`).
- **Phân quyền & Xác thực:** Bắt buộc JWT Token qua `@UseGuards(JwtAuthGuard)` (áp dụng cho cả `user` và `admin`).
- **Path Parameters:** Không có.
- **Query Parameters:** Không có.
- **Request Headers:**
  ```http
  Authorization: Bearer <JWT_ACCESS_TOKEN>
  ```
- **Request Body:** Không có.
- **Response Success (`200 OK`):**
  ```json
  [
    {
      "id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
      "userId": "c1a2b3c4-d5e6-7f8a-9b0c-1d2e3f4a5b6c",
      "title": "Máy giặt LG báo lỗi OE không xả nước",
      "status": "active",
      "productId": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
      "createdAt": "2026-11-11T08:00:00.000Z",
      "updatedAt": "2026-11-11T08:15:00.000Z"
    }
  ]
  ```
- **Validation & Authorization Rules:**
  - Chỉ lọc các bản ghi có `user_id = req.user.id`. Tuyệt đối không để lộ hội thoại của người dùng khác.
- **Response Errors:**
  - `401 Unauthorized`: Token bị thiếu, sai định dạng hoặc đã hết hạn.

---

### 4.2. Tạo mới một phiên hội thoại
- **Method & Path:** `POST /api/v1/conversations`
- **Mô tả:** Khởi tạo một phiên hội thoại trống mới cho người dùng hiện tại.
- **Phân quyền & Xác thực:** `@UseGuards(JwtAuthGuard)`.
- **Request Headers:**
  ```http
  Authorization: Bearer <JWT_ACCESS_TOKEN>
  Content-Type: application/json
  ```
- **Request Body Schema (`CreateConversationDto`):**
  ```json
  {
    "title": "Tư vấn vệ sinh điều hòa Inverter",
    "productId": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11"
  }
  ```
  *Validation Constraints:*
  - `title`: `string`, tùy chọn. Nếu không truyền, mặc định hệ thống gán `"Cuộc trò chuyện mới"`. Tối đa 255 ký tự.
  - `productId`: `string (uuid)`, tùy chọn. Phải là UUID hợp lệ nếu được cung cấp.
- **Response Success (`201 Created`):**
  ```json
  {
    "id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
    "userId": "c1a2b3c4-d5e6-7f8a-9b0c-1d2e3f4a5b6c",
    "title": "Tư vấn vệ sinh điều hòa Inverter",
    "status": "active",
    "productId": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
    "createdAt": "2026-11-11T08:00:00.000Z",
    "updatedAt": "2026-11-11T08:00:00.000Z"
  }
  ```
- **Response Errors:**
  - `400 Bad Request`: `productId` không phải UUID hoặc `title` vượt quá 255 ký tự.
  - `401 Unauthorized`: Chưa đăng nhập.

---

### 4.3. Lấy lịch sử tin nhắn của một phiên hội thoại
- **Method & Path:** `GET /api/v1/conversations/:id/messages`
- **Mô tả:** Lấy toàn bộ danh sách tin nhắn theo thứ tự thời gian (`ORDER BY created_at ASC`) của một phiên hội thoại, phục vụ render lại giao diện khung chat khi khách hàng mở lại phiên cũ.
- **Phân quyền & Xác thực:** `@UseGuards(JwtAuthGuard)`.
- **Path Parameters:**
  - `id`: `string (uuid)` — UUID của phiên hội thoại cần truy vấn.
- **Query Parameters:** Không có.
- **Request Headers:**
  ```http
  Authorization: Bearer <JWT_ACCESS_TOKEN>
  ```
- **Response Success (`200 OK`):**
  ```json
  [
    {
      "id": "7d9b23f1-4321-4def-a1b2-c3d4e5f6a7b8",
      "conversationId": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
      "sender": "user",
      "content": "Máy giặt LG T2310VBTN của tôi báo lỗi OE và không chịu xả nước, phải làm sao?",
      "citations": [],
      "safetyWarning": null,
      "suggestedAction": null,
      "createdAt": "2026-11-11T08:00:10.000Z"
    },
    {
      "id": "8e1c34a2-5432-4ef0-b2c3-d4e5f6a7b8c9",
      "conversationId": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
      "sender": "assistant",
      "content": "Lỗi OE trên máy giặt LG T2310VBTN biểu thị sự cố tắc nghẽn đường thoát nước...",
      "citations": [
        {
          "fileName": "HDSD_LG_T2310VBTN.pdf",
          "pageNumber": 18,
          "docType": "manual",
          "sectionTitle": "Bảng mã lỗi và khắc phục",
          "snippet": "Mã OE: Nước không thoát được sau 10 phút. Kiểm tra lưới lọc cặn và ống xả."
        }
      ],
      "safetyWarning": "Vui lòng ngắt nguồn điện và khóa van cấp nước trước khi tháo lưới lọc cặn của máy giặt.",
      "suggestedAction": {
        "action": "create_ticket",
        "payload": {
          "product_model": "T2310VBTN",
          "error_code": "OE",
          "issue_summary": "Máy giặt LG T2310VBTN lỗi OE không thoát nước"
        }
      },
      "createdAt": "2026-11-11T08:00:15.000Z"
    }
  ]
  ```
- **Validation & Authorization Rules:**
  - Kiểm tra tồn tại: Nếu `id` không có trong `chat_conversations` $\rightarrow$ Trả `404 Not Found`.
  - Kiểm tra quyền sở hữu (Ownership check): Nếu `conversation.userId !== req.user.id` $\rightarrow$ Trả `403 Forbidden` (`"You do not have access to this conversation"`).
  - Tin nhắn trả về kèm đầy đủ metadata JSONB: `citations` (mảng trích dẫn), `safetyWarning` (cảnh báo hoặc null), `suggestedAction` (hành động gợi ý hoặc null).
- **Response Errors:**
  - `400 Bad Request`: `:id` không phải UUID hợp lệ.
  - `401 Unauthorized`: Chưa đăng nhập.
  - `403 Forbidden`: Người dùng không sở hữu cuộc trò chuyện này.
  - `404 Not Found`: Cuộc trò chuyện không tồn tại.

---

### 4.4. Đổi tên tiêu đề cuộc hội thoại
- **Method & Path:** `PATCH /api/v1/conversations/:id`
- **Mô tả:** Khách hàng hoặc quản trị viên đổi tên tiêu đề cuộc trò chuyện cho trực quan và dễ nhớ.
- **Phân quyền & Xác thực:** `@UseGuards(JwtAuthGuard)`.
- **Path Parameters:**
  - `id`: `string (uuid)` — UUID của cuộc hội thoại.
- **Request Body Schema (`UpdateConversationDto`):**
  ```json
  {
    "title": "Lỗi xả nước máy giặt LG phòng tắm"
  }
  ```
  *Validation Constraints:*
  - `title`: `string`, bắt buộc, không được để trống, độ dài từ 1 đến 255 ký tự.
- **Response Success (`200 OK`):**
  ```json
  {
    "id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
    "userId": "c1a2b3c4-d5e6-7f8a-9b0c-1d2e3f4a5b6c",
    "title": "Lỗi xả nước máy giặt LG phòng tắm",
    "status": "active",
    "productId": "a0eebc99-9c0b-4ef8-bb6d-6bb9bd380a11",
    "createdAt": "2026-11-11T08:00:00.000Z",
    "updatedAt": "2026-11-11T08:30:00.000Z"
  }
  ```
- **Validation & Authorization Rules:**
  - Phải kiểm tra quyền sở hữu: Người dùng chỉ được sửa hội thoại của chính mình.
- **Response Errors:**
  - `400 Bad Request`: `title` rỗng hoặc vượt quá 255 ký tự.
  - `401 Unauthorized`: Chưa đăng nhập.
  - `403 Forbidden`: Không sở hữu hội thoại.
  - `404 Not Found`: Hội thoại không tồn tại.

---

### 4.5. Xóa cuộc hội thoại
- **Method & Path:** `DELETE /api/v1/conversations/:id`
- **Mô tả:** Xóa vĩnh viễn cuộc hội thoại và tự động cascade xóa toàn bộ các tin nhắn (`chat_messages`) con nhờ ràng buộc khóa ngoại `ON DELETE CASCADE`.
- **Phân quyền & Xác thực:** `@UseGuards(JwtAuthGuard)`.
- **Path Parameters:**
  - `id`: `string (uuid)` — UUID của cuộc hội thoại cần xóa.
- **Request Body:** Không có.
- **Response Success (`204 No Content`):** Body rỗng.
- **Validation & Authorization Rules:**
  - Chỉ chủ sở hữu (`conversation.userId === req.user.id`) mới có quyền xóa.
- **Response Errors:**
  - `401 Unauthorized`: Chưa đăng nhập.
  - `403 Forbidden`: Cố tình xóa hội thoại của người khác.
  - `404 Not Found`: Hội thoại không tồn tại.

---

## NHÓM 5: CHAT ĐA HỘI THOẠI STREAMING SSE (`ChatModule`)

### 5.1. Luồng SSE Chat Đa Lượt & Proxy Zero-Buffering (`POST /api/v1/chat/stream`)

Endpoint phục vụ trải nghiệm chat thời gian thực với AI Agent qua giao thức Server-Sent Events (SSE). Đảm bảo tính nhất quán dữ liệu, chống tràn bộ nhớ và bảo toàn ngữ cảnh qua quy trình End-to-End:

#### A. Trình tự Xử lý Chi tiết (Execution Sequence):
1. **Xác thực User:** NestJS kiểm tra JWT Token qua `@UseGuards(JwtAuthGuard)`.
2. **Quản lý Conversation:**
   - Nếu `conversation_id` rỗng hoặc `null`: NestJS tự động tạo bản ghi `chat_conversations` mới với `title = message.slice(0, 50)`, gắn với `user_id = req.user.id`. Đồng thời thiết lập SSE headers và phát ngay sự kiện mở đầu xuống Frontend:
     ```sse
     event: conversation_meta
     data: {"conversation_id": "<uuid>", "title": "<50 ký tự đầu>"}

     ```
   - Nếu `conversation_id` được truyền: Kiểm tra bản ghi tồn tại (`404 Not Found` nếu không có) và quyền sở hữu (`403 Forbidden` nếu `conversation.user_id !== req.user.id`).
3. **Lưu Tin nhắn Người dùng (User Persistence):**
   - NestJS lưu bản ghi `chat_messages` của người dùng (`sender = 'user'`, `content = message`, `citations = []`) vào PostgreSQL **trước khi gọi AI Service**. Thu được `current_user_message_id`.
4. **Truy vấn Lịch sử Hội thoại (History Retrieval - Tối đa 9 Tin nhắn):**
   - Truy vấn tối đa **9 tin nhắn gần nhất** trước đó của cuộc hội thoại, loại trừ tin nhắn hiện tại vừa lưu:
     ```sql
     SELECT id, sender, content, created_at
     FROM chat_messages
     WHERE conversation_id = :conversation_id
       AND id != :current_user_message_id
     ORDER BY created_at DESC, id DESC
     LIMIT 9;
     ```
   - Đảo ngược danh sách kết quả về thứ tự thời gian cũ $\rightarrow$ mới.
   - Chuyển đổi định dạng thành mảng `history: [{ role: "user" | "assistant", content: "..." }]`.
5. **Gọi Sang AI Service (Upstream Request):**
   - Gọi `POST http://ai-service:8000/api/v1/chat/stream` với payload:
     ```json
     {
       "conversation_id": "<uuid>",
       "history": [ ...tối đa 9 messages... ],
       "query": "Câu hỏi hiện tại"
     }
     ```
   - Câu hỏi hiện tại (`query`) được tính là tin nhắn thứ 10. Tổng số messages nạp vào LangGraph Agent State luôn $\le 10$.
6. **Proxy SSE & Parse Ranh giới Frame:**
   - **Quy tắc bắt buộc:** Một network chunk không nhất thiết tương ứng một SSE event hoàn chỉnh. NestJS duy trì buffer và parse các sự kiện theo ranh giới `\n\n`.
   - Ngay khi nhận được từng frame hợp lệ, NestJS chuyển tiếp ngay xuống Frontend với header `X-Accel-Buffering: no` (Zero-buffering, TTFT < 2s).
   - Trong quá trình stream, NestJS tích lũy `token` thành chuỗi câu trả lời hoàn chỉnh `accumulatedContent`, đồng thời thu thập các mảng metadata `citations`, `safety_warning`, `suggested_action`.
7. **Lưu Trữ Bất Đồng Bộ Tin Nhắn Assistant & Phát `done`:**
   - Khi nhận `event: done` từ AI Service:
     - NestJS **tạm dừng, chưa gửi `done` xuống Frontend**.
     - Thực hiện ghi DB bất đồng bộ: Tạo 1 bản ghi `chat_messages` (`sender = 'assistant'`, `content = accumulatedContent`, `citations`, `safety_warning`, `suggested_action`).
     - Cập nhật `chat_conversations.updated_at = NOW()`.
     - Chờ thao tác persistence thành công $\rightarrow$ Phát sự kiện `event: done` xuống Frontend và đóng luồng `res.end()`.
     - *Nếu lưu DB thất bại:* Ghi log lỗi và phát `event: error\ndata: {"message": "Lưu tin nhắn thất bại"}\n\n`, **tuyệt đối không phát `done` thành công**.
8. **Kiểm soát Giao dịch & Concurrency:**
   - Tuyệt đối không giữ mở database transaction trong toàn bộ thời gian chờ LLM stream.
   - Frontend khóa ô nhập tin nhắn trong khi đang nhận stream (chỉ cho phép 1 turn tích cực tại một thời điểm trên một conversation).
   - Nếu client ngắt kết nối (`req.on('close')`), NestJS kích hoạt `AbortController` hủy upstream request sang AI Service.

- **Phân quyền & Xác thực:** `@UseGuards(JwtAuthGuard)` (`user`, `admin`).
- **Request Headers:**
  ```http
  Authorization: Bearer <JWT_TOKEN>
  Content-Type: application/json
  Accept: text/event-stream
  ```
- **Request Body Schema (`ChatStreamDto`):**
  ```json
  {
    "conversation_id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
    "message": "Tôi đã làm sạch lưới lọc cặn rồi nhưng máy vẫn tiếp tục kêu tít tít và báo lỗi OE"
  }
  ```
  *Validation Constraints:*
  - `conversation_id`: `string (uuid)`, tùy chọn (nếu null/rỗng $\rightarrow$ tự tạo mới).
  - `message`: `string`, bắt buộc, độ dài từ 1 đến 4,000 ký tự.

- **Response Headers:**
  ```http
  Content-Type: text/event-stream; charset=utf-8
  Cache-Control: no-cache, no-transform
  Connection: keep-alive
  X-Accel-Buffering: no
  ```

- **Quy cách Chuỗi Sự Kiện SSE Chuẩn (Wire Format):**

```sse
event: conversation_meta
data: {"conversation_id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92", "title": "Tôi đã làm sạch lưới lọc cặn rồi nhưng máy vẫn báo..."}

event: token
data: {"content": "Chào"}

event: token
data: {"content": " bạn,"}

event: token
data: {"content": " nếu bạn đã vệ sinh lưới lọc cặn mà máy giặt vẫn báo lỗi OE..."}

event: citation
data: {"citations": [{"file_name": "HDSD_LG_T2310VBTN.pdf", "page_number": 18, "doc_type": "manual", "section_title": "Khắc phục sự cố thoát nước", "snippet": "Nếu bơm xả bị kẹt hoặc hỏng van xả, cần liên hệ kỹ thuật viên."}]}

event: safety_warning
data: {"safety_warning": "Tuyệt đối không tự ý dùng vật nhọn chọc sâu vào cánh quạt mô tơ bơm xả khi thiết bị đang cắm điện."}

event: suggested_action
data: {"action": "create_ticket", "proposal_id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92", "payload": {"subject": "Máy giặt LG không thoát nước", "description": "Máy báo lỗi OE dù đã vệ sinh lưới lọc cặn", "product_model": "T2310VBTN", "error_code": "OE"}}

event: done
data: {"status": "completed"}
```

- **Xử lý sự kiện lỗi:**
```sse
event: error
data: {"message": "Dịch vụ AI đang quá tải, vui lòng thử lại sau giây lát."}
```

---

## NHÓM 6: QUẢN LÝ PHIẾU HỖ TRỢ KỸ THUẬT (`TicketsModule`)

### 6.1. Khách hàng xác nhận gửi phiếu hỗ trợ (Ticket Confirmation)
- **Method & Path:** `POST /api/v1/tickets/confirm`
- **Mô tả:** Khi AI phát ra sự kiện `suggested_action: "create_ticket"`, giao diện khách hàng hiển thị Card Xác nhận Tạo Phiếu. Người dùng xem lại hoặc chỉnh sửa nhẹ thông tin và bấm "Gửi phiếu hỗ trợ". API này tạo bản ghi trong bảng `support_tickets` với trạng thái ban đầu `status = 'open'`.
- **Phân quyền:** `@UseGuards(JwtAuthGuard)` (Chỉ dành riêng cho `user`).
- **Request Body Schema (`ConfirmTicketDto`):**
  ```json
  {
    "proposal_id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
    "product_model": "T2310VBTN",
    "error_code": "OE",
    "subject": "Máy giặt LG T2310VBTN lỗi OE không thoát nước",
    "description": "Máy vẫn báo lỗi OE khi đến chu trình xả.",
    "steps_already_tried": "Đã vệ sinh lưới lọc."
  }
  ```
- **Response Success (`201 Created`):**
  ```json
  {
    "id": "e4a7c291-7d12-4c3e-9081-34b5f8910a34",
    "ticketCode": "TK-20261111-001",
    "status": "open",
    "subject": "Máy giặt LG T2310VBTN lỗi OE không thoát nước",
    "createdAt": "2026-11-11T08:20:00.000Z"
  }
  ```
- `proposal_id` là ID của assistant message do backend gắn sau khi lưu, không phải ID conversation hay ID do mô hình sinh. Chỉ chủ sở hữu đề xuất mới có thể xác nhận. `product_model`, `error_code` và `steps_already_tried` là tùy chọn; không chấp nhận `conversation_id` hoặc `mcp_tool_logs`.
- Xác nhận đã hoàn tất trả về ticket gốc. Nếu đang chờ thực thi, gửi lại cùng nội dung để thử lại; thay đổi nội dung trả `409`. `503` cho biết điều phối chưa xác nhận được kết quả, không có nghĩa ticket chắc chắn chưa được tạo.

---

### 6.2. Lấy danh sách phiếu hỗ trợ
- **Method & Path:** `GET /api/v1/tickets`
- **Mô tả:**
  - Với **User**: Chỉ trả về danh sách phiếu do chính mình tạo (`user_id = req.user.id`).
  - Với **Admin**: Trả về toàn bộ danh sách phiếu trong hệ thống để xử lý tiếp nhận.
- **Phân quyền:** `@UseGuards(JwtAuthGuard)` (`user`, `admin`).
- **Query Params:**
  - `status` (optional: `open`, `in_progress`, `closed`)
  - `page` (optional, default: 1)
  - `limit` (optional, default: 20)
- **Response Success (`200 OK`):**
  ```json
  {
    "data": [
      {
        "id": "e4a7c291-7d12-4c3e-9081-34b5f8910a34",
        "ticketCode": "TK-20261111-001",
        "conversationId": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
        "userId": "c1a2b3c4-d5e6-7f8a-9b0c-1d2e3f4a5b6c",
        "productModel": "T2310VBTN",
        "errorCode": "OE",
        "subject": "Máy giặt LG T2310VBTN lỗi OE không thoát nước",
        "status": "open",
        "createdAt": "2026-11-11T08:20:00.000Z",
        "updatedAt": "2026-11-11T08:20:00.000Z"
      }
    ],
    "total": 1
  }
  ```

---

### 6.3. Xem chi tiết phiếu hỗ trợ & Luồng trao đổi riêng (Ticket Thread)
- **Method & Path:** `GET /api/v1/tickets/:id`
- **Mô tả:** Lấy thông tin chi tiết một ticket. Thread được tải riêng bằng `GET /api/v1/tickets/:id/messages`.
- **Phân quyền:** `@UseGuards(JwtAuthGuard)`. User chỉ được xem ticket của mình; Admin xem được mọi ticket.
- **Path Params:** `id`: UUID của Ticket.
- **Response Success (`200 OK`):**
  ```json
  {
    "id": "e4a7c291-7d12-4c3e-9081-34b5f8910a34",
    "status": "in_progress",
    "subject": "Máy giặt LG T2310VBTN lỗi OE không thoát nước",
    "description": "Đã làm theo hướng dẫn tháo vệ sinh lưới lọc nhưng máy vẫn báo lỗi OE...",
    "productModel": "T2310VBTN",
    "errorCode": "OE",
    "messages": [
      {
        "id": "3b2c1a09-8976-4d21-9988-112233445566",
        "sender": "admin",
        "content": "Chào anh/chị, kỹ thuật viên LG đã tiếp nhận phiếu và sẽ liên hệ hỗ trợ tại nhà vào 14h chiều nay.",
        "createdAt": "2026-11-11T09:00:00.000Z"
      }
    ]
  }
  ```

---

### 6.4. Admin cập nhật trạng thái phiếu hỗ trợ
- **Method & Path:** `PATCH /api/v1/tickets/:id/status`
- **Mô tả:** Admin chuyển trạng thái phiếu (`open` -> `in_progress` -> `closed`).
- **Phân quyền:** `@Roles('admin')`.
- **Request Body Schema:**
  ```json
  {
    "status": "in_progress"
  }
  ```
- **Response Success (`200 OK`):** Đối tượng Ticket cập nhật.

---

### 6.5. Gửi tin nhắn trao đổi trong Ticket (Thread Reply)
- **Method & Path:** `POST /api/v1/tickets/:id/messages`
- **Mô tả:** Khách hàng hoặc Admin phản hồi tin nhắn trong thread riêng của Ticket (tách biệt hoàn toàn với lịch sử Chat AI).
- **Phân quyền:** `@UseGuards(JwtAuthGuard)`.
- **Request Body Schema:**
  ```json
  {
    "content": "Dạ em đã nhận được lịch hẹn, cảm ơn kỹ thuật viên!"
  }
  ```
- **Response Success (`201 Created`):**
  ```json
  {
    "id": "4c3d2e1f-9087-4e32-aa11-223344556677",
    "ticketId": "e4a7c291-7d12-4c3e-9081-34b5f8910a34",
    "sender": "user",
    "content": "Dạ em đã nhận được lịch hẹn, cảm ơn kỹ thuật viên!",
    "createdAt": "2026-11-11T09:15:00.000Z"
  }
  ```

---

### 6.6. Tạo phiếu thủ công và đọc thread

- `POST /api/v1/tickets` (`user`): cùng các trường nội dung như xác nhận, nhưng dùng `conversation_id` tùy chọn thay cho `proposal_id`. Nếu gửi conversation thì phải thuộc khách. Bắt buộc header `Idempotency-Key` (UUID); dùng lại khóa cùng nội dung trả về ticket cũ, đổi nội dung trả `409`. Backend ghi trực tiếp, `createdByAi: false`, không gọi MCP.
- `GET /api/v1/tickets/:id/messages?page=1&limit=20` (`user` sở hữu hoặc `admin`): trả `{data,total}`, mới nhất trước. `sender` và `senderUserId` lấy từ JWT khi gửi; `senderUserId` có thể `null` với dữ liệu cũ.
- Ticket `closed` vẫn đọc được nhưng không gửi thêm được (`409`). UI chỉ polling danh sách/chi tiết đang mở mỗi 15 giây, không polling nền khi tab ẩn.

## NHÓM 7: INTERNAL API GIỮA BACKEND & AI SERVICE (`ai-service`)

**Thực thi ticket đã xác nhận:** NestJS lưu proof trước rồi gọi `POST /api/v1/internal/tickets/execute` trên AI bằng bearer `TICKET_DISPATCH_SECRET`. AI thực thi MCP tool nội bộ, gọi cùng path trên NestJS bằng bearer `TICKET_CALLBACK_SECRET`. Hai secret phải khác nhau. Body mỗi chặng chỉ có `{ "confirmation_id": "<UUID>" }`. Backend khóa proof và ghi ticket trong cùng transaction; không mở transaction qua network. Gateway trả `404` cho route nội bộ.

> **Lưu ý:** Các endpoint này chạy nội bộ giữa NestJS Backend và FastAPI AI Service trên mạng container nội bộ (`http://ai-service:8000/api/v1`). Không public trực tiếp ra Internet.

### 7.1. Health Check & Kiểm tra kết nối pgvector
- **Method & Path:** `GET /health`
- **Mô tả:** Kiểm tra tình trạng sẵn sàng của AI Service, phiên bản model và kết nối tới cơ sở dữ liệu `pgvector`.
- **Phân quyền:** Public / Internal.
- **Response Success (`200 OK`):**
  ```json
  {
    "status": "ok",
    "version": "1.0.0",
    "model": "gpt-4o-mini",
    "timestamp": "2026-11-11T08:00:00.000Z"
  }
  ```

---

### 7.2. Kích hoạt Batch Ingestion Vector (Re-ingest Safe)
- **Method & Path:** `POST /api/v1/ingest/trigger`
- **Mô tả:** Backend thông báo AI Service bắt đầu nhúng vector $\mathbb{R}^{768}$ cho các chunks của `document_id` đã được lưu thô trong bảng `document_chunks`. AI Service tự động xóa các chunk vector lỗi thời nếu re-ingest để tránh duplicate.
- **Request Body Schema (`IngestTriggerRequest`):**
  ```json
  {
    "document_id": "b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22",
    "total_chunks": 35,
    "metadata": {
      "product_model": "T2310VBTN",
      "category": "washing_machine",
      "doc_type": "manual",
      "file_name": "HDSD_May_Giat_LG_T2310VBTN.pdf"
    }
  }
  ```
- **Response Success (`202 Accepted`):**
  ```json
  {
    "status": "accepted",
    "message": "Ingestion job started in background",
    "document_id": "b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22",
    "stream_url": "/api/v1/ingest/stream/b1eebc99-9c0b-4ef8-bb6d-6bb9bd380a22",
    "timestamp": "2026-11-11T08:00:01.000Z"
  }
  ```

---

### 7.3. Luồng SSE Ingest Stream Nội bộ
- **Method & Path:** `GET /api/v1/ingest/stream/{document_id}`
- **Mô tả:** AI Service phát tiến độ batch embedding để NestJS bắt lấy và cập nhật vào bảng `knowledge_documents` đồng thời chuyển tiếp tới client.
- **Response SSE Events:** `started`, `progress`, `completed`, `error`.

---

### 7.4. Internal AI Chat Stream (LangGraph ReAct Node)
- **Method & Path:** `POST /api/v1/chat/stream` (hoặc `POST /chat/stream` nội bộ container `ai-service:8000`)
- **Mô tả:** Endpoint xử lý hội thoại thông minh nội bộ giữa NestJS Backend và FastAPI AI Service. Nhận câu hỏi mới nhất (`query`) kèm tối đa 9 tin nhắn trước đó (`history`). LangGraph Agent nạp vào `GraphState` (tổng số messages $\le 10$), thực hiện NLU/Query Rewriting, kích hoạt 4 MCP Tools, thực hiện Hybrid Search RRF và stream trực tiếp 5 sự kiện SSE nghiệp vụ.
- **Nguyên tắc cốt lõi:**
  - AI Service **hoàn toàn Stateless** đối với phiên hội thoại: AI Service không tự ý truy cập database của NestJS để lấy lịch sử chat.
  - NestJS chịu trách nhiệm duy nhất (Single Source of Truth) trong việc truy vấn và cung cấp danh sách `history`.
  - Giới hạn Context: `history` tối đa **9 phần tử** + `query` là phần tử **thứ 10** = Context tối đa 10 messages trong LangChain State.
  - AI Service phát `token`, `citation`, `safety_warning`, `suggested_action`, `done` và `error`. `mcp_tool_logs` chỉ phát trên stream nội bộ `/api/v1/chat/stream` khi có service credential hợp lệ; backend không chuyển tiếp hoặc lưu log này vào history khách. `conversation_meta` do NestJS quản lý.

- **Request Body Schema (`ChatStreamRequest`):**
  ```json
  {
    "conversation_id": "f5d9472e-0a56-4b92-8051-54e7d97bfa92",
    "history": [
      {
        "role": "user",
        "content": "Máy giặt LG T2310VBTN báo lỗi OE không xả nước"
      },
      {
        "role": "assistant",
        "content": "Lỗi OE là lỗi xả nước. Bạn hãy kiểm tra lưới lọc cặn ở góc dưới bên phải máy."
      }
    ],
    "query": "Tôi đã vệ sinh lưới lọc cặn rồi nhưng máy vẫn tiếp tục kêu tít tít và báo lỗi OE"
  }
  ```

- **Mô tả chi tiết các trường dữ liệu (Field Definitions):**
  - `conversation_id`: `string (uuid) | null` — UUID của phiên hội thoại phục vụ telemetry/tracing logs (không dùng để query DB).
  - `history`: `list[ChatHistoryMessage]` — Danh sách tối đa **9 tin nhắn** gần nhất trước đó của cuộc hội thoại, sắp xếp theo thứ tự thời gian cũ $\rightarrow$ mới. Không bao gồm câu hỏi hiện tại. Mỗi item chỉ gồm `role` (`"user"` hoặc `"assistant"`) và `content` (`string`).
  - `query`: `string` — Câu hỏi hiện tại của người dùng (tính là message thứ 10), độ dài từ 1 đến 4,000 ký tự.

- **Pydantic Schema Chuẩn:**
  ```python
  class ChatHistoryMessage(BaseModel):
      role: Literal["user", "assistant"]
      content: str = Field(..., min_length=1, description="Nội dung tin nhắn")

  class ChatStreamRequest(BaseModel):
      conversation_id: str | None = Field(default=None, description="UUID phiên hội thoại để trace log")
      history: list[ChatHistoryMessage] = Field(
          default_factory=list,
          max_length=9,
          description="Tối đa 9 messages lịch sử theo thứ tự cũ -> mới (loại trừ query hiện tại)",
      )
      query: str = Field(
          ...,
          min_length=1,
          max_length=4000,
          description="Câu hỏi hiện tại của người dùng (tính là message thứ 10)",
      )
  ```

- **5 Khung Sự kiện SSE Nghiệp Vụ Phát ra từ AI Service:**
  1. `event: token` $\rightarrow$ `data: {"content": "<từng token từ LLM>"}`
  2. `event: citation` $\rightarrow$ `data: {"citations": [{"file_name": "...", "page_number": 18, "doc_type": "manual", "section_title": "...", "snippet": "..."}]}`
  3. `event: safety_warning` $\rightarrow$ `data: {"safety_warning": "<cảnh báo an toàn ngắt điện / khóa van>"}`
  4. `event: suggested_action` $\rightarrow$ `data: {"action": "create_ticket", "payload": {"subject": "...", "description": "...", "product_model": "...", "error_code": "..."}}` (bản nháp nội bộ, không có `proposal_id`).
  5. `event: done` $\rightarrow$ `data: {"status": "completed"}`
  6. *(Khi có lỗi)* `event: error` $\rightarrow$ `data: {"message": "<chi tiết lỗi>"}`

---

## NHÓM 8: MCP TOOLS SCHEMAS (AI SERVICE MODEL CONTEXT PROTOCOL)

Hệ thống AI Service tích hợp 4 MCP Tools chuẩn tại `ai-service/app/mcp/tools/`:

### 8.1. `search_user_manuals`
- **Mục đích:** Tìm kiếm ngữ nghĩa trong hướng dẫn sử dụng, quy trình thao tác và bảng thông số kỹ thuật theo từng model.
- **Input Schema:**
  ```json
  {
    "type": "object",
    "required": ["query"],
    "properties": {
      "query": { "type": "string", "description": "Câu hỏi hoặc từ khóa cần tra cứu trong tài liệu" },
      "product_model": { "type": "string", "description": "Mã model thiết bị (ví dụ: T2310VBTN)" },
      "doc_type": { "type": "string", "default": "manual", "enum": ["manual", "guide"] },
      "top_k": { "type": "integer", "default": 5, "minimum": 1, "maximum": 20 }
    }
  }
  ```
- **Output Schema:**
  ```json
  [
    {
      "content": "string (nội dung trích đoạn)",
      "file_name": "string (tên file gốc)",
      "page_number": 14,
      "section_title": "string (tên mục tài liệu)",
      "similarity_score": 0.82
    }
  ]
  ```

---

### 8.2. `lookup_error_code` (Hybrid Search RRF: FTS tsvector + Vector $\mathbb{R}^{768}$)
- **Mục đích:** Tra cứu nguyên nhân, hướng xử lý và cảnh báo an toàn của mã lỗi kỹ thuật. Kết hợp Full-Text Search chính xác và Cosine Vector Similarity.
- **Thuật toán RRF:**
  $$RRF\_Score(d) = \frac{1.5}{60 + Rank_{fts}(d)} + \frac{1.0}{60 + Rank_{vec}(d)}$$
- **Input Schema:**
  ```json
  {
    "type": "object",
    "required": ["error_code"],
    "properties": {
      "error_code": { "type": "string", "description": "Mã lỗi kỹ thuật (ví dụ: OE, E10, LE, dE)" },
      "product_model": { "type": "string", "description": "Mã model thiết bị" },
      "symptom_description": { "type": "string", "description": "Mô tả triệu chứng đi kèm nếu có" }
    }
  }
  ```
- **Output Schema:**
  ```json
  {
    "cause": "Nguyên nhân chính gây ra mã lỗi",
    "steps": [
      "Bước 1: Ngắt nguồn điện máy giặt",
      "Bước 2: Mở nắp lưới lọc cặn phía trước góc phải và xả hết nước tồn",
      "Bước 3: Vệ sinh sạch cặn bẩn và lắp lại chặt"
    ],
    "safety_notes": [
      "Bắt buộc ngắt nguồn điện và mang găng tay bảo hộ trước khi thao tác"
    ],
    "source": {
      "file_name": "HDSD_LG_T2310VBTN.pdf",
      "page_number": 18
    }
  }
  ```

---

### 8.3. `check_warranty_policy`
- **Mục đích:** Tra cứu điều kiện bảo hành, quy định đổi trả và thời hạn bảo hành thiết bị.
- **Input Schema:**
  ```json
  {
    "type": "object",
    "required": ["product_model", "query"],
    "properties": {
      "product_model": { "type": "string", "description": "Mã model sản phẩm" },
      "query": { "type": "string", "description": "Câu hỏi thắc mắc về quyền lợi bảo hành" }
    }
  }
  ```
- **Output Schema:**
  ```json
  [
    {
      "content": "Quy định bảo hành động cơ Smart Inverter 10 năm...",
      "file_name": "Chinh_Sach_Bao_Hanh_LG_2026.pdf",
      "page_number": 3
    }
  ]
  ```

---

### 8.4. `create_support_ticket`
- **Mục đích:** Khởi tạo yêu cầu hỗ trợ kỹ thuật viên. **Lưu ý nghiệp vụ:** Agent chỉ gợi ý sự kiện `suggested_action: "create_ticket"`, KHÔNG tự ý gọi tool này; chỉ gọi sau khi người dùng bấm xác nhận trên UI thông qua endpoint `POST /api/v1/tickets/confirm`.
- **Input Schema:**
  ```json
  {
    "type": "object",
    "required": ["conversation_id", "product_model", "issue_description", "steps_already_tried"],
    "properties": {
      "conversation_id": { "type": "string", "description": "UUID của phiên hội thoại" },
      "product_model": { "type": "string", "description": "Mã model thiết bị" },
      "error_code": { "type": "string", "description": "Mã lỗi thiết bị" },
      "issue_description": { "type": "string", "description": "Tóm tắt sự cố" },
      "steps_already_tried": { "type": "string", "description": "Các bước khách đã tự thử tại nhà" }
    }
  }
  ```
- **Output Schema:**
  ```json
  {
    "ticket_id": "e4a7c291-7d12-4c3e-9081-34b5f8910a34",
    "status": "open"
  }
  ```

---

## 9. MA TRẬN ÁNH XẠ KIỂM THỬ (TEST ACCEPTANCE CRITERIA)

| Endpoint | Input Test Key | Expected Status | Ghi chú nghiệm thu |
| :--- | :--- | :--- | :--- |
| `POST /api/v1/auth/register` | Email mới hợp lệ | `201 Created` | Trả về `access_token` và `user` object |
| `POST /api/v1/auth/login` | Email/Pass đúng | `200 OK` | Trả về `access_token` |
| `DELETE /api/v1/documents/:id` | UUID tài liệu hợp lệ | `204 No Content` / `200 OK` | Xóa sạch bảng con `document_chunks` và xóa file vật lý |
| `GET /api/v1/conversations/:id/messages` | Token của User A đọc hội thoại User B | `403 Forbidden` | Đảm bảo bảo mật đa người dùng |
| `POST /api/v1/chat/stream` | Hỏi mã lỗi: `"Máy giặt báo lỗi OE"` | SSE Stream | Phát đủ 5 sự kiện: `token`, `citation`, `safety_warning`, `suggested_action`, `done` |
| `POST /api/v1/tickets/confirm` | Payload từ Card UI | `201 Created` | Tạo bản ghi trong `support_tickets` với `status: 'open'` |
