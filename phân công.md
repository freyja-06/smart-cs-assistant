# KẾ HOẠCH PHÂN CÔNG CÔNG VIỆC & KIẾN TRÚC TRIỂN KHAI DỰ ÁN SMART CUSTOMER SUPPORT & KNOWLEDGE BASE
*(Bám sát yêu cầu Bài tập lớn Trí tuệ nhân tạo – Track 1.1: Application Track)*

---

## 1. Tổng Quan Bài Toán Thực Tế & Kiến Trúc Hệ Thống

### 1.1. Tóm tắt bài toán thực tiễn
Các sàn thương mại điện tử, hãng thiết bị gia dụng – điện tử (máy giặt, điều hòa, thiết bị mạng...) hoặc ứng dụng SaaS sở hữu hàng nghìn mã sản phẩm (SKU/Model). Đi kèm với đó là hàng trăm tệp **Hướng dẫn sử dụng (User Manual)** dài hàng trăm trang, bảng **Mã lỗi kỹ thuật (Error Codes)** và **Chính sách bảo hành, đổi trả** phức tạp. 
* **Hạn chế hiện tại:** Các Chatbot kịch bản truyền thống (Rule-based / Keyword matching) chỉ trả lời được câu hỏi cứng, buộc khách hàng phải chờ tổng đài viên hoặc tự lật tìm trong file PDF dài.
* **Giải pháp RAG + MCP Server của nhóm:** Khi khách hàng hỏi *"Máy giặt Inverter model X của tôi báo lỗi E10 và không xả nước thì xử lý thế nào trước khi gọi bảo hành?"*, hệ thống sử dụng **RAG** và **MCP Tools** để tra cứu chính xác cẩm nang kỹ thuật của đúng dòng máy đó, trích xuất từng bước tự kiểm tra tại nhà (vệ sinh lưới lọc, kiểm tra van cấp/xả nước), đính kèm **cảnh báo an toàn điện**, kiểm tra điều kiện bảo hành và hỗ trợ tạo phiếu yêu cầu kỹ thuật (Support Ticket) nếu không tự khắc phục được.

### 1.2. Kiến trúc tổng thể (Microservices đóng gói bằng Docker)

```
┌────────────────────────────────────────────────────────────────────────────┐
│                   FRONTEND (React + TypeScript + Tailwind)                 │
│  • Cổng Khách hàng/CSKH: Khung Chat AI (SSE Streaming), Chọn dòng máy,     │
│    Hiển thị thẻ Cảnh báo an toàn & Trích dẫn trang tài liệu kỹ thuật gốc   │
│  • Cổng Quản trị (Admin KB): Quản lý sản phẩm, Upload hàng loạt tài liệu   │
│    User Manual / Chính sách bảo hành (PDF/DOCX) & Quản lý Ticket bảo hành  │
└─────────────────────────────────────┬──────────────────────────────────────┘
                                      │ REST API / SSE (Server-Sent Events)
                                      ▼
┌────────────────────────────────────────────────────────────────────────────┐
│                   CORE BACKEND (NestJS + TypeScript)                       │
│  • Quản lý nghiệp vụ (Danh mục Sản phẩm, Tài liệu KB, Phiên chat, Ticket)  │
│  • Xử lý bất đồng bộ (Queue/Async I/O) khi bóc tách & nạp hàng loạt PDF    │
│  • Đóng vai trò Orchestrator / MCP Client kết nối sang AI Service          │
└──────────────────┬──────────────────────────────────┬──────────────────────┘
                   │ TypeORM / Prisma                 │ HTTP / SSE / MCP Protocol
                   ▼                                  ▼
┌─────────────────────────────────────┐  ┌───────────────────────────────────┐
│     DATABASE LAYER (Dockerized)     │  │   AI & RAG SERVICE (FastAPI)      │
│  • PostgreSQL: Lưu Sản phẩm, Ticket │  │  • LangGraph (HAgentService)      │
│  • pgvector / Qdrant: Lưu Vector    │  │  • MCP Server (Expose CS Tools)   │
│   Embeddings của Manual & Chính sách│  │  • Embedding (Google / Ollama)    │
└─────────────────────────────────────┘  └───────────────────────────────────┘
```

### Danh mục công nghệ (Tech Stack):
* **Frontend:** React 18+, TypeScript, Tailwind CSS, Lucide Icons, React Query / Zustand.
* **Core Backend:** NestJS (TypeScript), Swagger (OpenAPI), BullMQ/Async Queue (xử lý file tài liệu kỹ thuật), SSE.
* **AI & RAG Service (Đã có base code):** Python 3.11, FastAPI, LangGraph (`HAgentService`), LangChain, Model Context Protocol (`mcp`), Google GenAI (`gemini-2.5-flash` / `text-embedding-004`) hoặc OpenAI-compatible API (`shopaikey`) / Ollama.
* **Database:** PostgreSQL tích hợp extension `pgvector` (gộp Relational DB và Vector DB vào 1 container duy nhất, lưu trữ cả thông tin sản phẩm, bảo hành và vector tài liệu).
* **DevOps & Quản lý dự án:** GitLab (Source Control, Issue Board), GitLab CI/CD, Docker & Docker Compose, **AI Merge Request Reviewer** (tích hợp OpenCode / LLM API tự động review code khi tạo MR).

---

## 2. Cơ Cấu Nhóm (5 Thành Viên) & Định Hướng Phân Bổ Nguồn Lực

Vì bạn là thành viên duy nhất nắm vững kỹ thuật **RAG & MCP Server**, việc tách biệt rõ ranh giới giữa **AI Service (Python)** và **Core Backend (NestJS)** sẽ giúp 2 bạn Dev còn lại làm việc độc lập qua API/Contract mà không bị phụ thuộc (block) lẫn nhau. Hai thành viên không code chuyên sâu sẽ gánh vác toàn bộ khối lượng của **3 sản phẩm báo cáo**, **kiểm chứng Nhật ký AI (AI Usage Log)**, **chuẩn bị bộ dữ liệu User Manual + Chính sách chuẩn (Ground Truth)** và **kiểm thử đánh giá hiệu năng AI**.

| Mã TV | Vai trò (Role) | Trọng trách cốt lõi trong Dự án & Báo cáo |
| :--- | :--- | :--- |
| **TV1 (Bạn)** | **Team Lead, AI/RAG Engineer & DevOps** | Phát triển hoàn chỉnh RAG Pipeline, LangGraph Agent, MCP Server cho nghiệp vụ CSKH; thiết lập Docker Compose, GitLab CI/CD và bot AI tự động review Merge Request; điều phối chung. |
| **TV2** | **Backend Developer (NestJS & Database)** | Phát triển hệ thống Backend với NestJS (TypeScript), thiết kế CSDL PostgreSQL, xử lý trích xuất văn bản từ User Manual (PDF/DOCX), tích hợp API/MCP sang `ai-service`, quản lý luồng SSE Streaming. |
| **TV3** | **Frontend Developer (React & Tailwind)** | Thiết kế UI/UX, xây dựng ứng dụng Web với React + TypeScript + Tailwind CSS: Trang quản trị Kho tri thức (Upload Manual/Policy), Quản lý Ticket, và giao diện Chatbot CSKH thời gian thực kèm dẫn chứng. |
| **TV4** | **Business Analyst (BA), Product & Doc Lead** | Chủ trì **Sản phẩm 1** (Báo cáo sự cần thiết) và tổng hợp **Sản phẩm 2** (Báo cáo sản phẩm); vẽ các biểu đồ phân tích hệ thống (Use Case, Activity, Sequence); xây dựng kịch bản Demo & tài liệu hướng dẫn sử dụng. |
| **TV5** | **QA Engineer, AI Evaluator & AI Log Lead** | Chủ trì **Sản phẩm 3** (Nhật ký sử dụng AI cho cả nhóm); thu thập Dataset (User Manual + Chính sách bảo hành thực tế); thiết kế kịch bản kiểm thử và đo lường định lượng hiệu quả của RAG (Mục 6 của bài tập lớn). |

---

## 3. Phân Công Công Việc Chi Tiết Cho Từng Thành Viên

### 3.1. Thành viên 1 (Bạn) – Team Lead / AI & RAG Service / DevOps
Bạn sẽ phát triển tiếp dựa trên bộ khung code Python FastAPI (`app/`) hiện có của nhóm:

1. **Phát triển lõi RAG & Vector Search cho Kho Tri Thức (`app/services/`):**
   * Kết nối `GoogleEmbeddingService` / `OllamaEmbeddingService` (đã có trong `app/services/embedding.py`) với Vector Store (`pgvector` hoặc `Qdrant`).
   * Xây dựng chiến lược **Chunking thông minh cho tài liệu kỹ thuật & chính sách**: Chia nhỏ theo cấu trúc tiêu đề (*Thông số kỹ thuật, Hướng dẫn lắp đặt, Bảng mã lỗi & Cách khắc phục, Cảnh báo an toàn, Điều khoản bảo hành*) kèm Metadata (`product_model`, `category`, `doc_type`, `page_number`, `file_name`) để truy xuất đúng dòng máy và trích dẫn chính xác số trang.
2. **Triển khai MCP Server cho nghiệp vụ Hỗ trợ Khách hàng (`app/mcp/`):**
   * Áp dụng tài liệu `MCP-Integration-Guide.md` để xây dựng các MCP Tools chuẩn JSON Schema:
     * `search_user_manuals`: Tìm kiếm ngữ nghĩa hướng dẫn sử dụng, quy trình vận hành và cảnh báo an toàn theo model sản phẩm.
     * `lookup_error_code`: Tra cứu chính xác nguyên nhân và các bước tự xử lý tại nhà cho một mã lỗi cụ thể (ví dụ: lỗi `E10`, `OE`, `LE` trên máy giặt/điều hòa).
     * `check_warranty_policy`: Tra cứu chính sách đổi trả, điều kiện được/từ chối bảo hành và thời hạn bảo hành của sản phẩm.
     * `create_support_ticket`: Tự động khởi tạo phiếu yêu cầu kỹ thuật viên bảo hành khi khách hàng báo đã thử các bước nhưng vẫn không khắc phục được lỗi.
3. **Mở rộng LangGraph Workflow (`app/services/agents/graph/workflow.py`):**
   * Nâng cấp đồ thị `ProcessState` hiện tại (`START -> process_input -> llm_invoke -> END`) thành luồng **Agentic RAG**: Phân loại ý định khách hàng (Hỏi lỗi kỹ thuật / Hỏi chính sách bảo hành / Yêu cầu tạo phiếu sửa chữa) $\rightarrow$ Gọi MCP Tools tương ứng $\rightarrow$ Tổng hợp ngữ cảnh $\rightarrow$ Kiểm tra chống ảo giác và bắt buộc đính kèm **Cảnh báo an toàn** (Faithfulness & Safety Guardrails).
4. **Thiết lập Hạ tầng GitLab, Docker & AI Merge Request Reviewer:**
   * Viết `docker-compose.yml` tích hợp cả 4 containers: `frontend`, `backend-nestjs`, `ai-service`, và `postgres-pgvector`.
   * Thiết lập `.gitlab-ci.yml` tự động chạy Linter, Unit Test (`pytest` cho Python, `jest` cho NestJS) và tích hợp AI Agent tự động đọc `git diff` để bình luận review code trên từng Merge Request.
5. **Đóng góp Báo cáo:**
   * Viết phần *"Phương pháp, mô hình hoặc công nghệ AI"* và *"Cách thức tích hợp AI vào hệ thống"* trong **Sản phẩm 2**.

---

### 3.2. Thành viên 2 – Backend Developer (NestJS + TypeScript + Database)
Đảm nhận phần khung xương nghiệp vụ quản lý Kho tri thức (Knowledge Base) và cầu nối dữ liệu giữa người dùng với AI Service:

1. **Thiết kế Cơ sở dữ liệu & Khởi tạo dự án NestJS:**
   * Thiết kế ERD cho các bảng: `users`, `products` (mã model, tên thiết bị, danh mục), `knowledge_documents` (file User Manual, chính sách bảo hành, trạng thái vector hóa), `support_tickets` (phiếu yêu cầu bảo hành do AI/khách tạo), `chat_conversations`, `chat_messages`.
   * Cài đặt TypeORM hoặc Prisma kết nối PostgreSQL.
2. **Xây dựng Module Quản lý Kho Tri Thức & Xử lý Tài liệu (Ingestion Pipeline):**
   * Xây dựng API CRUD cho Danh mục sản phẩm và Chính sách bảo hành.
   * Xây dựng API Upload nhiều file tài liệu hướng dẫn sử dụng (`.pdf`, `.docx`). Sử dụng thư viện bóc tách văn bản kèm số trang (`pdf-parse`, `mammoth`) và đẩy sang `ai-service` (qua endpoint `/embedding` hoặc `/ingest`) theo cơ chế bất đồng bộ (non-blocking) để không làm treo trình duyệt của Admin.
3. **Tích hợp AI Service / MCP Client & Streaming:**
   * Xây dựng `AiIntegrationModule` trong NestJS gọi sang `ai-service` (sử dụng `HttpService` / Axios Stream hoặc `@modelcontextprotocol/sdk` bằng TypeScript).
   * Chuyển tiếp luồng **Server-Sent Events (`POST /chat/stream`)** từ FastAPI về React Frontend đồng thời lưu lịch sử hội thoại và nguồn trích dẫn vào Database sau khi luồng kết thúc (`event: done`).
4. **Bảo mật, Phân quyền & Kiểm soát Quy tắc Nghiệp vụ:**
   * Đảm bảo nguyên tắc phân tách trách nhiệm: *AI chỉ truy xuất tri thức và hướng dẫn kỹ thuật; Backend chịu trách nhiệm kiểm tra quyền Admin khi nạp tài liệu, xác thực dữ liệu tạo Ticket bảo hành và lọc thông tin nhạy cảm của khách hàng*.
5. **Đóng góp Báo cáo:**
   * Phối hợp cùng TV4 vẽ sơ đồ Kiến trúc hệ thống, Sơ đồ CSDL (ERD) và Sequence Diagram cho **Sản phẩm 2**.

---

### 3.3. Thành viên 3 – Frontend Developer (React + TypeScript + Tailwind CSS)
Đảm nhận phần giao diện trực quan (gồm Cổng Chat hỗ trợ khách hàng và Cổng Quản trị Kho tri thức) để trình diễn (Demo) thuyết phục hội đồng chấm bài:

1. **Xây dựng Bộ khung Giao diện (UI Layout & Design System):**
   * Khởi tạo dự án bằng Vite + React + TypeScript + Tailwind CSS.
   * Thiết kế giao diện chuẩn SaaS hiện đại với 2 phân khu: **Customer Support Portal** (Giao diện khách hàng tra cứu & chat) và **Admin Knowledge Base Dashboard** (Giao diện quản lý tài liệu & phiếu bảo hành).
2. **Tính năng Quản trị Kho Tri Thức & Phiếu Hỗ trợ (Admin View):**
   * Khu vực Kéo-Thả (Drag & Drop) cho phép tải lên hàng loạt file PDF User Manual và Chính sách bảo hành, gắn thẻ theo dòng sản phẩm (Model) kèm thanh trạng thái xử lý (Indexing Progress Bar).
   * Bảng quản lý danh sách **Phiếu yêu cầu bảo hành (Support Tickets)** được AI tự động tạo ra từ các cuộc hội thoại khi khách không tự sửa được lỗi.
3. **Tính năng Trợ lý Ảo CSKH Chuyên sâu (Streaming Chat Interface):**
   * Giao diện khung chat hỗ trợ nhận dữ liệu dạng streaming (`EventSource` / `fetch` readable stream), hiển thị hiệu ứng gõ chữ mượt mà theo từng token.
   * Cho phép khách hàng chọn nhanh dòng sản phẩm đang dùng (hoặc để AI tự nhận diện qua câu hỏi) và gợi ý các câu hỏi mã lỗi phổ biến (Quick Prompts như *"Lỗi E10 máy giặt"*, *"Chính sách đổi trả 30 ngày"*).
   * Hiển thị nổi bật hộp **Cảnh báo an toàn (Safety Callout)** và các **Thẻ trích dẫn nguồn (Citation Tags: Tên file Manual - Trang số X)** bên dưới câu trả lời; khi khách bấm vào thẻ trích dẫn, mở **Modal Bằng chứng** hiển thị đúng đoạn văn bản gốc trong cẩm nang kỹ thuật.
4. **Đóng góp Báo cáo:**
   * Chụp ảnh màn hình giao diện, chuẩn bị dữ liệu hiển thị đẹp mắt trên UI và viết phần *"Tổng quan các chức năng giao diện"* trong **Sản phẩm 2**.

---

### 3.4. Thành viên 4 – Business Analyst (BA), Product & Documentation Lead
Chịu trách nhiệm định hình bài toán nghiệp vụ, quản lý chất lượng nội dung báo cáo và kịch bản trình diễn:

1. **Chủ trì Sản phẩm 1 – Báo cáo phân tích sự cần thiết của hệ thống:**
   * Phân tích bối cảnh thực tiễn và nỗi đau (pain points) của khách hàng và bộ phận CSKH khi phải tra cứu hàng nghìn mã sản phẩm, đọc User Manual dài hàng trăm trang và xử lý các chính sách bảo hành phức tạp.
   * Xác định chân dung người dùng mục tiêu (Khách hàng cuối cần tự xử lý sự cố nhanh, Nhân viên trực tổng đài CSKH - L1 Support Agent, và Quản trị viên kho tri thức) cùng nhu cầu cụ thể.
   * Lập luận lý do cần xây dựng hệ thống và xác định mục tiêu, phạm vi MVP, kết quả kỳ vọng.
2. **Đặc tả Yêu cầu & Thiết kế Hệ thống cho Sản phẩm 2 – Báo cáo sản phẩm:**
   * Viết đặc tả chức năng (Functional Requirements) và phi chức năng (Non-functional Requirements) làm căn cứ cho 3 bạn Dev code.
   * Vẽ các sơ đồ Use Case, Activity Diagram (luồng nạp User Manual, luồng chẩn đoán mã lỗi kỹ thuật & cảnh báo an toàn qua RAG + MCP).
   * Biên tập tổng thể, chuẩn hóa văn phong, trích dẫn tài liệu tham khảo và định dạng (format) cho cả **Sản phẩm 1** và **Sản phẩm 2**.
3. **Kịch bản Trình diễn (Demo) & Hướng dẫn Sử dụng:**
   * Xây dựng kịch bản Demo theo câu chuyện thực tế (Storytelling: *Admin tải lên bộ User Manual máy giặt & Chính sách bảo hành -> Khách hàng vào hỏi lỗi E10 không xả nước -> AI tra cứu đúng model, hướng dẫn 3 bước vệ sinh lưới lọc & kiểm tra ống xả kèm cảnh báo rút nguồn điện và trích dẫn trang 24 của Manual -> Khách hỏi tiếp điều kiện bảo hành miễn phí và yêu cầu AI tạo phiếu gọi thợ*).
   * Viết tài liệu Hướng dẫn sử dụng (User Guide) kèm hình ảnh minh họa.

---

### 3.5. Thành viên 5 – QA Engineer, AI Evaluator & AI Usage Log Coordinator
Chịu trách nhiệm khảo sát giải pháp, kiểm thử định lượng chất lượng RAG và quản lý Nhật ký AI:

1. **Đồng phụ trách Sản phẩm 1 – Khảo sát giải pháp hiện có & Vai trò AI:**
   * Khảo sát, so sánh ưu/nhược điểm của các giải pháp hiện tại: Tìm kiếm thủ công bằng Ctrl+F trên PDF, trang FAQ tĩnh, Chatbot kịch bản (Rule-based/Decision Tree), và các nền tảng CSKH truyền thống (có nguồn dẫn chứng rõ ràng).
   * Phân tích sâu vai trò của AI (RAG) và cơ chế tích hợp MCP (giải thích vì sao AI không chỉ gắn vào mang tính hình thức mà giải quyết bài toán hiểu ngữ nghĩa mô tả triệu chứng lỗi của khách hàng và đối chiếu chính xác với tài liệu kỹ thuật).
2. **Xây dựng Bộ Dữ liệu Thực nghiệm (Dataset) & Đánh giá Hệ thống AI (Mục 6 – Sản phẩm 2):**
   * Thu thập và chuẩn hóa bộ dữ liệu thử nghiệm gồm $15 - 25$ tài liệu Hướng dẫn sử dụng (User Manual PDF/DOCX thực tế của máy giặt, điều hòa, nồi chiên, thiết bị mạng...) và $3 - 5$ văn bản Chính sách bảo hành – đổi trả.
   * Tạo **Bộ dữ liệu chuẩn (Ground Truth)**: Soạn $30 - 50$ câu hỏi truy vấn thực tế của khách hàng (bao gồm câu hỏi mã lỗi cụ thể như `E10`, câu hỏi mô tả hiện tượng như *"máy kêu to khi vắt"*, câu hỏi chính sách đổi trả và câu hỏi ngoài phạm vi tài liệu) kèm đáp án chuẩn và số trang trích dẫn.
   * Thực hiện đo lường và lập bảng thống kê cho **Báo cáo sản phẩm (Sản phẩm 2)**:
     * Độ chính xác tìm kiếm đúng tài liệu/đoạn hướng dẫn theo dòng máy (Retrieval Precision@$k$, Recall@$k$).
     * Tỷ lệ trả lời đúng quy trình kỹ thuật, có trích dẫn nguồn và đầy đủ cảnh báo an toàn, không bịa đặt thông tin bảo hành (Faithfulness / Zero-Hallucination rate).
     * Thời gian phản hồi trung bình (`latency_ms` lấy từ API `/chat` và `/embedding`).
     * Phân tích các trường hợp AI gặp hạn chế (ví dụ: sơ đồ mạch điện dạng hình ảnh phức tạp trong PDF, khách hàng mô tả sai tên model máy) để viết mục *"Hạn chế và hướng phát triển"*.
3. **Chủ trì Sản phẩm 3 – Nhật ký sử dụng AI (AI Usage Log):**
   * Thiết lập biểu mẫu thu thập log dùng chung cho cả 5 thành viên (trên Google Sheets / Notion hoặc file Markdown trong repo).
   * Đảm bảo mọi prompt quan trọng (từ lúc lên ý tưởng, thiết kế kiến trúc, sinh code NestJS/React/LangGraph, đến lúc tra cứu tài liệu viết báo cáo) đều được ghi nhận đầy đủ 10 trường thông tin theo yêu cầu Mục II.2.2.
   * Rà soát cột **"Cách kiểm chứng"** và **"Nội dung chỉnh sửa hoặc loại bỏ"** của cả nhóm để đảm bảo đạt điểm tối đa về tư duy phản biện khi sử dụng AI.

---

## 4. Quy Trình GitLab, Docker & Tích Hợp AI Hỗ Trợ Review Merge Request

Để việc phối hợp giữa 3 Developers (và 2 BA/QA nộp tài liệu Markdown vào thư mục `docs/`) diễn ra chuyên nghiệp, nhóm áp dụng quy trình GitFlow rút gọn trên **GitLab**:

### 4.1. Cấu trúc Monorepo trên GitLab
Khuyến nghị sử dụng cấu trúc **Monorepo** để dễ dàng chạy `docker-compose up` một lệnh duy nhất khi giảng viên chấm bài demo:
```
smart-cs-assistant/
├── ai-service/               # (TV1 phụ trách) Code FastAPI + LangGraph + MCP hiện tại
├── backend/                  # (TV2 phụ trách) Code NestJS + TypeScript + Prisma/TypeORM
├── frontend/                 # (TV3 phụ trách) Code React + TypeScript + Tailwind CSS
├── docs/                     # (TV4 & TV5 phụ trách) Báo cáo SP1, SP2, SP3 & Dataset Manuals
├── scripts/                  # Script chạy AI Review Merge Request trên GitLab CI
├── docker-compose.yml        # Khởi chạy toàn bộ hệ thống (Frontend, Backend, AI, Postgres)
└── .gitlab-ci.yml            # Cấu hình CI/CD tự động hóa
```

### 4.2. Quy trình CI/CD & Tự động hóa Review Merge Request bằng AI
Mỗi khi TV1, TV2, hoặc TV3 hoàn thành một tính năng trên nhánh `feat/...` và tạo **Merge Request (MR)** vào nhánh `develop`, GitLab CI/CD sẽ tự động kích hoạt 3 stages:

1. **Stage 1 – `lint & build-check`:**
   * Kiểm tra cú pháp Python (`ruff`/`flake8`) cho `ai-service` và kiểm tra kiểu dữ liệu TypeScript (`tsc --noEmit`, `eslint`) cho `backend` & `frontend`.
2. **Stage 2 – `automated-test`:**
   * Chạy `pytest` cho `ai-service` (như `test_chat.py`, `test_health.py` đã có sẵn) và Unit Test cho NestJS.
3. **Stage 3 – `ai-mr-review` (Điểm cộng kỹ thuật lớn đồng thời làm tư liệu cho Nhật ký AI):**
   * Một job trong `.gitlab-ci.yml` sẽ lấy nội dung thay đổi của Merge Request (`git diff origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME...HEAD`).
   * Gửi đoạn diff này tới LLM API (sử dụng Google Gemini API hoặc endpoint `shopaikey` / `opencode` mà nhóm đã cấu hình trong `.env.example`) với System Prompt đóng vai trò *Senior Code Reviewer* để kiểm tra: lỗi bảo mật, rò rỉ biến môi trường, vi phạm chuẩn SOLID/TypeScript, hoặc lỗi xử lý bất đồng bộ.
   * Bot tự động gọi **GitLab Notes API** để đăng nhận xét (Comment) trực tiếp vào Merge Request trước khi bạn (Team Lead) bấm Approve & Merge.
   * **Mẹo ăn điểm Bài tập lớn:** Toàn bộ các bình luận của AI Bot trên Merge Request và cách nhóm sửa code theo gợi ý của Bot chính là minh chứng sống động, thực tế nhất để đưa vào **Sản phẩm 3 – Nhật ký sử dụng AI (AI Usage Log)**!

---

## 5. Lộ Trình Thực Hiện Theo Giai Đoạn (Milestones)

| Giai đoạn | Mục tiêu trọng tâm | Đầu ra của nhóm Dev (TV1, TV2, TV3) | Đầu ra của nhóm Báo cáo & QA (TV4, TV5) |
| :--- | :--- | :--- | :--- |
| **Giai đoạn 1: Khởi động & Phân tích** *(Tuần 1)* | Chốt phạm vi MVP & Hoàn thành **Sản phẩm 1** | • TV1: Khởi tạo GitLab repo, Docker Compose, hoàn thiện cấu trúc `ai-service` & MCP schema cho CSKH.<br>• TV2: Khởi tạo NestJS, thiết kế DB Schema (Products, Manuals, Tickets).<br>• TV3: Khởi tạo React + Tailwind, dựng khung UI tĩnh. | • **Hoàn thành Sản phẩm 1** (Báo cáo phân tích sự cần thiết của hệ thống CSKH thông minh).<br>• Khởi tạo biểu mẫu dùng chung cho **Nhật ký AI (SP3)**. |
| **Giai đoạn 2: Phát triển Lõi & Tích hợp MCP/RAG** *(Tuần 2 - 3)* | Xây dựng luồng nạp User Manual, Chính sách & RAG Pipeline | • TV1: Hoàn thiện Chunking theo cấu trúc Manual/Mã lỗi, Embedding vào Vector DB, 4 MCP Tools (`search_user_manuals`, `lookup_error_code`, `check_warranty_policy`, `create_support_ticket`) & LangGraph.<br>• TV2: Hoàn thiện API Upload PDF/DOCX, lưu DB và gọi sang `ai-service`.<br>• TV3: Ghép API vào màn hình Admin quản lý Kho tri thức & Ticket. | • TV5: Thu thập xong $15-25$ file User Manual thực tế & $5$ văn bản Chính sách bảo hành để nạp vào hệ thống test.<br>• TV4: Vẽ xong các sơ đồ thiết kế (Use Case, ERD, Sequence, Architecture) cho **Sản phẩm 2**. |
| **Giai đoạn 3: Streaming Chatbot & Kiểm thử Đánh giá** *(Tuần 4)* | Hoàn thiện Chatbot CSKH & Đo lường hiệu năng AI | • TV1 & TV2: Kết nối thông suốt luồng SSE Streaming (`/chat/stream`) từ LangGraph qua NestJS tới Frontend.<br>• TV3: Hoàn thiện giao diện Chat hiển thị từng token, thẻ Cảnh báo an toàn và Modal xem trang tài liệu gốc. | • TV5: Chạy bộ $30-50$ câu hỏi kiểm thử (Ground Truth về mã lỗi E10, bảo hành...), thống kê Precision@$k$, Recall@$k$, độ trễ (`latency_ms`), phân tích lỗi ảo giác cho Mục 6 của **Sản phẩm 2**. |
| **Giai đoạn 4: Đóng gói, Demo & Nghiệm thu** *(Tuần 5)* | Hoàn tất mã nguồn, Video Demo, **Sản phẩm 2 & 3** | • Cả 3 Dev: Fix bug, tối ưu giao diện, kiểm tra lệnh `docker-compose up` chạy mượt trên máy sạch, viết `README.md` hướng dẫn cài đặt. | • TV4 & TV5: Hoàn thiện bản cuối **Sản phẩm 2** (Báo cáo sản phẩm), tổng hợp đầy đủ **Sản phẩm 3** (AI Usage Log của 5 người) và quay Video Demo. |

---

## 6. Giải Thích Kỹ Thuật: Tại Sao Nên Chọn TypeScript (NestJS + React) Cho Hệ Thống Chatbot RAG Hỗ Trợ Khách Hàng Cần Xử Lý I/O Lớn?

*(Phần giải thích chuyên sâu này có thể đưa trực tiếp vào mục **"Kiến trúc và thiết kế hệ thống"** trong **Sản phẩm 2 – Báo cáo sản phẩm** để bảo vệ quyết định chọn công nghệ trước giảng viên)*

Khi xây dựng một hệ thống **Customer Support & Smart Knowledge Base** tích hợp RAG và MCP Server cho sàn thương mại điện tử hoặc hãng thiết bị điện tử, đặc thù kỹ thuật của hệ thống khác biệt hoàn toàn với các ứng dụng CRUD truyền thống ở chỗ: **Thời gian xử lý mỗi tác vụ rất dài (Long-running tasks) và phụ thuộc nặng nề vào các thao tác Nhập/Xuất mạng (I/O-bound) thay vì tính toán CPU thuần túy tại tầng điều phối.** Cụ thể:
* Quá trình Quản trị viên tải lên hàng chục tệp PDF Hướng dẫn sử dụng (User Manual dài hàng trăm trang), đọc buffer, bóc tách văn bản, gửi sang dịch vụ Embedding, ghi vào Vector Database và PostgreSQL đều là các tác vụ **Network I/O** và **Disk I/O** cường độ cao.
* Một truy vấn báo hỏng thiết bị từ khách hàng trên khung chat phải trải qua nhiều bước tuần tự/song song: *Nhận request $\rightarrow$ Gọi MCP Server khám phá công cụ (`list_tools`) $\rightarrow$ Thực thi truy vấn Vector DB tìm mã lỗi E10 và kiểm tra điều khoản bảo hành (`call_tool`) $\rightarrow$ Chờ LLM sinh văn bản hướng dẫn từng bước và truyền từng token về trình duyệt qua giao thức Server-Sent Events (SSE)* với thời gian mở kết nối kéo dài từ $3$ đến $15$ giây.

Việc lựa chọn **TypeScript** xuyên suốt cho cả tầng **Backend (NestJS trên nền Node.js)** và **Frontend (React)** mang lại 4 lợi thế cốt lõi khi hệ thống mở rộng quy mô (phình to):

### 6.1. Kiến trúc Event-Driven, Non-Blocking I/O giúp chịu tải hàng nghìn khách hàng chờ LLM đồng thời
Trong các hệ thống truyền thống sử dụng mô hình *Thread-per-request* (mỗi request chiếm giữ và khóa cứng một luồng hệ điều hành trong suốt thời gian chờ phản hồi), nếu vào giờ cao điểm có $1.000$ khách hàng cùng lúc hỏi Chatbot về sự cố sản phẩm hoặc chính sách đổi trả và mỗi câu hỏi cần chờ LLM suy luận mất $10$ giây, hệ thống sẽ nhanh chóng cạn kiệt Thread Pool và rơi vào trạng thái nghẽn cổ chai (Bottleneck) dù CPU gần như không làm việc.

Ngược lại, **NestJS (chạy trên runtime Node.js/TypeScript)** vận hành dựa trên cơ chế **Single-threaded Event Loop kết hợp Non-blocking Asynchronous I/O (`async/await`, `Promise`, `Streams`)**:
* Khi NestJS gửi yêu cầu sang `ai-service` (Python FastAPI) hoặc truy vấn PostgreSQL, luồng chính (Event Loop) **không hề bị khóa (block)** để đứng đợi. Nó lập tức giải phóng để tiếp nhận các tin nhắn tiếp theo từ hàng nghìn khách hàng khác.
* Khi `ai-service` trả từng token hướng dẫn sửa chữa về qua luồng **SSE (Server-Sent Events)**, NestJS sử dụng cơ chế `Observable` (RxJS) và `ReadableStream` để đẩy (pipe) trực tiếp từng mảnh dữ liệu (chunk) từ AI Service thẳng xuống trình duyệt React với mức tiêu thụ bộ nhớ (RAM) cực thấp trên mỗi kết nối. Nhờ đó, khi hệ thống phình to với lượng lớn khách hàng chat hoặc Admin nạp tài liệu kỹ thuật đồng thời, tầng Backend vẫn duy trì độ phản hồi tức thì.

### 6.2. Đồng bộ hóa Type-Safety (An toàn kiểu dữ liệu) cho các JSON Schema phức tạp của MCP và RAG
Hệ thống RAG tích hợp **MCP (Model Context Protocol)** yêu cầu trao đổi các cấu trúc dữ liệu JSON lồng nhau rất phức tạp (như định nghĩa `inputSchema` của các tool `lookup_error_code`, `create_support_ticket`, cấu trúc mảng trích dẫn số trang tài liệu kỹ thuật, hay các gói tin sự kiện SSE `token` / `done` / `error`).
* Khi hệ thống phình to lên hàng chục API và nhiều MCP Tools, nếu sử dụng ngôn ngữ động (Dynamic Typing) ở tầng Backend/Frontend, lập trình viên rất dễ gặp lỗi `undefined is not an object` lúc hệ thống đang chạy (Runtime Error) do lệch tên trường dữ liệu giữa các tầng.
* **TypeScript** cung cấp hệ thống kiểm tra kiểu tĩnh (Static Type Checking) nghiêm ngặt ngay tại thời điểm biên dịch (Compile-time) và tích hợp tốt với các bộ kiểm tra dữ liệu như `class-validator` / `zod`. Nhóm có thể định nghĩa chung các `Interface` / `DTO` (Data Transfer Object) cho cả NestJS và React, đảm bảo mọi luồng dữ liệu I/O chảy từ AI Service $\rightarrow$ NestJS $\rightarrow$ Giao diện React đều khớp tuyệt đối, giúp phát hiện lỗi ngay trên GitLab CI/CD trước khi triển khai.

### 6.3. Kiến trúc Dependency Injection (DI) và Modular của NestJS đồng điệu hoàn hảo với FastAPI
Quan sát mã nguồn `ai-service` hiện tại của nhóm, bạn đã thiết kế tuân thủ chặt chẽ nguyên lý **SOLID** và **Dependency Injection** (`app/services/base.py` và `app/core/dependencies.py`).
* **NestJS (TypeScript)** cũng được xây dựng dựa trên đúng triết lý kiến trúc **Modular, Dependency Injection và Decorators** tương tự.
* Sự tương đồng về tư duy kiến trúc giữa **FastAPI (Python)** và **NestJS (TypeScript)** giúp hệ thống có tính mô-đun hóa cực cao. Khi hệ thống phình to (thêm hàng đợi BullMQ/Redis để xử lý hàng nghìn trang PDF User Manual dưới nền, kết nối thêm cổng chat Zalo/Facebook Webhook, hoặc mở rộng thêm nhiều MCP Servers tra cứu tồn kho linh kiện), các thành viên trong nhóm chỉ cần viết thêm các Module/Service độc lập và tiêm (inject) vào hệ thống mà không làm phá vỡ cấu trúc code cũ.

### 6.4. Tối ưu hóa hiệu suất phát triển của Đội ngũ (Developer Velocity)
Với quy mô nhóm chỉ có **3 Developers** (trong đó bạn phụ trách Python RAG/MCP, 2 bạn còn lại phụ trách Backend và Frontend), việc thống nhất sử dụng **TypeScript** cho cả **NestJS** và **React** giúp 2 thành viên Frontend và Backend có thể đọc hiểu code của nhau dễ dàng, dùng chung các công cụ kiểm tra chất lượng code (`ESLint`, `Prettier`) trong pipeline GitLab CI/CD, và hỗ trợ chéo cho nhau nhanh chóng khi khối lượng công việc tăng cao ở giai đoạn nước rút.