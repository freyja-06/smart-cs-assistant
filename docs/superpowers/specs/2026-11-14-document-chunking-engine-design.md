# Báo Cáo Nghiên Cứu và Thiết Kế Kiến Trúc Động Cơ Phân Mảnh Tài Liệu (Document Chunking Engine) Tối Ưu Cho Hệ Thống Smart CS Assistant

- **Tài liệu:** Thiết kế Kiến trúc Hệ thống Phân mảnh & Tiền xử lý Tài liệu
- **Ngày lập:** 14/11/2026
- **Trạng thái:** Approved Architecture Spec
- **Hệ thống:** Smart CS Assistant (Monorepo: `frontend/`, `backend/`, `ai-service/`)

---

## PART 1 – Executive Summary

### 1.1. Bối cảnh và Vấn đề Hiện tại

Hệ thống Smart CS Assistant là nền tảng trợ lý ảo hỗ trợ kỹ thuật và chăm sóc khách hàng chuyên biệt cho lĩnh vực thiết bị điện tử và gia dụng, bao gồm máy giặt LG, điều hòa Panasonic, nồi chiên không dầu Philips và thiết bị mạng ASUS. Hệ thống vận hành trên kiến trúc đa dịch vụ gồm NestJS Backend, FastAPI AI Service tích hợp LangGraph ReAct Agent cùng 4 MCP Tools, và cơ sở dữ liệu PostgreSQL 16 sử dụng đồng thời chỉ mục vector pgvector 768 chiều (HNSW) lẫn chỉ mục tìm kiếm toàn văn tsvector (GIN). Trong quá trình vận hành thực tế, nền tảng phải xử lý các tệp tài liệu PDF và DOCX có dung lượng tối đa 50MB thuộc nhiều thể loại phức tạp như hướng dẫn sử dụng (manual), chính sách bảo hành (warranty_policy), chính sách đổi trả, quy trình xử lý sự cố, bảng mã lỗi kỹ thuật và bảng thông số sản phẩm.

Trong kiến trúc hiện hành, quy trình tiếp nhận tài liệu (Document Ingestion) được thiết kế theo mô hình Chunk-First Persistence đặt tại tầng Backend NestJS và đang trong lộ trình tái cấu trúc chuyển dịch sang ai-service thông qua ổ cứng chia sẻ `/app/uploads`. Ở trạng thái hiện tại, hệ thống sử dụng thư viện `pdf-parse` (hoặc `pypdf`) cho tệp PDF và `mammoth` (hoặc `python-docx`) cho tệp DOCX để trích xuất văn bản thô, sau đó áp dụng thuật toán phân đoạn dựa trên từ khóa tiêu đề kết hợp cắt cửa sổ ký tự cố định (`MAX_CHUNK_CHARS = 1200`, `CHUNK_OVERLAP = 150`) trước khi lưu toàn bộ phân đoạn thô có `embedding = NULL` vào bảng `document_chunks`, cập nhật tiến độ đạt 20%, trả mã phản hồi HTTP 202 Accepted dưới 500ms và kích hoạt tiến trình nhúng vector theo từng lô 32 phân đoạn (mini-batch 32).

### 1.2. Những Điểm Yếu Cốt Lõi của Cơ Chế Chunking Hiện Có

Phân tích kỹ thuật chuyên sâu trên mã nguồn và cấu trúc dữ liệu thực tế cho thấy cơ chế phân mảnh hiện tại bộc lộ năm điểm nghẽn nghiêm trọng làm suy giảm trực tiếp độ chính xác truy xuất (Retrieval Accuracy) và khả năng bảo toàn ngữ cảnh (Context Preservation):

1. **Hiện tượng phá vỡ cấu trúc bảng biểu kỹ thuật và bảng mã lỗi (Table Flattening):** Xuất phát từ việc các thư viện trích xuất dòng văn bản tuần tự như `pdf-parse` hay `pypdf` không có khả năng nhận diện lưới tọa độ không gian hai chiều của bảng biểu. Khi gặp bảng mã lỗi ba cột (Mã lỗi | Nguyên nhân | Cách khắc phục) hoặc bảng thông số kỹ thuật nhiều cột, trình trích xuất làm phẳng các ô thành những dòng văn bản rời rạc hoặc ghép sai thứ tự dòng, khiến hàm hậu xử lý `extract_structured_error_guidance()` của công cụ MCP `lookup_error_code` không thể bóc tách chính xác nguyên nhân và các bước kiểm tra.
2. **Sự đứt gãy quan hệ logic trong các điều khoản chính sách đa điều kiện (Conditional & Exception Fragmentation):** Thuật toán cắt đoạn theo ngưỡng 1.200 ký tự với độ gối đầu 150 ký tự hoạt động dựa trên ranh giới dấu câu hoặc xuống dòng cơ học. Đối với các tài liệu chính sách bảo hành và đổi trả, một quy định thường bao gồm mệnh đề chính ở đầu đoạn và danh sách các điều kiện áp dụng hoặc ngoại lệ từ chối bảo hành (như lỗi do người sử dụng, ngấm nước, mua ngoài kênh chính thức) nằm ở các dòng kế tiếp. Khi cửa sổ 1.200 ký tự cắt ngang danh sách này, các phân đoạn con phía sau bị tách rời khỏi mệnh đề điều kiện gốc, dẫn đến nguy cơ mô hình ngôn ngữ lớn (LLM) đưa ra câu trả lời khẳng định vô điều kiện hoặc nhầm lẫn giữa các khái niệm gần nghĩa nhưng khác bản chất pháp lý như "Bảo hành" và "Đổi trả", "Đổi trả theo nhu cầu" và "Đổi trả do lỗi kỹ thuật".
3. **Mất mát cấu trúc phân cấp tài liệu DOCX và số trang trích dẫn:** Việc sử dụng `mammoth` hoặc chỉ đọc thuộc tính văn bản phẳng `p.text` qua `python-docx` làm mất hoàn toàn thông tin cấp độ tiêu đề (Heading 1, Heading 2, Heading 3), làm phẳng các bảng biểu DOCX và gán cứng `page_number = 1` cho toàn bộ tệp DOCX, gây sai lệch thông tin trên thẻ trích dẫn (Citation Card) của giao diện người dùng.
4. **Suy giảm mật độ ngữ nghĩa ở các phân đoạn giữa mục (Mid-Section Context Loss):** Khi một mục dài như hướng dẫn xử lý sự cố hoặc điều khoản loại trừ bảo hành kéo dài qua nhiều trang và bị chia thành nhiều phân đoạn, chỉ phân đoạn đầu tiên chứa dòng tiêu đề mục, trong khi các phân đoạn thứ hai, thứ ba và thứ tư hoàn toàn thiếu vắng từ khóa định danh thiết bị (`product_model`), loại chính sách và tên mục cha trong nội dung văn bản dùng để nhúng vector và lập chỉ mục từ khóa.
5. **Hạn chế của bộ phân tích từ vựng `simple` trong PostgreSQL Full-Text Search (FTS) đối với tiếng Việt và mã sản phẩm:** Trigger hiện tại `to_tsvector('simple', coalesce(NEW.content, ''))` không xử lý được truy vấn tiếng Việt không dấu và gặp lỗi phân tách token trên các mã model phức hợp có dấu gạch ngang hoặc gạch chéo như `CU/CS-XU9BKH-8`, `HD9252/90`, hay `TUF-AX4200`, làm giảm hiệu quả của nhánh tìm kiếm từ khóa trong thuật toán hợp nhất Reciprocal Rank Fusion (RRF).

### 1.3. Giải pháp Kiến trúc Được Lựa chọn và Lý do Kỹ thuật

Để giải quyết triệt để các điểm nghẽn trên mà không làm phình to chi phí gọi LLM hay độ trễ hệ thống, hệ thống thiết kế kiến trúc **Deterministic Structure-Aware Hierarchical (Parent-Child) Chunking kết hợp Rule-Based Contextual Header Injection và Hybrid Layout-Table Parsing**, được triển khai tập trung tại dịch vụ `ai-service` (Python) trên nền tảng lưu trữ Chunk-First Persistence.

Cơ sở lựa chọn kiến trúc này dựa trên bốn trụ cột kỹ thuật gắn kết chặt chẽ:
- **Trụ cột 1 (Page-Level Surgical Hybrid Parsing):** Sử dụng PyMuPDF (`fitz`) làm trình trích xuất tốc độ cao mặc định cho các trang văn bản PDF (nhận diện cấp độ tiêu đề qua kích thước và độ đậm phông chữ, đồng thời phát hiện bố cục đa cột), kết hợp kích hoạt có điều kiện `pdfplumber` chỉ trên những trang có cấu trúc bảng biểu để tái tạo bảng thành định dạng Markdown kèm cặp khóa-giá trị chuẩn xác. Đối với tệp DOCX, hệ thống duyệt trực tiếp cây cấu trúc XML của `python-docx` để đọc đồng thời Heading 1–3, danh sách đánh số, bảng biểu và dấu ngắt trang (`w:lastRenderedPageBreak`).
- **Trụ cột 2 (Structure-Aware Parent-Child & Atomic Block Protection):** Thực hiện phân tách tài liệu theo cây phân cấp tiêu đề thành các Parent Chunks (quy mô 650–850 tokens, chứa trọn vẹn toàn bộ điều khoản chính sách kèm điều kiện/ngoại lệ hoặc toàn bộ quy trình xử lý lỗi) và chia nhỏ thành các Child Chunks (quy mô 180–350 tokens) để lập chỉ mục tìm kiếm độ chính xác cao. Các đơn vị thông tin không thể tách rời như một hàng mã lỗi hoàn chỉnh hoặc một điều khoản kèm điều kiện "với điều kiện/ngoại trừ" được khóa thành các khối nguyên tử (Atomic Blocks) không bao giờ bị cắt ngang mà không cần tốn chi phí gọi LLM sinh Proposition cho toàn bộ văn bản.
- **Trụ cột 3 (Deterministic Contextual Chunk Headers):** Thay thế hoàn toàn việc gọi LLM cho từng phân đoạn bằng cơ chế tổng hợp tự động chuỗi đường dẫn cấu trúc (`[Thiết bị | Danh mục | Loại tài liệu | Tên file | Mục: Ch1 > Sec2 > Subsec3 | Trang]`) và gắn trực tiếp vào trường văn bản tìm kiếm của mọi Child Chunk trước khi đưa vào mô hình nhúng `vector(768)` và chỉ mục `tsvector`, trong khi vẫn giữ nguyên văn bản gốc (`content`) để hiển thị trích dẫn sạch sẽ.
- **Trụ cột 4 (Parent-Resolved RRF & Cross-Encoder Reranking):** Nâng cấp PostgreSQL FTS với extension `unaccent` cùng bộ chuẩn hóa mã kỹ thuật, thực hiện tìm kiếm Hybrid RRF trên các Child Chunks, khử trùng lặp theo `parent_chunk_id`, xếp hạng lại Top-30 ứng viên bằng mô hình Cross-Encoder đa ngôn ngữ `BAAI/bge-reranker-v2-m3`, và lắp ghép ngữ cảnh từ Parent Chunk để cung cấp đầy đủ điều kiện cũng như ngoại lệ cho LLM sinh câu trả lời.

### 1.4. Kết quả Kỳ vọng

Thiết kế kiến trúc này giữ nguyên 100% tính tương thích ngược với cơ chế Chunk-First Persistence (HTTP 202 Accepted < 500ms), lô nhúng 32 phân đoạn, không gian vector 768 chiều, luồng tiến trình SSE và 4 MCP Tools hiện có của hệ thống. 

Về mặt chất lượng truy xuất, sự kết hợp giữa Contextualized Child Indexing, Hybrid FTS + Vector Search và Cross-Encoder Reranking được kỳ vọng giúp giảm từ 45% đến 65% tỷ lệ truy xuất thất bại, tương đồng với mức giảm 49%–67% đã được kiểm chứng trong nghiên cứu Contextual Retrieval của Anthropic trên tập dữ liệu doanh nghiệp, đồng thời duy trì thời gian xử lý nạp tài liệu PDF 50 trang dưới 3 giây cho khâu Parsing/Chunking và giữ độ trễ truy vấn tổng thể ở mức tối ưu cho môi trường Production.

---

## PART 2 – Technical Research

### 2.1. Nghiên cứu Chuyên sâu các Phương pháp Chunking (TASK 1)

Chất lượng của một hệ thống RAG phụ thuộc trực tiếp vào cách thức văn bản nguồn được phân rã thành các đơn vị lưu trữ và tìm kiếm trong không gian vector cũng như chỉ mục từ khóa. Việc phân tích bản chất toán học, cơ chế vận hành và các đánh đổi kỹ thuật của sáu nhóm phương pháp phân mảnh tài liệu trong bối cảnh dữ liệu thực tế của Smart CS Assistant là cơ sở bắt buộc để xác lập kiến trúc tối ưu.

#### A. Fixed-size Chunking (Phân mảnh kích thước cố định)
Fixed-size Chunking hoạt động bằng cách chia văn bản đầu vào thành các đoạn có độ dài bằng nhau dựa trên số lượng ký tự (Character-based) hoặc số lượng mã thông báo (Token-based, sử dụng các bộ tách từ như tiktoken hoặc HuggingFace Tokenizer), kết hợp với một cửa sổ trượt chồng lấp (Chunk Overlap) từ 10% đến 20% độ dài đoạn nhằm giảm thiểu hiện tượng mất thông tin ngay tại đường biên cắt. 

Ưu điểm duy nhất của phương pháp này là độ phức tạp tính toán cực thấp $O(N)$, thời gian thực thi dưới 5ms cho mỗi tài liệu và không phụ thuộc vào cấu trúc định dạng đầu vào. Tuy nhiên, nhược điểm chí mạng của nó là sự mù quáng hoàn toàn về mặt cấu trúc và ngữ nghĩa, dẫn đến việc cắt ngang câu văn, cắt đôi bảng thông số và xé lẻ các điều khoản logic. Kết quả thực nghiệm trên báo cáo có bảng biểu cho thấy phân mảnh cố định ở ngưỡng 256 tokens cắt ngang 454 trên tổng số 1.123 hàng bảng (hơn 40% số hàng bị hỏng cấu trúc), và ngay cả khi nâng ngưỡng lên 512 tokens vẫn có 195 hàng bảng bị cắt đôi tại ranh giới token.

Khi áp dụng cho tài liệu kỹ thuật gia dụng của Smart CS Assistant, Fixed-size Chunking gây ra hai hiện tượng suy giảm chất lượng song song là Context Fragmentation (cắt rời mã lỗi IE ở cuối phân đoạn thứ nhất khỏi các bước khắc phục ở đầu phân đoạn thứ hai) và Semantic Dilution (gộp phần cuối của mục "Hướng dẫn vệ sinh lồng giặt" với phần đầu của mục "Chính sách bảo hành" vào chung một vector 768 chiều). Sự pha trộn này làm vector biểu diễn bị trôi về điểm trung bình giữa hai chủ đề độc lập, kéo giảm điểm tương đồng Cosine cho cả hai truy vấn và khiến phương pháp này hoàn toàn không phù hợp làm chiến lược chính cho hệ thống.

#### B. Structure-aware Chunking (Phân mảnh nhận thức cấu trúc)
Thay vì coi văn bản là chuỗi ký tự phẳng, Structure-aware Chunking phân tích tài liệu thành một cây cấu trúc phân cấp (Document Object Model / AST) dựa trên các dấu hiệu hình thức và bố cục như cấp độ tiêu đề (Heading 1 $\rightarrow$ Heading 2 $\rightarrow$ Heading 3), đoạn văn (paragraph), khối danh sách đánh số hoặc bullet points (1., 2., •, -), khối cảnh báo (CẢNH BÁO, LƯU Ý), và khung bảng biểu. Ranh giới ngắt phân đoạn chỉ được phép đặt tại các điểm chuyển giao cấu trúc tự nhiên, trong đó mỗi nút lá luôn kế thừa đường dẫn tổ tiên (breadcrumb path) của các tiêu đề chứa nó. Đặc biệt, khi một bảng biểu dài bị chia thành nhiều phân đoạn do vượt quá giới hạn token, dòng tiêu đề cột (Table Header Row) được tự động lặp lại ở đầu mỗi phân đoạn con để duy trì trọn vẹn ngữ nghĩa của từng cột dữ liệu.

Xét ví dụ thực tế trong tệp hướng dẫn sử dụng máy giặt LG T2310VBTN, mục "4. Khắc phục sự cố -> 4.2. Mã lỗi hiển thị trên màn hình -> Lỗi IE (Không cấp nước)" bao gồm phần mô tả nguyên nhân, danh sách 4 bước kiểm tra vòi nước/lưới lọc và hộp cảnh báo "CẢNH BÁO: Ngắt nguồn điện trước khi tháo van cấp nước". Structure-aware Chunking nhận diện toàn bộ khối này thuộc cùng một nút cấu trúc con và giữ nguyên vẹn chúng trong một đơn vị ngữ cảnh, tuyệt đối không tách hộp CẢNH BÁO thành một mục mới. Với chi phí tính toán rất thấp (chạy hoàn toàn bằng thuật toán duyệt cây và biểu thức chính quy trên CPU trong khoảng 20–80ms) và khả năng tương thích hoàn hảo với cả PDF/DOCX lẫn Hybrid Search, đây là nền tảng bắt buộc cho Smart CS Assistant. Hạn chế duy nhất của phương pháp này là kích thước các mục trong tài liệu thực tế biến động rất lớn (có mục chỉ dài 50 từ nhưng có mục dài tới hàng ngàn từ), đòi hỏi phải kết hợp thêm cơ chế chia nhỏ có kiểm soát ở tầng dưới.

#### C. Recursive Character / Token Chunking (Phân mảnh đệ quy)
Recursive Character / Token Chunking duy trì một danh sách các ký tự phân tách theo thứ tự ưu tiên giảm dần về mặt ngữ nghĩa, đi từ ngắt mục lớn (`\n\n\n`), ngắt đoạn văn (`\n\n`), ngắt dòng đơn (`\n`), dấu kết thúc câu (`. `, `! `, `? `), cho tới khoảng trắng (` `). Nếu một khối văn bản vượt quá ngưỡng kích thước mục tiêu (chunk_size), thuật toán sẽ đệ quy tìm điểm cắt tại ký tự phân tách cấp cao nhất có thể để giữ các câu và đoạn văn nguyên vẹn nhất trước khi xét đến giới hạn token. 

Phương pháp này có tốc độ thực thi cực nhanh ($O(N)$) và đảm bảo mọi phân đoạn đầu ra luôn tuân thủ nghiêm ngặt ngân sách token của mô hình nhúng mà hiếm khi cắt ngang giữa từ hay giữa câu. Tuy nhiên, bản thân thuật toán đệ quy không tự hiểu được ngữ nghĩa tiêu đề hay ranh giới bảng nếu không được cung cấp bộ ký tự phân tách chuyên biệt. Trong kiến trúc của Smart CS Assistant, Recursive Token/Character Chunking được nâng cấp với các biểu thức chính quy bảo vệ ranh giới mã lỗi và điều khoản để đóng vai trò bộ chia phụ (Sub-splitter) và cơ chế Fallback khi một mục trong Structure-aware Chunking vượt quá giới hạn token cho phép.

#### D. Semantic Chunking (Phân mảnh theo khoảng cách ngữ nghĩa)
Được đề xuất bởi Greg Kamradt, Semantic Chunking chia văn bản thành các câu đơn lẻ $s_1, s_2, \dots, s_n$, sau đó tạo một cửa sổ trượt (Sliding Window Buffer, thường với buffer_size = 1 để gộp $[s_{i-1}, s_i, s_{i+1}]$) nhằm làm mượt ngữ cảnh cục bộ. Hệ thống gọi mô hình Embedding để tính vector cho từng nhóm câu và đo khoảng cách ngữ nghĩa giữa hai nhóm liên tiếp thông qua công thức $d_i = 1 - \text{CosineSimilarity}(\mathbf{v}_i, \mathbf{v}_{i+1})$. Điểm ngắt (Breakpoint) được thiết lập tại những vị trí có $d_i$ vượt qua ngưỡng thống kê được tính theo một trong ba phương pháp: Percentile (ví dụ phân vị thứ 90), Standard Deviation ($\mu + X \cdot \sigma$), hoặc Interquartile Range — IQR ($Q_3 + X \cdot \text{IQR}$).

Khi áp dụng vào văn bản kỹ thuật tiếng Việt của Smart CS Assistant, Semantic Chunking bộc lộ ba điểm yếu nghiêm trọng:
1. Các tài liệu hướng dẫn sử dụng và thông số kỹ thuật chứa dày đặc các từ viết tắt, số thứ tự và ký hiệu kỹ thuật có dấu chấm như Tp.HCM, v.v., 1.5 kW, Model No. T2310VBTN, hay 0.03 - 0.8 MPa; bộ tách câu thông thường rất dễ nhận diện nhầm các ký hiệu này thành điểm kết thúc câu, tạo ra các mảnh câu vụn vặt làm nhiễu vector khoảng cách.
2. Phương pháp này thường xuyên tạo ra các điểm ngắt giả (False Semantic Breakpoints) trên quy trình kỹ thuật nhưng lại bỏ sót điểm ngắt trên văn bản chính sách (Smooth Transitions). Cụ thể, trong một quy trình khắc phục lỗi gồm ba bước liên tiếp—Bước 1 nói về "Kiểm tra nguồn điện phích cắm", Bước 2 nói về "Kiểm tra khóa van nước áp lực", Bước 3 nói về "Làm sạch lưới lọc cặn bằng bàn chải"—khoảng cách ngữ nghĩa trong không gian vector giữa "phích cắm điện" và "bàn chải lưới lọc nước" là rất lớn, khiến thuật toán cắt rời các bước trong cùng một quy trình xử lý lỗi ra thành nhiều phân đoạn độc lập. Ngược lại, trong văn bản chính sách bảo hành viết liền mạch với cùng một trường từ vựng pháp lý, khoảng cách cosine giữa mục "Điều kiện bảo hành miễn phí" và "Trường hợp sửa chữa tính phí" lại rất nhỏ, khiến thuật toán gộp cả hai vào chung một phân đoạn.
3. Một tài liệu hướng dẫn sử dụng 50 trang chứa khoảng 1.500 đến 2.000 câu; việc phải tính toán embedding cho 2.000 cửa sổ câu trước khi biết cách chia phân đoạn làm tăng gấp 5–8 lần số lượt gọi mô hình Embedding trong pha nạp tài liệu, gây độ trễ từ 3 đến 15 giây cho mỗi tệp mà chất lượng phân ranh giới trên tài liệu có cấu trúc lại kém hơn hẳn so với việc đọc trực tiếp các thẻ tiêu đề và danh sách đánh số.

#### E. Proposition Chunking (Phân mảnh mệnh đề nguyên tử — Dense-X Retrieval)
Dựa trên công trình Dense X Retrieval, Proposition Chunking sử dụng một mô hình ngôn ngữ lớn (LLM) với cấu trúc đầu ra định sẵn (Structured Outputs / Pydantic Schema) để phân rã đoạn văn bản phức hợp thành danh sách các mệnh đề đơn tố (Propositions) thỏa mãn ba tính chất: Atomic (chỉ chứa một sự kiện hoặc quy tắc duy nhất), De-contextualized (khử toàn bộ đại từ nhân xưng và từ chỉ định như "nó", "thiết bị này", "trường hợp trên" bằng tên thực thể cụ thể), và Self-contained (câu khẳng định hoàn chỉnh có thể kiểm chứng độc lập). Mặc dù phương pháp này làm tăng độ chính xác tìm kiếm đối với các câu hỏi tra cứu sự kiện đơn lẻ (nhờ loại bỏ nhiễu thông tin phụ), nó lại mang đến rủi ro cực lớn làm mất ngữ cảnh và đứt gãy điều kiện logic khi áp dụng cho các điều khoản chính sách chăm sóc khách hàng.

Xét câu quy định thực tế trong tài liệu chính sách của LG Việt Nam: "Đối với sản phẩm bị lỗi do nhà sản xuất, khách hàng được đổi sản phẩm cùng loại trong vòng 15 ngày kể từ ngày nhận hàng, với điều kiện lỗi được kỹ thuật viên hoặc đại diện ủy quyền của LG Việt Nam xác nhận.". Nếu một LLM Extractor tuân thủ nghiêm ngặt quy tắc "mỗi proposition chỉ chứa duy nhất một dữ kiện đơn tố", nó sẽ tách câu trên thành ba mệnh đề độc lập: (1) "Khách hàng mua sản phẩm LG được đổi sản phẩm cùng loại trong vòng 15 ngày kể từ ngày nhận hàng"; (2) "Chính sách đổi sản phẩm LG áp dụng cho sản phẩm bị lỗi do nhà sản xuất"; và (3) "Lỗi sản phẩm LG phải được kỹ thuật viên hoặc đại diện ủy quyền của LG Việt Nam xác nhận". Khi khách hàng hỏi "Tôi mới mua máy giặt 10 ngày nhưng không thích màu sắc thì có được đổi máy mới trong 15 ngày không?", nếu hệ thống truy xuất trực tiếp mệnh đề thứ nhất—vốn đã bị biến đổi từ một mệnh đề có điều kiện thành một khẳng định vô điều kiện—LLM sẽ đưa ra câu trả lời sai lệch nghiêm trọng. Hơn nữa, việc gọi LLM cho hàng ngàn đoạn văn trong tệp 50MB làm thời gian nạp tài liệu kéo dài từ vài giây lên tới hàng chục phút và tiêu tốn chi phí token API khổng lồ. Do đó, thay vì gọi LLM sinh Proposition trên toàn bộ văn bản, nguyên lý "Atomic & Self-contained Fact" chỉ nên được hiện thực hóa bằng thuật toán quy tắc (Rule-based Table/Clause Serialization) để chuyển đổi từng hàng của bảng thông số kỹ thuật hoặc bảng mã lỗi thành một mệnh đề tự hoàn chỉnh ngữ nghĩa có gắn tên model và tên thuộc tính với chi phí bằng 0 và độ trễ dưới 1ms.

#### F. Contextual Chunking (Contextual Chunk Headers, Contextual Retrieval & Parent-Child Chunking)
Contextual Chunking giải quyết trực diện bài toán mất ngữ cảnh toàn cục của phân đoạn thông qua hai kỹ thuật bổ trợ lẫn nhau là Contextual Chunk Headers (được Anthropic công bố dưới tên gọi Contextual Retrieval vào tháng 9/2024) và Parent-Child / Hierarchical Chunking. Kỹ thuật Contextual Chunk Headers gắn một phần đầu đề (Header/Prefix) định vị vị trí và chủ thể của phân đoạn trong toàn bộ tài liệu trực tiếp vào đầu phân đoạn trước khi tiến hành tạo Vector Embedding và lập chỉ mục từ khóa BM25/FTS. Kết quả thực nghiệm của Anthropic chứng minh rằng việc bổ sung Contextual Embeddings giúp giảm 35% tỷ lệ thất bại truy xuất ở Top-20 (từ 5,7% xuống 3,7%); khi kết hợp thêm Contextual BM25, tỷ lệ thất bại giảm 49% (xuống 2,9%); và khi xếp chồng thêm bộ Cross-Encoder Reranker, tỷ lệ lỗi giảm tới 67% (chỉ còn 1,9%).

Trong khi Anthropic sử dụng mô hình Claude 3 Haiku kèm cơ chế Prompt Caching (với chi phí khoảng $1,02 cho mỗi triệu token tài liệu) để sinh đoạn văn giải thích 50–100 tokens cho từng phân đoạn, miền dữ liệu của Smart CS Assistant có một lợi thế đặc biệt: hệ thống đã biết chính xác `product_model`, `category`, `doc_type` ngay từ biểu mẫu tải lên của Admin và trích xuất được cây tiêu đề phân cấp Chapter > Section > Subsection từ trình phân tích cấu trúc tài liệu. Nhờ đó, hệ thống có thể tổng hợp Deterministic Contextual Header bằng quy tắc tất định (Rule-based, tương tự phương thức `contextualize()` của HybridChunker trong thư viện Docling), cung cấp chính xác 100% các thực thể định danh mà hoàn toàn không tốn chi phí gọi LLM, không phát sinh độ trễ mạng và loại bỏ triệt để nguy cơ LLM tự suy diễn sai ngữ cảnh (Contextual Hallucination). Khi kết hợp cơ chế này với Parent-Child Chunking—tách biệt đơn vị tìm kiếm (Child Chunk kích thước nhỏ, tập trung ngữ nghĩa để tối ưu hóa độ tương đồng vector và độ nhạy từ khóa) khỏi đơn vị ngữ cảnh trả về cho LLM (Parent Chunk kích thước lớn chứa trọn vẹn cả mục hoặc điều khoản kèm các điều kiện và ngoại lệ)—hệ thống đạt được đồng thời cả độ chính xác truy xuất chi tiết lẫn tính toàn vẹn ngữ cảnh logic.

#### Bảng Tổng Hợp So Sánh 6 Phương Pháp Chunking trên 10 Tiêu Chí Kỹ Thuật

| Tiêu chí đánh giá | A. Fixed-size Chunking | B. Structure-aware Chunking | C. Recursive Character / Token | D. Semantic Chunking | E. Proposition Chunking (LLM) | F. Contextual + Parent-Child Chunking |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Nguyên lý cốt lõi** | Cắt cơ học theo số ký tự/token cố định kèm vùng gối đầu (overlap). | Phân tách theo cây cấu trúc tài liệu (Heading, mục, bảng, danh sách). | Đệ quy tìm điểm ngắt tự nhiên (`\n\n`, `\n`, `. `, ` `) trong ngưỡng độ dài. | Tính khoảng cách Cosine giữa các cửa sổ câu liên tiếp, ngắt khi vượt ngưỡng. | Dùng LLM phân rã văn bản thành các mệnh đề đơn tố đã khử đại từ. | Nhúng Child Chunk có gắn Header ngữ cảnh; truy xuất mở rộng về Parent Chunk. |
| **2. Độ phức tạp triển khai** | Rất thấp (1/5). | Trung bình – Cao (3/5) — phụ thuộc chất lượng Parser. | Thấp (2/5) — dễ cấu hình danh sách phân tách. | Trung bình (3/5) — cần bộ tách câu chuẩn và mô hình nhúng. | Cao (4/5) — cần quản lý Prompt, JSON Schema và xử lý lỗi LLM. | Trung bình – Cao (4/5) — cần quản lý khóa ngoại Parent-Child và Header. |
| **3. Chi phí tính toán (Ingestion)** | Gần như bằng 0 (chỉ dùng CPU cắt chuỗi). | Rất thấp (CPU regex & duyệt DOM). | Rất thấp (CPU string scanning). | Cao (phải chạy Embedding cho toàn bộ các câu trong tài liệu). | Rất cao (gọi LLM API cho mọi đoạn văn + nhân bản số lượng vector). | Rất thấp nếu sinh Header bằng Rule-based; Cao nếu gọi LLM (cần Prompt Cache). |
| **4. Độ trễ Ingestion (File 50 trang)** | $< 10\text{ ms}$. | $20 - 80\text{ ms}$. | $10 - 30\text{ ms}$. | $3.000 - 15.000\text{ ms}$. | $30.000 - 180.000\text{ ms}$. | $30 - 100\text{ ms}$ (Rule-based Header). |
| **5. Tác động tới Retrieval Precision** | Thấp (nhiễu ngữ nghĩa do trộn nhiều chủ đề). | Khá (tốt ở các mục ngắn, giảm ở các mục quá dài). | Trung bình (giữ câu nguyên vẹn nhưng thiếu ngữ cảnh mục). | Khá trên văn xuôi; dễ ngắt sai trên quy trình kỹ thuật. | Rất cao cho truy vấn sự kiện đơn lẻ; nguy hiểm cho điều khoản có điều kiện. | Rất cao (Child Chunk tập trung ngữ nghĩa + Header định danh chính xác). |
| **6. Tác động tới Retrieval Recall** | Thấp (mất thông tin tại biên cắt và bảng biểu). | Cao (bảo toàn trọn vẹn nội dung theo mục). | Trung bình. | Trung bình (phụ thuộc vào ngưỡng Percentile/IQR). | Cao nhưng dễ làm lụt Top-K bởi các mệnh đề con cùng một đoạn. | Rất cao (nhờ kết hợp từ khóa Header trong cả Vector và BM25/FTS). |
| **7. Bảo toàn điều kiện & ngoại lệ** | Rất kém (thường xuyên cắt rời điều kiện khỏi kết luận). | Tốt (nếu toàn bộ điều khoản nằm trong cùng một mục nhỏ). | Kém khi điều khoản dài vượt ngưỡng cửa sổ cắt. | Kém (dễ tách phần ngoại lệ thành chunk riêng do khác biệt từ vựng). | Nguy cơ cao biến mệnh đề có điều kiện thành khẳng định độc lập. | Xuất sắc (nhờ trả về toàn bộ Parent Chunk chứa đầy đủ điều kiện/ngoại lệ). |
| **8. Tương thích với PDF / DOCX** | Tương thích mọi định dạng phẳng nhưng phá hỏng bảng biểu. | Phụ thuộc chặt chẽ vào khả năng nhận diện Heading/Table của Parser. | Tương thích tốt như lớp chia phụ sau khi đã trích xuất văn bản. | Nhạy cảm với lỗi xuống dòng và dấu chấm câu khi trích xuất PDF. | Chịu được văn bản thô nhưng chi phí quá lớn cho tài liệu 50MB. | Tương thích tối ưu khi kết hợp với trình phân tích cấu trúc tài liệu. |
| **9. Tương thích với Hybrid Search (RRF)** | Kém (thiếu từ khóa chủ thể ở các đoạn giữa). | Tốt. | Trung bình. | Trung bình (không bổ sung từ khóa định danh cho FTS). | Tốt (nhờ đã thay thế đại từ bằng tên thực thể). | Tối ưu nhất (Header bơm từ khóa model/mục trực tiếp vào cả tsvector và pgvector). |
| **10. Độ phù hợp với Smart CS Assistant** | Không phù hợp làm phương pháp chính. | Bắt buộc làm tầng phân rã cấu trúc nền tảng (Tier 1). | Phù hợp làm bộ chia phụ có ràng buộc (Tier 2 Fallback). | Không khuyến nghị cho luồng chính do độ trễ cao và lỗi ngắt bước quy trình. | Chỉ áp dụng cục bộ (Rule-based) cho hàng bảng thông số/mã lỗi. | Kiến trúc cốt lõi khuyến nghị cho toàn hệ thống. |

---

### 2.2. Nghiên cứu Kỹ thuật Document Parsing (TASK 2)

Một động cơ Chunking thông minh không thể bù đắp được dữ liệu đầu vào đã bị làm hỏng ở bước Parsing, bởi sai số từ giai đoạn phát hiện bảng biểu (Table Detection) và nhận diện cấu trúc bảng (Table Structure Recognition) sẽ lan truyền trực tiếp xuống toàn bộ chuỗi xử lý phía sau. Đặc biệt với các tài liệu PDF và DOCX của Smart CS Assistant, trình phân tích tài liệu phải giải quyết đồng thời bài toán trích xuất chính xác tiếng Việt có dấu (Unicode NFC), bảo toàn số trang (`page_number`), nhận diện phân cấp tiêu đề và tái tạo bảng thông số cũng như bảng mã lỗi.

#### So sánh Toàn diện các Thư viện và Giải pháp Parsing PDF / DOCX

| Tiêu chí phân tích | pdf-parse (Node.js) / pypdf (Python) | PyMuPDF (fitz / pymupdf4llm) | pdfplumber (Python) | Docling (IBM Research) | Unstructured (hi_res / fast) | mammoth (Node.js / Python) | python-docx (Python) |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Text Extraction (Độ chính xác văn bản)** | Khá cho văn bản 1 cột đơn giản; dễ dính chữ hoặc sai thứ tự đọc trên bố cục phức tạp. | Rất cao; trích xuất chính xác tọa độ, phông chữ, kích thước chữ và tự động sắp xếp thứ tự đọc. | Rất cao; cung cấp tọa độ chính xác tới từng ký tự (char bbox) và đường kẻ vector. | Xuất sắc (100% text fidelity) nhờ mô hình phân tích bố cục DocLayNet. | Cao ở chế độ hi_res, nhưng chế độ fast dễ gộp từ và lỗi ngắt dòng trên văn bản nhiều cột. | Cao đối với nội dung văn bản thuần trong DOCX. | Xuất sắc (100%) đối với mọi phần tử văn bản, đoạn văn và bảng biểu trong DOCX. |
| **2. Page Number (Giữ chính xác số trang)** | Giữ được số trang PDF thông qua vòng lặp từng trang. | Chính xác tuyệt đối theo chỉ mục trang PDF (`page.number + 1`). | Chính xác tuyệt đối theo từng đối tượng `pdf.pages`. | Giữ chính xác `page_no` trong ProvenanceItem của DoclingDocument (nhưng mất nếu chỉ xuất chuỗi Markdown phẳng). | Giữ được `page_number` trong metadata của từng Element. | Kém: Trích xuất toàn bộ DOCX thành một chuỗi phẳng, mất ranh giới trang. | Hỗ trợ đọc thẻ ngắt trang cứng `<w:br w:type="page"/>` và `<w:lastRenderedPageBreak/>` trong XML để tính số trang. |
| **3. Heading Detection (Nhận diện tiêu đề & cấp)** | Không hỗ trợ metadata phông chữ; chỉ có thể đoán qua Regex văn bản thô. | Rất tốt: Đọc trực tiếp `font_size`, flags (in đậm) từ `page.get_text("dict")` hoặc xuất `#`, `##`, `###` qua pymupdf4llm. | Hỗ trợ tốt nếu lập trình luật kiểm tra chiều cao ký tự (size, fontname), không tự sinh Markdown mặc định. | Rất tốt: Nhận diện SectionHeaderItem kèm level thông qua mô hình AI và cấu trúc tài liệu. | Khá, nhưng đôi khi phân loại nhầm giữa đoạn văn ngắn và tiêu đề phụ. | Chuyển được Heading 1–6 sang thẻ HTML `<h1>`–`<h6>` nếu gọi `convertToHtml()`, nhưng mất hoàn toàn nếu gọi `extractRawText()`. | Xuất sắc: Truy cập trực tiếp `paragraph.style.name` (Heading 1–6) VÀ thuộc tính `run.bold`, `run.font.size` cho tiêu đề giả lập. |
| **4. Table Extraction (Trích xuất bảng biểu)** | Rất kém: Làm phẳng toàn bộ bảng thành các dòng văn bản rời rạc, mất liên kết hàng-cột. | Khá với bảng có đường kẻ rõ ràng (`page.find_tables()`), hạn chế với bảng không đường viền. | Rất mạnh cho PDF kỹ thuật: Khôi phục chính xác lưới hàng-cột từ tọa độ đường kẻ và căn lề từ ngữ; có công cụ gỡ lỗi trực quan. | Xuất sắc (97,9% độ chính xác ô bảng) nhờ mô hình học sâu TableFormer xử lý tốt cả ô gộp (merged cells). | Kém trên bảng phức tạp: nghiên cứu thực nghiệm cho thấy lỗi lệch cột hệ thống (0% đặt đúng vị trí cột tổng). | Làm phẳng bảng nếu dùng chế độ văn bản thô; chuyển sang `<table>` nếu dùng HTML. | Xuất sắc: Duyệt trực tiếp cấu trúc `doc.tables` $\rightarrow$ `rows` $\rightarrow$ `cells` theo đúng thứ tự xuất hiện trong tài liệu. |
| **5. List Extraction (Giữ danh sách & thứ tự)** | Giữ được ký tự đầu dòng nếu có trong text layer nhưng dễ gãy dòng. | Giữ tốt danh sách đánh số và bullet points. | Giữ tốt thứ tự dòng dựa trên tọa độ Y (top). | Nhận diện tường minh ListItem và ListGroup (enumerated: bool). | Nhận diện phần tử ListItem nhưng đôi khi tách rời từng dòng bullet thành phần tử độc lập. | Giữ được danh sách nếu xuất HTML (`<ul>`/`<ol>`). | Đọc chính xác cả kiểu List Bullet/List Number lẫn cấu trúc đánh số tự động `w:numPr` trong XML. |
| **6. Layout Preservation (Bảo toàn cấu trúc đa cột)** | Kém: Đọc ngang qua 2 cột trên cùng một dòng hoặc trộn lẫn nội dung cột. | Tốt: Sắp xếp theo từng khối (blocks) từ trên xuống dưới, trái sang phải. | Cho phép cắt vùng (crop bounding box) để xử lý từng cột độc lập một cách chính xác. | Rất tốt: Tự động giải quyết thứ tự đọc (Reading Order) trên các trang đa cột phức tạp. | Chế độ fast thất bại trên văn bản đa cột; chế độ hi_res xử lý được nhưng cực chậm. | Không áp dụng (DOCX lưu theo luồng XML tuần tự). | Bảo toàn tuyệt đối thứ tự phần tử (đoạn văn xen kẽ bảng biểu) thông qua `doc.element.body`. |
| **7. Vietnamese Support (Hỗ trợ tiếng Việt)** | Tốt nếu PDF dùng bảng mã Unicode chuẩn; cần chuẩn hóa NFC. | Rất tốt: Giải mã chuẩn xác phông chữ tiếng Việt Unicode, hỗ trợ chuẩn hóa tổ hợp dấu (NFC). | Rất tốt trên PDF có lớp văn bản Unicode. | Tốt trên PDF số hóa; khi bật OCR cho PDF scan cần cấu hình ngôn ngữ `vie` cho Tesseract/EasyOCR. | Phụ thuộc vào cấu hình gói ngôn ngữ OCR bên dưới. | Tốt (UTF-8). | Tuyệt đối (UTF-8/Unicode). |
| **8. Processing Time (Tốc độ xử lý)** | Nhanh (~0,2–0,8 giây / 50 trang). | Nhanh nhất (viết bằng C/C++ MuPDF): chỉ ~0,05–0,15 giây / 50 trang văn bản. | Trung bình (~1,5–4,0 giây / 50 trang; cực nhanh nếu chỉ gọi trên các trang có bảng). | Chậm hơn do chạy mô hình AI: 6,28 giây cho 1 trang và 65,12 giây cho 50 trang (tăng tuyến tính). | Chậm nhất: 51,06 giây cho 1 trang và 141,02 giây cho 50 trang. | Rất nhanh (< 0,1 giây / tệp DOCX). | Rất nhanh (< 0,05–0,15 giây / tệp DOCX). |
| **9. Memory Usage (RAM tiêu thụ)** | Thấp (~50–120 MB). | Rất thấp (~40–100 MB), có thể giải phóng từng trang ngay sau khi đọc. | Trung bình (~150–350 MB do lưu đối tượng ký tự; cần gọi `.flush_cache()` sau mỗi trang). | Cao (~1,5 GB – 3,5 GB RAM/VRAM để nạp các mô hình Layout và TableFormer). | Rất cao (~2,0 GB – 4,0 GB RAM cho các mô hình nhận diện đối tượng Detectron2/YOLOX). | Thấp (~30–80 MB). | Rất thấp (~30–80 MB). |
| **10. Complexity (Độ khó tích hợp vào AI Service)** | Đã có sẵn nhưng thiếu khả năng trích xuất cấu trúc. | Rất dễ: Cài đặt qua 1 gói wheel PyMuPDF duy nhất, không cần phụ thuộc hệ thống hay GPU. | Rất dễ: Thư viện thuần Python (`pip install pdfplumber`), tích hợp mượt mà với PyMuPDF. | Phức tạp hơn: Cần tải trọng số mô hình học sâu hàng trăm MB vào Docker container. | Rất phức tạp: Kéo theo hàng chục gói phụ thuộc nặng (poppler, tesseract, torch, detectron2). | Đang dùng bên Backend nhưng dự kiến gỡ bỏ. | Rất dễ: Gói thuần Python nhẹ (`python-docx==1.1.2`), không cần thư viện C hệ thống. |

#### Chiến lược Parsing Phân Tầng theo 6 Kịch bản Tài liệu Thực tế

Dữ liệu thực nghiệm khẳng định không có một công cụ đơn lẻ nào tối ưu cho mọi định dạng tài liệu trong mọi hoàn cảnh. Thay vì ép toàn bộ tệp PDF đi qua các mô hình thị giác máy tính nặng nề hoặc chạy OCR mặc định—vốn tiêu tốn hàng GB RAM và mất từ 65,12 giây (Docling) đến 141,02 giây (Unstructured) cho mỗi tệp 50 trang—hệ thống áp dụng chiến lược **Surgical Hybrid Routing** (Định tuyến phân tích phẫu thuật theo từng trang và từng định dạng tệp):

1. **Kịch bản 1 — PDF có lớp văn bản chuẩn (Digital Native PDF with Text Layer):** Hệ thống sử dụng PyMuPDF (`fitz`) làm trình trích xuất chính. Trình phân tích mở tệp theo luồng trang và gọi `page.get_text("dict")` để lấy văn bản kèm tọa độ hộp giới hạn (bbox), kích thước phông chữ (size) và cờ kiểu chữ (flags cho biết chữ in đậm hay in nghiêng). Tốc độ xử lý đạt dưới 3ms mỗi trang, bảo toàn chính xác 100% số trang và giải mã chuẩn xác tiếng Việt Unicode về dạng chuẩn NFC.
2. **Kịch bản 2 — PDF có bảng biểu phức tạp (Bảng mã lỗi 3 cột hoặc Bảng thông số kỹ thuật):** Khi PyMuPDF quét qua một trang và phát hiện sự hiện diện của các đường kẻ khung bảng vector (`page.find_tables()`) hoặc phát hiện tiêu đề mục chứa từ khóa bảng (bảng mã lỗi, thông số kỹ thuật, specifications, troubleshooting), hệ thống lập tức kích hoạt `pdfplumber` chỉ riêng trên trang đó (`pdf.pages[page_idx].extract_tables()`). Thư viện `pdfplumber` tái tạo ma trận hàng-cột chính xác từ tọa độ ký tự, điền giá trị cho các ô gộp dọc hoặc ngang (forward-fill merged cells) và chuyển đổi từng bảng thành cấu trúc Markdown chuẩn kèm lặp lại dòng tiêu đề cột.
3. **Kịch bản 3 — PDF có bố cục nhiều cột (Multi-column Layout):** Thường gặp trong các tờ rơi hướng dẫn nhanh của Panasonic hoặc Philips, thuật toán kiểm tra sự phân bố tọa độ hoành độ $[x_0, x_1]$ của các khối văn bản (blocks) do PyMuPDF trích xuất trên từng trang. Nếu phát hiện hai cụm khối văn bản tách biệt rõ rệt qua trục giữa trang ($x_{\text{mid}} \approx W/2$) mà không giao nhau (ngoại trừ dòng tiêu đề trang trải rộng toàn chiều ngang), bộ sắp xếp bố cục sẽ tự động phân cụm và đọc hết các khối của cột bên trái từ trên xuống dưới trước khi chuyển sang cột bên phải, ngăn chặn triệt để lỗi ghép ngang dòng giữa hai cột.
4. **Kịch bản 4 — PDF Scan dạng hình ảnh (Scanned Image PDF):** Thay vì chạy OCR mù quáng cho mọi trang, hệ thống kiểm tra mật độ ký tự hợp lệ trên từng trang theo ngưỡng `MIN_CHARS_PER_PAGE = 20`. Trong giai đoạn MVP (Phase 1), nếu toàn bộ các trang đều dưới 20 ký tự, hệ thống từ chối nhanh với thông báo lỗi rõ ràng `DocumentParseError("PDF appears to be a scanned image without selectable text")` để bảo vệ tài nguyên máy chủ và tuân thủ đúng kịch bản kiểm thử nghiệm thu hiện có. Ở giai đoạn mở rộng, nếu Admin bật cờ `enable_ocr_fallback = True` hoặc khi gặp một vài trang scan xen kẽ trong tài liệu số, hệ thống chỉ rasterize đúng những trang thiếu văn bản ở độ phân giải 150–200 DPI và gọi mô-đun OCR cục bộ (Tesseract với gói ngôn ngữ vie+eng để đạt tốc độ cao nhất, hoặc EasyOCR / Docling cho các trang scan có bảng biểu phức tạp).
5. **Kịch bản 5 — DOCX có Heading Styles chuẩn (Heading 1, Heading 2, Heading 3):** Hệ thống sử dụng `python-docx` duyệt trực tiếp qua `doc.element.body` để đọc tuần tự cả đoạn văn (`w:p`) và bảng biểu (`w:tbl`) theo đúng thứ tự xuất hiện thực tế trong tài liệu. Khi gặp đoạn văn có `style.name` bắt đầu bằng Heading 1, Heading 2, Heading 3 (hoặc Title), trình phân tích cập nhật ngay ngăn xếp đường dẫn mục (`section_path`).
6. **Kịch bản 6 — DOCX chỉ sử dụng định dạng Font/Size/Bold để giả lập Heading:** Một thực trạng rất phổ biến trong các tài liệu chính sách nội bộ tại Việt Nam được soạn thảo ở kiểu Normal nhưng bôi đậm (bold), viết IN HOA hoặc tăng cỡ chữ để làm tiêu đề mục. Hệ thống tính toán cỡ chữ cơ sở (median font size của toàn văn bản, thường là 11pt hoặc 12pt) và áp dụng bộ nhận diện tiêu đề kết hợp: một đoạn văn ngắn dưới 110 ký tự không kết thúc bằng dấu chấm câu sẽ được phân loại là Heading nếu toàn bộ các run văn bản bên trong đều in đậm (`run.bold == True`), hoặc có cỡ chữ lớn hơn cỡ chữ cơ sở từ $1,8\text{pt}$ trở lên, hoặc khớp với bộ mẫu đánh số mục kỹ thuật (I., II., 1., 1.1., Điều 1:, Phần A) đi kèm từ khóa mục song ngữ Việt-Anh (`SECTION_KEYWORDS`).

---

## PART 3 – Recommended Chunking Architecture

### 3.1. Kiến trúc Khuyến nghị Duy nhất: Deterministic Structure-Aware Hierarchical (Parent-Child) Chunking + Rule-Based Contextual Header Injection (TASK 3)

Sau khi đối chiếu toàn diện giữa yêu cầu độ chính xác truy xuất, yêu cầu bảo toàn logic điều kiện và ràng buộc hạ tầng của Smart CS Assistant, hệ thống xác lập một kiến trúc khuyến nghị duy nhất làm phương án chính là **3-Tier Deterministic Hybrid Chunking Engine**:
- **Tầng 1 (Tier 1 — Structure-Aware Hierarchical Segmentation):** Hệ thống phân rã toàn bộ tài liệu theo cây phân cấp tiêu đề và cấu trúc bố cục để tạo ra các Parent Chunks đại diện cho từng mục, điều khoản chính sách hoặc quy trình kỹ thuật hoàn chỉnh.
- **Tầng 2 (Tier 2 — Constraint-Preserving Child Segmentation & Conditional Atomic Serialization):** Hệ thống chia các Parent Chunks dài thành các Child Chunks vừa vặn với cửa sổ ngữ nghĩa để nhúng vector và đánh chỉ mục FTS, trong đó áp dụng quy tắc khóa biên nguyên tử (Atomic Block Lock) cho các mệnh đề điều kiện hoặc ngoại lệ và chuyển đổi từng hàng bảng thông số hay mã lỗi thành các đơn vị tự hoàn chỉnh ngữ nghĩa.
- **Tầng 3 (Tier 3 — Rule-Based Contextual Chunk Header Injection):** Hệ thống tự động gắn tiền tố ngữ cảnh phân cấp vào trường tìm kiếm của mọi Child Chunk trước khi nhúng vector 768 chiều và tạo tsvector, đồng thời lưu riêng nội dung gốc (`content`) phục vụ hiển thị và trích dẫn.

#### Phân biệt Thành phần Áp dụng Toàn cục và Thành phần Áp dụng Theo Điều kiện

Để tránh lãng phí tài nguyên tính toán trong pha nạp tài liệu, kiến trúc phân tách rành mạch giữa các bước chạy mặc định cho mọi tài liệu và các bước chỉ kích hoạt theo điều kiện cấu trúc cụ thể:

- **Thành phần áp dụng toàn cục (Universal Pipeline Steps):**
  1. Chuẩn hóa bảng mã Unicode NFC, khử ký tự null `\x00`.
  2. Lọc bỏ Running Headers/Footers lặp lại trên tối thiểu 30% số trang và lọc bỏ dòng Mục lục (TOC) có chuỗi dấu chấm `....` dẫn tới số trang.
  3. Xây dựng cây cấu trúc phân cấp (Document Hierarchy Tree) và tạo các Parent Chunks theo ranh giới mục.
  4. Bảo vệ các hộp cảnh báo (CẢNH BÁO, LƯU Ý, THẬN TRỌNG, WARNING, CAUTION, NOTE) luôn gắn liền với đoạn hướng dẫn đứng ngay trước hoặc sau nó.
  5. Gắn Rule-Based Contextual Header vào đầu chuỗi tìm kiếm của mọi Child Chunk trước khi lưu trữ theo mô hình Parent-Child trong bảng `document_chunks`.

- **Thành phần xử lý chuyên biệt chỉ kích hoạt theo điều kiện (Conditional Pipeline Steps):**
  1. *Trình trích xuất bảng chuyên sâu bằng `pdfplumber`:* Chỉ được gọi trên những trang PDF mà PyMuPDF phát hiện có đối tượng khung bảng vector (`find_tables()`) hoặc có các dòng văn bản căn chỉnh thành nhiều cột.
  2. *Bộ chuyển đổi hàng bảng thành mệnh đề tự hoàn chỉnh (Table-Row Atomic Serialization):* Chỉ kích hoạt khi khối dữ liệu có `block_type == 'table'` thuộc bảng thông số kỹ thuật hoặc bảng mã lỗi.
  3. *Quy tắc khóa biên điều khoản pháp lý và chính sách (Conditional Clause Locking):* Chỉ kích hoạt khi `doc_type` là `warranty_policy` (hoặc chính sách đổi trả) hoặc khi trình phân tích phát hiện các từ khóa liên kết điều kiện và ngoại lệ như *với điều kiện, ngoại trừ, không áp dụng, trường hợp, trong vòng ... ngày/tháng, provided that, except when*.
  4. *Thuật toán kiểm tra điểm ngắt ngữ nghĩa cục bộ (Local Embedding-Assisted Split):* Chỉ được gọi dưới dạng fallback hiếm gặp khi một đoạn văn bản thô không có bất kỳ tiêu đề phụ, không có dấu xuống dòng đoạn văn `\n\n` và không có danh sách đánh số nhưng lại dài vượt quá 800 tokens (~1.800 ký tự), qua đó sử dụng vector nhúng cục bộ của các nhóm câu bên trong đoạn văn đó để tìm điểm ngắt hợp lý nhất.

---

### 3.2. Thiết kế Tổ chức Chunk Cụ thể theo Từng Loại Tài liệu và Cấu trúc Logic (TASK 3)

#### 1. Tài liệu Hướng dẫn Sử dụng và Xử lý Sự cố (Manual & Troubleshooting Guide)
Đối với tài liệu hướng dẫn sử dụng và xử lý sự cố, cấu trúc phân cấp tự nhiên đi từ cấp Tài liệu (Document) xuống Chương (Chapter), Mục (Section), Quy trình hoặc Mã lỗi (Procedure / Error Code), và cuối cùng là từng Bước thực hiện kèm Cảnh báo (Step + Callout). 

Trong cấu trúc này:
- **Parent Chunk:** Bao phủ trọn vẹn một quy trình thao tác (ví dụ: "Hướng dẫn vệ sinh bộ lọc bơm xả") hoặc trọn vẹn một mục xử lý sự cố (ví dụ: "Xử lý sự cố: Máy giặt rung lắc mạnh và phát tiếng ồn lớn").
- **Child Chunk:** 
  - Nếu toàn bộ quy trình có độ dài không vượt quá 350 tokens, hệ thống ánh xạ 1-1 giữa Parent và Child thông qua một bản ghi `standalone` duy nhất để tránh phân mảnh và nhân bản dữ liệu không cần thiết.
  - Nếu quy trình dài hơn 350 tokens và gồm nhiều bước đánh số (Bước 1 đến Bước 8), thuật toán sẽ chia thành các Child Chunks theo nhóm các bước liền kề (chẳng hạn Bước 1–4 trong Child 1 và Bước 5–8 trong Child 2), đảm bảo không bao giờ cắt ngang bên trong một bước và luôn giữ hộp CẢNH BÁO hoặc LƯU Ý đi kèm với bước mà nó cảnh báo.
- **Danh sách mã lỗi (Error Code Documents):** Hệ thống áp dụng quy tắc bảo vệ ranh giới mã lỗi (Error-Code Boundary Protection), trong đó mỗi mã lỗi như IE, OE, UE, dE, CL, LE cùng toàn bộ phần hiện tượng, nguyên nhân, các bước khắc phục và cảnh báo an toàn của mã lỗi đó được đóng gói thành một Child Chunk riêng biệt có trường metadata `error_codes: ["IE"]`, đồng thời trỏ về Parent Chunk chứa toàn bộ bảng hoặc mục mã lỗi của thiết bị đó.

#### 2. Tài liệu Chính sách Bảo hành và Chính sách Đổi trả (Warranty Policy & Return Policy)
Đối với tài liệu chính sách bảo hành và đổi trả, cấu trúc phân cấp đi từ Tài liệu (Document) xuống Nhóm chính sách (Policy Category: Bảo hành hoặc Đổi trả), Điều khoản (Clause), và tổ hợp không thể tách rời gồm Điều kiện áp dụng, Ngoại lệ loại trừ, Thời hạn và Thủ tục (Conditions + Exceptions + Time Limits + Procedures). Trong miền dữ liệu chăm sóc khách hàng, sự nhầm lẫn nghiêm trọng giữa "Bảo hành" và "Đổi trả", giữa "Lỗi nhà sản xuất" và "Lỗi người sử dụng", hay giữa "Đổi trả theo nhu cầu" và "Đổi trả do lỗi kỹ thuật" đều xuất phát từ việc cắt rời mệnh đề chính khỏi mệnh đề điều kiện hoặc ngoại lệ.

Xét đoạn văn thực tế trong chính sách của LG Việt Nam: "Đối với sản phẩm bị lỗi do nhà sản xuất, khách hàng được đổi sản phẩm cùng loại trong vòng 15 ngày kể từ ngày nhận hàng, với điều kiện lỗi được kỹ thuật viên hoặc đại diện ủy quyền của LG Việt Nam xác nhận.". Hệ thống tuyệt đối không bao giờ tách câu này thành các phân đoạn độc lập. Thay vào đó, thông qua **Quy tắc Khóa Mệnh đề Điều kiện (Clause Integrity Rule)**, bất kỳ câu hoặc đoạn văn nào có chứa cấu trúc liên từ điều kiện, ngoại lệ hoặc thời hạn (*đối với, trong trường hợp, nếu, với điều kiện, trừ khi, ngoại trừ, không bảo hành đối với, trong vòng ... ngày/tháng*) cùng với danh sách các gạch đầu dòng liền kề ngay bên dưới nó đều được định nghĩa là một khối logic không thể phân chia (Indivisible Clause Unit). 

Khi gặp một điều luật dài như "Điều 4: Quy định Đổi trả sản phẩm" (dài khoảng 750 tokens, bao gồm Khoản 4.1: Đổi trả do lỗi kỹ thuật của nhà sản xuất trong 15 ngày, Khoản 4.2: Đổi trả theo nhu cầu khách hàng có tính phí khấu hao, và Khoản 4.3: Các trường hợp từ chối đổi trả như ngấm nước, rơi vỡ, mất tem), hệ thống lưu toàn bộ Điều 4 làm Parent Chunk, đồng thời lưu từng khoản 4.1, 4.2 và 4.3 nguyên vẹn làm ba Child Chunks kèm theo Contextual Header định danh rõ tên điều khoản. Nhờ biểu diễn hai cấp độ này, khi khách hàng hỏi "Sản phẩm bị ngấm nước có được đổi trả không?" hoặc "Lỗi nhà sản xuất được đổi trong bao lâu?", phép tìm kiếm Vector + FTS sẽ khớp chính xác vào Child Chunk 3 hoặc Child Chunk 1 với độ nhạy cực cao, và ngay sau đó bước lắp ghép ngữ cảnh (Context Assembly) sẽ nạp toàn bộ Parent Chunk (Điều 4) lên cho LLM, đảm bảo mô hình sinh câu trả lời nhìn thấy đồng thời cả quy định đổi trả lẫn mọi điều kiện và ngoại lệ loại trừ.

#### 3. Bảng Thông số Kỹ thuật (Technical Specifications) và Nội dung Tham chiếu Chéo
Đối với bảng thông số kỹ thuật có cấu trúc Document $\rightarrow$ Product Model $\rightarrow$ Specification Category $\rightarrow$ [Attribute | Value | Unit], nếu bảng thông số bị lưu dưới dạng văn bản thô rời rạc khiến cụm từ Khối lượng giặt ở một dòng và 10.5 kg ở dòng khác cách xa nhau, cả Vector Search lẫn FTS đều có nguy cơ trượt hoặc lấy nhầm sang model khác trong các sách hướng dẫn đa model (như tài liệu gộp cả ba model T2310VBTN, F2515SNTG, T2516DX5G). 

Để giải quyết triệt để:
- Hệ thống lưu toàn bộ bảng thông số kỹ thuật dưới dạng bảng Markdown chuẩn làm Parent Chunk.
- Chia các nhóm từ 5 đến 10 hàng thông số cùng loại thành các Child Chunks bắt đầu bằng dòng tiêu đề cột lặp lại và chuỗi tuần tự hóa khóa-giá trị có gắn tên model: `| Thông số | Giá trị | ([Model: T2310VBTN] Thông số: Khối lượng giặt tối đa; Giá trị: 10.5 kg)`.
- Bên cạnh đó, đối với các nội dung có tham chiếu chéo giữa nhiều mục (như "Xem chi tiết tại Mục 5.2 trang 18" hoặc "Áp dụng theo quy định tại Điều 3.1"), trình phân tích sử dụng biểu thức chính quy phát hiện mẫu tham chiếu và lưu danh sách mã mục vào trường metadata `cross_references` để bộ lắp ghép ngữ cảnh có thể truy xuất bổ sung (1-hop lookup) tiêu đề hoặc đoạn tóm tắt của mục được tham chiếu trong cùng `document_id` khi cần thiết.

---

### 3.3. Xác định Chunk Size, Overlap và Token Budget Tối ưu (TASK 4)

#### 1. Cơ sở Toán học về Tokenization Tiếng Việt và Cửa sổ Ngữ cảnh
Việc lựa chọn kích thước phân đoạn không thể áp dụng máy móc các con số mặc định của tiếng Anh mà phải dựa trên đặc tính hình thái học của tiếng Việt và kiến trúc mô hình nhúng hiện tại của hệ thống (`vector(768)` và Reranker đa ngôn ngữ). Trong tiếng Việt, mỗi âm tiết (thường được gọi thông tục là "từ" cách nhau bởi khoảng trắng) có độ dài trung bình khoảng 4,2 – 4,5 ký tự (tính cả khoảng trắng là ~5,2 ký tự mỗi âm tiết). 

Theo kết quả đo lường thực nghiệm đối chiếu trên 13 bộ Tokenizer hiện hành:
- Các bộ Tokenizer thế hệ cũ thuần tiếng Anh như `gpt2` hay `roberta-base` xé lẻ các chữ cái mang dấu tiếng Việt (như "được", "nghĩa") thành 4–5 mảnh token, dẫn đến tỷ lệ phình token tới 3,98x – 4,03x so với tiếng Anh (tương đương ~3,3 tokens mỗi âm tiết).
- Bộ Tokenizer `cl100k_base` (GPT-3.5 / GPT-4) có tỷ lệ tiếng Việt trên tiếng Anh là 2,14x (trung bình ~1,8 – 2,2 tokens cho mỗi âm tiết tiếng Việt, tức 1 token $\approx$ 2,4 – 2,6 ký tự tiếng Việt).
- Bộ Tokenizer đa ngôn ngữ hiện đại `o200k_base` (GPT-4o / GPT-4.1) giảm tỷ lệ này xuống 1,34x.
- Bộ Tokenizer họ `xlm-roberta-base` (nền tảng của dòng mô hình đa ngôn ngữ `bge-m3`, `bge-reranker-v2-m3`, `multilingual-e5`) đạt tỷ lệ cực kỳ tối ưu là 1,14x (trung bình chỉ ~1,25 – 1,35 tokens cho mỗi âm tiết tiếng Việt, tức **1 token $\approx$ 3,5 – 3,8 ký tự tiếng Việt**).

Xét về giới hạn cửa sổ ngữ cảnh của mô hình nhúng 768 chiều đang vận hành qua Embedding Factory (ShopAIKey và Ollama), nhiều mô hình nhúng 768 chiều đa ngôn ngữ phổ biến (như dòng `multilingual-e5-base` hoặc `paraphrase-multilingual-mpnet-base-v2`) có giới hạn chiều dài chuỗi đầu vào cứng là 512 tokens. Ngay cả với các mô hình hỗ trợ ngữ cảnh dài hơn, các nghiên cứu về mật độ ngữ nghĩa chỉ ra rằng khi một phân đoạn vượt quá 400–500 tokens, phép gộp trung bình (Mean Pooling) trên tầng đầu ra của Transformer sẽ làm suy giảm mạnh tín hiệu của các chi tiết kỹ thuật nhỏ như một thông số điện áp hay một ngoại lệ bảo hành ngắn. Ngược lại, nếu Child Chunk ngắn dưới 60 tokens (< 200 ký tự), phần Contextual Header (khoảng 35–50 tokens) sẽ chiếm tới gần 50% tổng độ dài văn bản, làm các phân đoạn trong cùng một mục có vector hội tụ về cùng một điểm (hiện tượng Over-Contextualization). Tương tự, nếu sử dụng Overlap lớn (> 20%) trên các bảng biểu hoặc danh sách mã lỗi, cùng một mã lỗi hoặc thông số sẽ xuất hiện lặp lại nguyên văn ở hai Child Chunks liên tiếp, gây lãng phí dung lượng lưu trữ và làm giảm tính đa dạng của danh sách ứng viên Top-K.

#### 2. Bảng Cấu hình Kích thước Chunk, Overlap và Ngưỡng Phân tách theo Từng Loại Tài liệu

Dựa trên cơ sở toán học trên (quy đổi theo chuẩn bộ tách từ đa ngôn ngữ BGE/XLM-R nơi $1\text{ token} \approx 3,6\text{ ký tự tiếng Việt}$), cấu hình khởi tạo chuẩn cho từng loại tài liệu trong Smart CS Assistant được xác định trong bảng dưới đây, với ngân sách token cho Contextual Header được khống chế ở mức 35 – 50 tokens (~120 – 180 ký tự, chiếm 10%–18% tổng độ dài Child Chunk) và ngưỡng Semantic Breakpoint (khi kích hoạt chế độ Fallback trên văn bản phi cấu trúc > 800 tokens) đặt ở Percentile = 90, buffer_size = 1, min_chunk_tokens = 120:

| Loại tài liệu (doc_type / Sub-type) | Minimum Child Size (Tokens / Chars) | Target Child Size (Tokens / Chars) | Maximum Child Size (Tokens / Chars) | Child Overlap (Tokens / Chars) | Target Parent Size (Tokens / Chars) | Số Child tối đa / 1 Parent | Chiến lược Ngắt Biên & Ghi chú Kỹ thuật |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **1. User Manual (Hướng dẫn sử dụng chung)** | 80 tokens (~280 chars) | 250 tokens (~900 chars) | 380 tokens (~1.350 chars) | 35 tokens (~120 chars, ~14%) | 750 tokens (~2.700 chars, max 1.100 tokens) | 2 – 5 children | Ngắt theo tiêu đề phụ và ranh giới đoạn văn `\n\n`; giữ nguyên các bước thao tác liên tiếp. |
| **2. Troubleshooting Guide (Hướng dẫn xử lý sự cố)** | 70 tokens (~250 chars) | 220 tokens (~800 chars) | 350 tokens (~1.250 chars) | 25 tokens (~90 chars, chỉ áp dụng khi cắt đoạn văn dài) | 650 tokens (~2.300 chars, trọn vẹn 1 hiện tượng lỗi) | 1 – 4 children | Không cắt giữa các bước kiểm tra (1., 2., 3.) và bắt buộc gộp khối CẢNH BÁO/LƯU Ý vào cùng chunk. |
| **3. Error Code Documents (Bảng / Danh sách mã lỗi)** | 45 tokens (~160 chars, 1 mã lỗi hoàn chỉnh) | 160 tokens (~580 chars, 1–2 mã lỗi) | 280 tokens (~1.000 chars) | 0 tokens (0 chars) — Ngắt cứng theo ranh giới mã lỗi | 800 tokens (~2.800 chars, nhóm mã lỗi theo bộ phận) | 3 – 8 children | Overlap = 0 để không nhân đôi mã lỗi; mỗi Child chứa trọn vẹn Mã lỗi + Nguyên nhân + Cách xử lý + An toàn. |
| **4. Warranty Policy (Chính sách bảo hành)** | 90 tokens (~320 chars) | 240 tokens (~850 chars) | 380 tokens (~1.350 chars) | 40 tokens (~140 chars) nếu cắt đoạn; 0 nếu ngắt theo Điều/Khoản | 850 tokens (~3.000 chars, trọn vẹn cả Điều luật) | 2 – 5 children | Khóa nguyên tử (Atomic Lock): Giữ mệnh đề chính + điều kiện áp dụng + ngoại lệ từ chối bảo hành trong cùng 1 Parent. |
| **5. Return Policy (Chính sách đổi trả)** | 90 tokens (~320 chars) | 220 tokens (~800 chars) | 350 tokens (~1.250 chars) | 35 tokens (~120 chars) | 800 tokens (~2.800 chars, toàn bộ quy định đổi trả) | 2 – 5 children | Phân tách rõ Khoản "Đổi trả do lỗi NSX" và "Đổi trả theo nhu cầu" ở cấp Child; hợp nhất ở cấp Parent. |
| **6. Technical Specifications (Bảng thông số kỹ thuật)** | 60 tokens (~210 chars) | 180 tokens (~650 chars, 6–10 hàng thông số) | 300 tokens (~1.080 chars) | 0 tokens (Lặp lại dòng Table Header thay cho overlap) | 700 tokens (~2.500 chars, toàn bộ bảng thông số) | 2 – 6 children | Mỗi Child Chunk bắt đầu bằng dòng tiêu đề cột bảng Markdown + các hàng thông số đã gắn tên `product_model`. |

---

### 3.4. Thiết kế Document Augmentation và Schema Metadata Mở rộng (TASK 5)

#### 1. Kiến trúc Lưu trữ và Nhúng Contextual Chunk Headers
Một quyết định thiết kế trọng yếu trong việc triển khai Contextual Chunk Headers là lựa chọn giữa việc ghép cứng tiền tố ngữ cảnh vào cột `content` duy nhất hay tách riêng thành hai trường độc lập. Thực nghiệm từ Anthropic và Docling chỉ ra rằng nếu lưu đè phần Header nhân tạo trực tiếp vào trường văn bản hiển thị hoặc trộn lẫn không kiểm soát khi đưa vào LLM, giao diện người dùng sẽ xuất hiện các chuỗi tiền tố kỹ thuật lặp đi lặp lại trên thẻ trích dẫn và đôi khi gây ra hiện tượng Prepend Leakage trong câu trả lời của mô hình. Để khắc phục triệt để, Smart CS Assistant áp dụng cơ chế **Dual-Text Representation (Biểu diễn Văn bản Kép)**:

- Giữ nguyên cột `content` chỉ lưu nội dung văn bản gốc đã làm sạch của phân đoạn (phục vụ hiển thị trên thẻ Citation Card của Frontend và lắp ghép vào Parent Context gửi cho LLM).
- Bổ sung cột `context_header` lưu chuỗi tiền tố ngữ cảnh được tổng hợp tự động theo mẫu: `[Thiết bị: T2310VBTN (washing_machine) | Loại: manual | Tài liệu: LG_T2310VBTN_Manual.pdf | Mục: 4. Khắc phục sự cố > 4.2. Bảng mã lỗi > Lỗi IE | Trang: 12]`.
- Khi tiến trình Batch Embedding tạo vector 768 chiều, hệ thống truyền chuỗi ghép `context_header + "\n" + content` vào mô hình nhúng để vector của mọi phân đoạn con đều mang thông tin định danh của thiết bị, danh mục, loại tài liệu và toàn bộ đường dẫn mục cha.
- Khi PostgreSQL tạo chỉ mục tìm kiếm toàn văn `fts` (tsvector), trigger cơ sở dữ liệu đưa cả `context_header` (với trọng số ưu tiên cao nhất Weight 'A') và `content` (với trọng số Weight 'B' và 'C') vào hàm tạo tsvector, giúp nhánh tìm kiếm từ khóa khớp chính xác ngay cả khi từ khóa nằm ở tiêu đề mục cha trên trang trước.
- **Quan trọng:** Hệ thống không tạo vector embedding cho các bản ghi Parent Chunk thuần túy (`chunk_type = 'parent'`, `is_searchable = FALSE`), bởi việc nhúng cả Parent lẫn Child vào cùng một chỉ mục HNSW sẽ làm tăng gấp đôi chi phí nhúng và gây ra sự cạnh tranh điểm số trực tiếp giữa Parent và Child trong bảng xếp hạng RRF. Các bản ghi Parent chỉ đóng vai trò kho ngữ cảnh truy xuất tức thời theo khóa chính (PK Lookup $O(1)$) ở bước Context Assembly.

#### 2. Phân loại và Chuẩn hóa Cấu trúc Metadata JSONB
Hiện tại, hệ thống yêu cầu bắt buộc 6 khóa chuẩn trong cột JSONB metadata của bảng `document_chunks` để phục vụ hàm `execute_hybrid_rrf_search()` và hiển thị Citation Card trên giao diện React. Thiết kế mở rộng giữ nguyên 100% sáu khóa gốc ở cấp cao nhất của JSONB (đảm bảo tương thích ngược tuyệt đối với 4 MCP Tools), đồng thời chỉ bổ sung những trường thực sự mang lại giá trị vận hành cho lọc đa chiều, khôi phục ngữ cảnh Parent-Child và kiểm soát Re-ingestion:

```json
{
  "product_model": "T2310VBTN",
  "category": "washing_machine",
  "doc_type": "manual",
  "page_number": 12,
  "file_name": "LG_T2310VBTN_Manual.pdf",
  "section_title": "Hướng dẫn xử lý lỗi IE",
  "section_path": ["4. Khắc phục sự cố", "4.2. Bảng mã lỗi", "Hướng dẫn xử lý lỗi IE"],
  "parent_chunk_id": "d4e5f6a7-b8c9-4d0e-a1b2-c3d4e5f6a7b8",
  "chunk_type": "child",
  "content_type": "error_code_block",
  "source_page_start": 12,
  "source_page_end": 12,
  "error_codes": ["IE"],
  "has_conditions": false,
  "has_safety_warning": true,
  "content_hash": "a94a8fe5ccb19ba61c4c0873d391e987"
}
```

#### Bảng Phân loại Vai trò và Phạm vi Lưu trữ của Từng Trường Metadata

| Tên trường Metadata | Kiểu dữ liệu | Phân loại bắt buộc | Lưu ở Parent hay Child? | Mục đích sử dụng thực tế trong Hệ thống |
| :--- | :--- | :--- | :--- | :--- |
| `product_model` | string \| null | Bắt buộc (6 khóa gốc) | Cả hai | Lọc cứng (Pre-filtering) trong `execute_hybrid_rrf_search()`; bằng null với tài liệu chính sách chung toàn hãng. |
| `category` | string \| null | Bắt buộc (6 khóa gốc) | Cả hai | Lọc theo nhóm thiết bị (`washing_machine`, `air_conditioner`, `fryer`, `network_device`). |
| `doc_type` | string | Bắt buộc (6 khóa gốc) | Cả hai | Lọc theo MCP Tool (`manual`, `warranty_policy`, `guide`, `faq`...). |
| `page_number` | integer ($\ge 1$) | Bắt buộc (6 khóa gốc) | Cả hai | Phục vụ hiển thị Citation Card trên giao diện khách hàng và trích dẫn nguồn trong `lookup_error_code`. |
| `file_name` | string | Bắt buộc (6 khóa gốc) | Cả hai | Tên tệp gốc hiển thị trên thẻ trích dẫn nguồn (`LG_T2310VBTN_Manual.pdf`). |
| `section_title` | string | Bắt buộc (6 khóa gốc) | Cả hai | Tiêu đề mục trực tiếp hiển thị trên thẻ trích dẫn (mặc định `"General"`). |
| `parent_chunk_id` | UUID \| null | Bắt buộc (Cột SQL & JSONB) | Chỉ có giá trị ở Child (null ở Parent) | Liên kết Child Chunk về Parent Chunk để khử trùng lặp RRF và mở rộng ngữ cảnh ở bước Context Assembly. |
| `chunk_type` | enum string | Bắt buộc (Cột SQL & JSONB) | Cả hai (`'parent'`, `'child'`, `'standalone'`) | Phân biệt bản ghi chỉ làm kho ngữ cảnh (`'parent'`) với bản ghi tham gia tìm kiếm (`'child'`, `'standalone'`). |
| `section_path` | array[string] | Bắt buộc mở rộng | Cả hai | Xây dựng chuỗi `context_header` phân cấp đầy đủ (Chapter > Section > Subsection). |
| `content_type` | enum string | Bắt buộc mở rộng | Cả hai | Nhận diện loại nội dung (`'prose'`, `'procedure_steps'`, `'error_code_block'`, `'spec_table'`, `'policy_clause'`) để điều chỉnh prompt/reranker. |
| `error_codes` | array[string] | Tùy chọn có điều kiện | Cả hai (khi có mã lỗi) | Lưu danh sách mã lỗi chuẩn hóa (VD: `["IE", "OE"]`) giúp truy vấn `lookup_error_code` khớp chính xác 100% qua chỉ mục GIN. |
| `source_page_start / end` | integer | Tùy chọn (Citation mở rộng) | Chủ yếu ở Parent | Khi một Parent Chunk trải dài từ trang 12 sang trang 13, giúp trích dẫn chính xác khoảng trang "Trang 12–13". |
| `has_conditions` | boolean | Tùy chọn có điều kiện | Child & Parent | Đánh dấu phân đoạn chứa mệnh đề điều kiện/ngoại lệ, buộc bộ lắp ghép ngữ cảnh luôn phải nạp toàn bộ Parent Chunk. |
| `content_hash` | string (SHA-256) | Bắt buộc (Phục vụ Re-ingestion) | Cả hai | Kiểm tra trùng lặp nội dung và tái sử dụng vector nhúng đã tính toán khi Admin nạp lại tài liệu (Incremental Re-ingestion). |

---

## PART 4 – Data Model & Database Schema

### 4.1. Đánh giá Schema Hiện tại và Thiết kế Mở rộng Tương thích Ngược (TASK 6)

Trong hệ thống hiện tại, bảng `document_chunks` có cấu trúc gồm `id` (UUID PK), `document_id` (UUID FK tham chiếu tới `knowledge_documents.id` với ràng buộc `ON DELETE CASCADE`), `chunk_index` (INTEGER), `content` (TEXT), `embedding` (vector(768)), `fts` (tsvector), và `metadata` (JSONB). 

Một xung đột kỹ thuật tiềm ẩn khi kết hợp mô hình Chunk-First Persistence với Parent-Child Chunking nằm ở chỉ mục Partial B-Tree `idx_document_chunks_pending_embed` hiện được định nghĩa trên `(document_id, chunk_index) WHERE embedding IS NULL` để tiến trình nhúng tìm các phân đoạn đang chờ tạo vector. Nếu các bản ghi Parent Chunk cũng được lưu vào bảng `document_chunks` với `embedding = NULL`, trình quét mini-batch 32 sẽ nhầm tưởng các Parent Chunk này là các phân đoạn đang chờ nhúng.

Để giải quyết triệt để vấn đề này mà vẫn giữ toàn bộ dữ liệu trong một bảng `document_chunks` thống nhất:
- Bổ sung cột `chunk_type VARCHAR(20) NOT NULL DEFAULT 'standalone'` (nhận các giá trị `'parent'`, `'child'`, `'standalone'`).
- Bổ sung cột `is_searchable BOOLEAN NOT NULL DEFAULT TRUE` (trong đó `'parent'` có `is_searchable = FALSE`, còn `'child'` và `'standalone'` có `is_searchable = TRUE`).
- Khi đó, chỉ mục chờ nhúng `idx_document_chunks_pending_embed` và câu truy vấn lấy mini-batch 32 chỉ quét các dòng thỏa mãn điều kiện kép: `WHERE embedding IS NULL AND is_searchable = TRUE`.
- Bổ sung cột khóa ngoại tự tham chiếu `parent_chunk_id UUID NULL REFERENCES document_chunks(id) ON DELETE CASCADE` và cột `context_header TEXT` giúp liên kết chặt chẽ từ Child Chunk lên Parent Chunk ngay ở tầng SQL mà vẫn giữ cột `content` chứa văn bản gốc sạch sẽ cho các MCP Tools hiện tại.

### 4.2. Giải quyết Bài toán PostgreSQL Full-Text Search cho Tiếng Việt và Mã Kỹ thuật (TASK 6)

PostgreSQL mặc định không có bộ từ điển tách từ hay stemming chuyên biệt cho tiếng Việt; cấu hình `'simple'` hiện tại chỉ tách token theo khoảng trắng hoặc dấu câu và chuyển về chữ thường. Cơ chế này dẫn đến hai hạn chế lớn trên dữ liệu thực tế của Smart CS Assistant:
1. **Sự bất đối xứng dấu tiếng Việt (Diacritic Mismatch):** Khi khách hàng gõ câu hỏi không dấu hoặc thiếu dấu trên thiết bị di động (ví dụ: "may giat bao loi ie" hoặc "dieu hoa khong lanh"), truy vấn `plainto_tsquery('simple', ...)` sinh ra các lexeme `'may'`, `'giat'`, `'loi'` hoàn toàn không khớp với các lexeme có dấu `'máy'`, `'giặt'`, `'lỗi'` trong cột `fts`.
2. **Sự đứt gãy mã sản phẩm và mã lỗi có dấu gạch ngang hoặc gạch chéo (Hyphenated & Slashed Model Codes):** Bộ parser mặc định của PostgreSQL FTS phân loại chuỗi có dấu gạch ngang như `TUF-AX4200` hoặc `CU/CS-XU9BKH-8` thành `asciihword` (hyphenated word) và tách thành các mảnh con `'tuf'`, `'ax4200'`, `'cu'`, `'cs'`, `'xu9bkh'`, `'8'`. Nếu khách hàng gõ liền `TUFAX4200` hoặc `XU9BKH8` (không có dấu gạch ngang), phép tìm kiếm FTS sẽ trượt hoàn toàn.

Giải pháp kỹ thuật toàn diện ở tầng PostgreSQL 16:
- Kích hoạt extension chuẩn `unaccent` (có sẵn trong gói `postgresql-contrib` của image chính thức `pgvector/pgvector:pg16`).
- Tạo cấu hình tìm kiếm văn bản `public.vietnamese_unaccent` kết hợp bộ lọc `unaccent` (đã xử lý thêm chữ `đ/Đ` thành `d/D`) với từ điển `simple`.
- Định nghĩa hàm bất biến `f_expand_tech_tokens(text)` để đồng thời giữ nguyên mã gốc và sinh thêm biến thể viết liền (xóa dấu `-` và `/`) cho mọi mã kỹ thuật chứa cả chữ và số như `TUF-AX4200` $\rightarrow$ `TUF-AX4200 TUFAX4200` hay `HD9252/90` $\rightarrow$ `HD9252/90 HD925290`.
- Trong Trigger `trg_document_chunks_fts`, cột `fts` được tổng hợp từ cả hai cấu hình `'simple'` (giữ nguyên dấu tiếng Việt để đạt độ chính xác cao nhất khi khách gõ có dấu) và `'public.vietnamese_unaccent'` (hỗ trợ khớp hoàn hảo khi khách gõ không dấu), kết hợp phân tầng trọng số:
  - **Weight 'A' (1.0):** Mã sản phẩm, tiêu đề mục và `context_header`.
  - **Weight 'B' (0.4):** Nội dung văn bản có dấu.
  - **Weight 'C' (0.2):** Nội dung văn bản đã khử dấu.

### 4.3. Bản SQL Migration Minh họa Hoàn chỉnh (Production-Ready)

```sql
-- ============================================================================
-- MIGRATION: UPGRADE DOCUMENT_CHUNKS FOR HIERARCHICAL PARENT-CHILD CHUNKING
-- & VIETNAMESE UNACCENT + TECH-CODE FULL-TEXT SEARCH
-- Target Database: PostgreSQL 16 + pgvector (smart_cs_db)
-- ============================================================================

BEGIN;

-- 1. Kích hoạt các extension cần thiết (pgvector đã có, bổ sung unaccent và pg_trgm)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS unaccent;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- 2. Tạo cấu hình Text Search chuyên biệt cho tiếng Việt không dấu
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_ts_config WHERE cfgname = 'vietnamese_unaccent'
    ) THEN
        CREATE TEXT SEARCH CONFIGURATION public.vietnamese_unaccent ( COPY = pg_catalog.simple );
        ALTER TEXT SEARCH CONFIGURATION public.vietnamese_unaccent
            ALTER MAPPING FOR hword, hword_part, word
            WITH unaccent, pg_catalog.simple;
    END IF;
END
$$;

-- 3. Hàm IMMUTABLE bọc unaccent và mở rộng biến thể mã model/mã lỗi kỹ thuật
-- Ví dụ: "CU/CS-XU9BKH-8" -> "CU/CS-XU9BKH-8 CUCSXU9BKH8 XU9BKH8"
CREATE OR REPLACE FUNCTION public.f_unaccent_immutable(input_text TEXT)
RETURNS TEXT
LANGUAGE sql IMMUTABLE PARALLEL SAFE STRICT AS
$func$
    SELECT public.unaccent('public.unaccent', replace(replace(input_text, 'đ', 'd'), 'Đ', 'D'));
$func$;

CREATE OR REPLACE FUNCTION public.f_expand_tech_tokens(input_text TEXT)
RETURNS TEXT
LANGUAGE sql IMMUTABLE PARALLEL SAFE AS
$func$
    SELECT COALESCE(input_text, '') || ' ' ||
           regexp_replace(COALESCE(input_text, ''), '([A-Za-z0-9]+)[-/]([A-Za-z0-9]+)', '\1\2 \1 \2', 'g');
$func$;

-- 4. Mở rộng bảng document_chunks (Tương thích ngược 100% với dữ liệu hiện tại)
ALTER TABLE public.document_chunks
    ADD COLUMN IF NOT EXISTS parent_chunk_id UUID NULL
        REFERENCES public.document_chunks(id) ON DELETE CASCADE,
    ADD COLUMN IF NOT EXISTS chunk_type VARCHAR(20) NOT NULL DEFAULT 'standalone'
        CHECK (chunk_type IN ('parent', 'child', 'standalone')),
    ADD COLUMN IF NOT EXISTS is_searchable BOOLEAN NOT NULL DEFAULT TRUE,
    ADD COLUMN IF NOT EXISTS context_header TEXT NULL,
    ADD COLUMN IF NOT EXISTS content_hash VARCHAR(64) NULL;

-- 5. Ràng buộc chống trùng lặp chunk trong cùng một tài liệu khi Re-ingestion
DROP INDEX IF EXISTS idx_document_chunks_unique_doc_type_idx;
CREATE UNIQUE INDEX idx_document_chunks_unique_doc_type_idx
    ON public.document_chunks (document_id, chunk_type, chunk_index);

-- 6. Cập nhật Trigger tự động tính toán tsvector đa tầng (Có dấu + Không dấu + Mã kỹ thuật)
CREATE OR REPLACE FUNCTION public.trg_fn_document_chunks_fts()
RETURNS trigger
LANGUAGE plpgsql AS
$$
DECLARE
    v_header_and_meta TEXT;
    v_raw_content     TEXT;
BEGIN
    -- Chuỗi định danh cấp A: product_model + section_title + context_header
    v_header_and_meta := public.f_expand_tech_tokens(
        COALESCE(NEW.metadata->>'product_model', '') || ' ' ||
        COALESCE(NEW.metadata->>'section_title', '') || ' ' ||
        COALESCE(NEW.context_header, '')
    );

    v_raw_content := public.f_expand_tech_tokens(COALESCE(NEW.content, ''));

    -- Chỉ tạo fts cho các chunk tham gia tìm kiếm (child hoặc standalone)
    IF NEW.is_searchable THEN
        NEW.fts :=
            setweight(to_tsvector('pg_catalog.simple', v_header_and_meta), 'A') ||
            setweight(to_tsvector('public.vietnamese_unaccent', public.f_unaccent_immutable(v_header_and_meta)), 'A') ||
            setweight(to_tsvector('pg_catalog.simple', v_raw_content), 'B') ||
            setweight(to_tsvector('public.vietnamese_unaccent', public.f_unaccent_immutable(v_raw_content)), 'C');
    ELSE
        NEW.fts := NULL;
    END IF;

    RETURN NEW;
END;
$$;

DROP TRIGGER IF EXISTS trg_document_chunks_fts ON public.document_chunks;
CREATE TRIGGER trg_document_chunks_fts
    BEFORE INSERT OR UPDATE OF content, context_header, metadata, is_searchable
    ON public.document_chunks
    FOR EACH ROW
    EXECUTE FUNCTION public.trg_fn_document_chunks_fts();

-- 7. Hệ thống Indexes tối ưu hóa cho Hybrid Search, Parent Resolution & Batch Embedding
-- 7.1. B-Tree Index cho truy xuất nhanh Parent Chunk và lọc theo document_id
CREATE INDEX IF NOT EXISTS idx_document_chunks_parent_id
    ON public.document_chunks (parent_chunk_id)
    WHERE parent_chunk_id IS NOT NULL;

-- 7.2. Partial B-Tree Index cho tiến trình Batch Embedding 32 chunks (chỉ quét chunk cần embed)
DROP INDEX IF EXISTS idx_document_chunks_pending_embed;
CREATE INDEX idx_document_chunks_pending_embed
    ON public.document_chunks (document_id, chunk_index)
    WHERE embedding IS NULL AND is_searchable = TRUE;

-- 7.3. B-Tree Expression Index tăng tốc độ lọc chính xác doc_type và product_model
CREATE INDEX IF NOT EXISTS idx_document_chunks_meta_doctype_model
    ON public.document_chunks (
        (metadata->>'doc_type'),
        lower(metadata->>'product_model')
    )
    WHERE is_searchable = TRUE;

-- 7.4. GIN Index trên jsonb_path_ops cho phép lọc mảng error_codes và các thuộc tính mở rộng
DROP INDEX IF EXISTS idx_document_chunks_metadata_gin;
CREATE INDEX idx_document_chunks_metadata_gin
    ON public.document_chunks USING gin (metadata jsonb_path_ops);

-- 7.5. GIN Index trên tsvector (Partial index chỉ lập chỉ mục các chunk có tham gia tìm kiếm)
DROP INDEX IF EXISTS idx_document_chunks_fts;
CREATE INDEX idx_document_chunks_fts
    ON public.document_chunks USING gin (fts)
    WHERE is_searchable = TRUE;

-- 7.6. HNSW Vector Index trên vector(768) cho Cosine Similarity
DROP INDEX IF EXISTS idx_document_chunks_embedding_hnsw;
CREATE INDEX idx_document_chunks_embedding_hnsw
    ON public.document_chunks USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64)
    WHERE is_searchable = TRUE AND embedding IS NOT NULL;

-- 7.7. Index trên content_hash phục vụ Incremental Caching khi Re-ingestion
CREATE INDEX IF NOT EXISTS idx_document_chunks_content_hash
    ON public.document_chunks (content_hash)
    WHERE content_hash IS NOT NULL AND embedding IS NOT NULL;

COMMIT;
```

---

## PART 5 – Implementation Design

### 5.1. Phân định Trách nhiệm Kiến trúc giữa NestJS Backend và FastAPI AI Service (TASK 8)

Khi đối chiếu giữa mô hình hiện tại trong codebase (NestJS parse/chunk và lưu raw chunks trước khi gọi trigger) và kế hoạch tái cấu trúc hệ thống (chuyển toàn bộ logic Parse + Chunk về `ai-service` thông qua ổ cứng chia sẻ `/app/uploads`), thiết kế tối ưu kết hợp điểm mạnh của cả hai thông qua mô hình **AI-Service Driven Chunk-First Persistence**:

- **NestJS Backend:** Đảm nhiệm phần việc đồng bộ gọn nhẹ dưới 100ms:
  1. Nhận tệp PDF/DOCX từ Admin qua `POST /api/v1/documents/upload`.
  2. Kiểm tra định dạng và dung lượng ($\le 50\text{MB}$).
  3. Lưu tệp vật lý vào ổ cứng chia sẻ `/app/uploads/<uuid>.<ext>`.
  4. Tạo bản ghi `knowledge_documents` trong PostgreSQL với `status = 'pending'`, `progress = 0`.
  5. Bắn yêu cầu `POST /api/v1/ingest/trigger` sang `ai-service` kèm tên tệp vật lý và metadata cơ bản (`product_model`, `category`, `doc_type`, `file_name` gốc).
  6. Trả ngay phản hồi HTTP 202 Accepted cho Admin UI mà không làm nghẽn Event Loop của Node.js.

- **FastAPI AI Service:** Thực thi tiến trình bất đồng bộ theo hai pha tách biệt:
  - **Pha A (Parsing, Hierarchical Chunking & Raw Persistence — progress: 0% -> 20%):** Đọc tệp từ `/app/uploads/`, chạy bộ phân tích lai (PyMuPDF + pdfplumber / python-docx), sinh các bản ghi Parent Chunks (`is_searchable = False`, `embedding = None`) cùng Child Chunks (`is_searchable = True`, `embedding = None`, kèm `context_header` và `content_hash`). Ngay trong Pha A, hệ thống đối chiếu `content_hash` với các vector đã có trong cơ sở dữ liệu để tái sử dụng vector cũ (nếu có), sau đó mở một giao dịch SQL nguyên tử xóa các phân đoạn cũ của `document_id` và INSERT toàn bộ Parent + Child Chunks vào bảng `document_chunks`, đồng thời cập nhật `progress = 20%` qua SSE.
  - **Pha B (Resumable Mini-Batch 32 Embedding Worker — progress: 20% -> 100%):** Vòng lặp Worker truy vấn từng lô 32 dòng Child Chunks có `embedding IS NULL AND is_searchable = TRUE` thông qua chỉ mục `idx_document_chunks_pending_embed`. Với mỗi lô 32 phân đoạn, Worker ghép `context_header + "\n" + content`, gọi Embedding Factory (ShopAIKey hoặc Ollama) sinh vector 768 chiều, UPDATE trực tiếp vào PostgreSQL và phát sự kiện SSE cập nhật tiến độ. Nếu một lô bất kỳ gặp lỗi kết nối tạm thời, hệ thống thực hiện Exponential Backoff Retry (tối đa 3 lần) chỉ riêng cho lô 32 phân đoạn đó mà không cần phân tích lại tệp PDF 50MB hay tính lại các lô đã hoàn thành trước đó.

#### Bảng Phân loại Đặc tính Thực thi của Từng Bước trong Chunking Pipeline (TASK 8)

| Bước trong Pipeline | Dịch vụ thực thi | Chế độ chạy | Công nghệ / Thuật toán (Rule-based vs. AI) | Khả năng Cache | Cơ chế Retry & Resume khi lỗi |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. File Upload & Validation** | NestJS Backend | Đồng bộ (< 100ms) | Multer Stream + File Magic Bytes check. | Không | Trả lỗi HTTP 400/413 ngay cho Client. |
| **2. Trigger Ingestion Job** | NestJS $\rightarrow$ FastAPI | Đồng bộ (< 50ms) | HTTP POST `/api/v1/ingest/trigger` trả 202 Accepted. | Không | Retry HTTP 3 lần từ Backend nếu lỗi kết nối mạng nội bộ. |
| **3. Document Parsing & Page Routing** | FastAPI AI Service | Bất đồng bộ (`asyncio.to_thread`) | Rule-based: PyMuPDF mặc định + gọi `pdfplumber` cho trang có bảng; `python-docx` cho DOCX. | Cache kết quả parse theo `file_sha256` nếu cần. | Bắt `DocumentParseError`, cập nhật `status='failed'` và phát SSE error. |
| **4. Document Normalization** | FastAPI AI Service | Bất đồng bộ | Rule-based: Chuẩn hóa Unicode NFC, lọc Running Header/Footer ($\ge 30\%$ số trang), lọc dòng TOC. | Không cần (tốc độ < 10ms). | Chạy lại trong RAM cùng Pha A. |
| **5. Hierarchical Parent-Child Segmentation** | FastAPI AI Service | Bất đồng bộ | Rule-based AST: Nhận diện Heading 1–3, khóa biên mã lỗi và mệnh đề điều kiện/ngoại lệ. | Không cần. | Chạy lại trong RAM cùng Pha A. |
| **6. Table/Clause Atomic Serialization** | FastAPI AI Service | Bất đồng bộ | Rule-based: Chuyển hàng bảng thành câu hoàn chỉnh kèm `product_model` + Table Header. Không tốn LLM. | Không cần. | Chạy lại trong RAM cùng Pha A. |
| **7. Contextual Header Generation** | FastAPI AI Service | Bất đồng bộ | Rule-based: Ghép metadata + `section_path` thành `context_header`. Không tốn LLM. | Không cần. | Chạy lại trong RAM cùng Pha A. |
| **8. Chunk-First Persistence** | FastAPI $\rightarrow$ Postgres | Bất đồng bộ (DB Transaction) | Xóa chunk cũ của `document_id`, Bulk INSERT Parent + Child (`embedding = NULL`), progress = 20%. | Tái sử dụng embedding từ các chunk có cùng `content_hash`. | Rollback Transaction nếu lỗi DB; đảm bảo không sinh chunk rác hay trùng lặp. |
| **9. Mini-Batch 32 Embedding** | FastAPI AI Service | Bất đồng bộ (Batch Loop) | Embedding Model (768d): Nhúng chuỗi `context_header + "\n" + content` theo lô 32. | Có: Cache theo `content_hash + model_name`. | Retry từng batch 32 (3 lần, exponential backoff). Resume từ các dòng `embedding IS NULL`. |
| **10. FTS Indexing** | PostgreSQL 16 | Tự động trong DB | Trigger `trg_document_chunks_fts` (simple + vietnamese_unaccent). | Tự động lưu trong cột `fts`. | Gắn liền với Transaction của Bước 8. |

---

### 5.2. Thiết kế Module và Mã nguồn Python Triển khai tại AI Service (TASK 8)

Mã nguồn Python dưới đây hiện thực hóa đầy đủ các lớp `SurgicalDocumentParser` và `StructureAwareParentChildChunker` chuẩn Production cho `ai-service`:

```python
# File: ai-service/app/core/chunking_engine.py
from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import docx
import fitz  # PyMuPDF
import pdfplumber


MIN_CHARS_PER_PAGE = 20
DEFAULT_SECTION_TITLE = "General"

# Cấu hình kích thước theo loại tài liệu (quy đổi ra số ký tự tiếng Việt chuẩn NFC)
DOC_TYPE_CHUNK_CONFIG: dict[str, dict[str, int]] = {
    "manual": {"target_child": 900, "max_child": 1350, "overlap": 120, "max_parent": 2700},
    "troubleshooting": {"target_child": 800, "max_child": 1250, "overlap": 90, "max_parent": 2300},
    "error_code": {"target_child": 580, "max_child": 1000, "overlap": 0, "max_parent": 2800},
    "warranty_policy": {"target_child": 850, "max_child": 1350, "overlap": 140, "max_parent": 3000},
    "return_policy": {"target_child": 800, "max_child": 1250, "overlap": 120, "max_parent": 2800},
    "specifications": {"target_child": 650, "max_child": 1080, "overlap": 0, "max_parent": 2500},
}

SECTION_KEYWORDS = (
    "thông số kỹ thuật", "specifications", "hướng dẫn lắp đặt", "hướng dẫn sử dụng",
    "bảng mã lỗi", "mã lỗi", "khắc phục sự cố", "error codes", "troubleshooting",
    "cảnh báo an toàn", "điều khoản bảo hành", "chính sách bảo hành", "bảo hành",
    "chính sách đổi trả", "điều kiện đổi trả", "đổi trả", "trường hợp từ chối",
    "warranty policy", "bảo trì", "vệ sinh", "câu hỏi thường gặp", "faq",
)

CALLOUT_PREFIXES = (
    "cảnh báo", "lưu ý", "thận trọng", "chú ý", "warning", "caution", "note", "notice"
)

# Mẫu nhận diện ranh giới mã lỗi và điều khoản có điều kiện
RE_ERROR_CODE_LINE = re.compile(
    r"^(?:(?:Mã\s+lỗi|Lỗi|Error(?:\s+Code)?|Code)\s*[:\-]?\s*)?([A-Z]{1,3}\d{0,3}|[EHUdF]\d{1,3})\s*(?:[:–\-]|\s{2,})",
    re.IGNORECASE,
)
RE_CONDITIONAL_MARKER = re.compile(
    r"\b(?:với điều kiện|điều kiện áp dụng|ngoại trừ|trừ trường hợp|không áp dụng|"
    r"không được bảo hành|từ chối bảo hành|trong vòng\s+\d+\s*(?:ngày|tháng|năm)|"
    r"provided that|except when|exclusions?)\b",
    re.IGNORECASE,
)
RE_NUMBERED_HEADING = re.compile(
    r"^(?:(?:Chương|Phần|Mục|Điều|Khoản|Chapter|Section|Part)\s+\d+|"
    r"[IVXLCDM]+\.|"
    r"\d+(?:\.\d+){0,3}[\.\)])\s+\S+",
    re.IGNORECASE,
)
RE_TOC_LINE = re.compile(r"\.{3,}\s*\d+\s*$")


class DocumentParseError(Exception):
    """Ngoại lệ khi tài liệu rỗng hoặc là bản scan không có lớp văn bản."""


@dataclass
class DocumentContext:
    document_id: str
    product_model: str | None
    category: str | None
    doc_type: str
    original_file_name: str


@dataclass
class StructuredBlock:
    page_number: int
    block_type: str  # 'heading', 'paragraph', 'table', 'list_item', 'callout', 'error_block'
    text: str
    heading_level: int = 0
    error_codes: list[str] = field(default_factory=list)


@dataclass
class ChunkRecordDTO:
    id: uuid.UUID
    document_id: uuid.UUID
    parent_chunk_id: uuid.UUID | None
    chunk_index: int
    chunk_type: str  # 'parent', 'child', 'standalone'
    is_searchable: bool
    content: str
    context_header: str
    content_hash: str
    metadata: dict[str, Any]

    @property
    def embedding_input(self) -> str:
        if self.context_header:
            return f"{self.context_header}\n{self.content}"
        return self.content


class SurgicalDocumentParser:
    """
    Trình phân tích tài liệu lai:
    - PDF: PyMuPDF tốc độ cao cho văn bản & font-size heading + pdfplumber chỉ cho trang có bảng.
    - DOCX: Duyệt cây XML python-docx để giữ thứ tự đoạn văn, Heading 1-3, bảng biểu và ngắt trang.
    """

    @staticmethod
    def normalize_text(raw: str) -> str:
        if not raw:
            return ""
        text = unicodedata.normalize("NFC", raw.replace("\x00", ""))
        text = re.sub(r"\r\n|\r", "\n", text)
        lines = [re.sub(r"[^\S\n]+", " ", line).strip() for line in text.split("\n")]
        text = "\n".join(lines)
        return re.sub(r"\n{3,}", "\n\n", text).strip()

    def parse(self, file_path: Path, product_model: str | None = None) -> list[StructuredBlock]:
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return self._parse_pdf(file_path, product_model)
        if ext == ".docx":
            return self._parse_docx(file_path, product_model)
        raise DocumentParseError(f"Unsupported file format: {ext}")

    def _parse_pdf(self, file_path: Path, product_model: str | None) -> list[StructuredBlock]:
        doc = fitz.open(str(file_path))
        if len(doc) == 0:
            doc.close()
            raise DocumentParseError("PDF appears to be a scanned image without selectable text")

        raw_pages_lines: list[tuple[int, list[tuple[str, float, bool]]]] = []
        table_page_numbers: set[int] = set()
        font_sizes: list[float] = []
        has_valid_text = False

        for page_idx in range(len(doc)):
            page = doc[page_idx]
            page_num = page_idx + 1
            plain = self.normalize_text(page.get_text("text") or "")
            if len(re.sub(r"\s+", "", plain)) >= MIN_CHARS_PER_PAGE:
                has_valid_text = True

            # Kiểm tra nhanh xem trang có bảng vector hay không
            try:
                tabs = page.find_tables()
                if tabs and len(tabs.tables) > 0:
                    table_page_numbers.add(page_num)
            except Exception:
                pass

            page_dict = page.get_text("dict")
            lines_with_style: list[tuple[str, float, bool]] = []
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for line in block.get("lines", []):
                    spans = line.get("spans", [])
                    if not spans:
                        continue
                    line_text = self.normalize_text("".join(s.get("text", "") for s in spans))
                    if not line_text or RE_TOC_LINE.search(line_text):
                        continue
                    max_size = max(float(s.get("size", 11.0)) for s in spans)
                    is_bold = any(bool(int(s.get("flags", 0)) & 16) for s in spans)
                    font_sizes.append(max_size)
                    lines_with_style.append((line_text, max_size, is_bold))
            raw_pages_lines.append((page_num, lines_with_style))

        doc.close()
        if not has_valid_text:
            raise DocumentParseError("PDF appears to be a scanned image without selectable text")

        base_font_size = sorted(font_sizes)[len(font_sizes) // 2] if font_sizes else 11.0
        running_headers = self._detect_running_headers(raw_pages_lines)

        # Chỉ mở pdfplumber cho các trang thực sự có bảng và giải phóng bộ nhớ đệm ngay sau mỗi trang
        extracted_tables_by_page: dict[int, list[str]] = {}
        if table_page_numbers:
            with pdfplumber.open(str(file_path)) as plumber_pdf:
                for p_num in sorted(table_page_numbers):
                    p_obj = plumber_pdf.pages[p_num - 1]
                    raw_tables = p_obj.extract_tables() or []
                    md_tables = [
                        self._serialize_table(tbl, product_model)
                        for tbl in raw_tables
                        if tbl and len(tbl) >= 2
                    ]
                    extracted_tables_by_page[p_num] = [t for t in md_tables if t]
                    p_obj.flush_cache()

        blocks: list[StructuredBlock] = []
        for page_num, styled_lines in raw_pages_lines:
            for line_text, f_size, is_bold in styled_lines:
                norm_header_key = re.sub(r"\d+", "#", line_text.lower()).strip()
                if norm_header_key in running_headers:
                    continue
                block = self._classify_line(page_num, line_text, f_size, is_bold, base_font_size)
                blocks.append(block)

            for md_table in extracted_tables_by_page.get(page_num, []):
                blocks.append(StructuredBlock(page_number=page_num, block_type="table", text=md_table))

        return blocks

    def _parse_docx(self, file_path: Path, product_model: str | None) -> list[StructuredBlock]:
        doc = docx.Document(str(file_path))
        blocks: list[StructuredBlock] = []
        current_page = 1

        # Duyệt tuần tự cả đoạn văn (w:p) và bảng (w:tbl) theo đúng thứ tự trong XML body
        for child in doc.element.body.iterchildren():
            tag = child.tag.split("}")[-1]
            if tag == "p":
                if child.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}lastRenderedPageBreak") or \
                   child.findall(".//{http://schemas.openxmlformats.org/wordprocessingml/2006/main}br[@{http://schemas.openxmlformats.org/wordprocessingml/2006/main}type='page']"):
                    current_page += 1

                para = docx.text.paragraph.Paragraph(child, doc)
                text = self.normalize_text(para.text)
                if not text or RE_TOC_LINE.search(text):
                    continue

                style_name = (para.style.name or "").lower() if para.style else ""
                if style_name.startswith("heading"):
                    lvl_match = re.search(r"\d+", style_name)
                    lvl = min(int(lvl_match.group(0)), 3) if lvl_match else 2
                    blocks.append(StructuredBlock(page_number=current_page, block_type="heading", text=text, heading_level=lvl))
                else:
                    is_bold = any(bool(r.bold) for r in para.runs if r.text.strip())
                    blocks.append(self._classify_line(current_page, text, 11.0, is_bold, 11.0))

            elif tag == "tbl":
                table = docx.table.Table(child, doc)
                grid: list[list[str | None]] = []
                for row in table.rows:
                    grid.append([self.normalize_text(cell.text) for cell in row.cells])
                md_table = self._serialize_table(grid, product_model)
                if md_table:
                    blocks.append(StructuredBlock(page_number=current_page, block_type="table", text=md_table))

        if not blocks:
            raise DocumentParseError("Document contains no text")
        return blocks

    def _detect_running_headers(
        self, raw_pages_lines: list[tuple[int, list[tuple[str, float, bool]]]]
    ) -> set[str]:
        total_pages = len(raw_pages_lines)
        if total_pages < 3:
            return set()
        threshold = max(3, int(total_pages * 0.3))
        counts: dict[str, int] = {}
        for _, lines in raw_pages_lines:
            if not lines:
                continue
            candidates = lines[:2] + lines[-2:]
            seen_on_page: set[str] = set()
            for text, _, _ in candidates:
                key = re.sub(r"\d+", "#", text.lower()).strip()
                if 3 <= len(key) <= 90:
                    seen_on_page.add(key)
            for key in seen_on_page:
                counts[key] = counts.get(key, 0) + 1
        return {k for k, v in counts.items() if v >= threshold}

    def _classify_line(
        self, page_num: int, text: str, f_size: float, is_bold: bool, base_size: float
    ) -> StructuredBlock:
        lower = text.lower()
        if any(lower.startswith(prefix) for prefix in CALLOUT_PREFIXES):
            return StructuredBlock(page_number=page_num, block_type="callout", text=text)

        err_match = RE_ERROR_CODE_LINE.match(text)
        if err_match and len(text) <= 200:
            code = err_match.group(1).upper()
            return StructuredBlock(
                page_number=page_num, block_type="error_block", text=text, error_codes=[code]
            )

        is_short_line = len(text) <= 110 and not text.endswith((".", ":", ";", ","))
        has_sec_kw = any(kw in lower for kw in SECTION_KEYWORDS)
        is_numbered = bool(RE_NUMBERED_HEADING.match(text))

        if is_short_line and (
            f_size >= base_size + 1.8
            or (is_bold and (has_sec_kw or is_numbered))
            or (text.isupper() and len(text.split()) >= 2 and has_sec_kw)
        ):
            level = 1 if f_size >= base_size + 3.0 else (2 if is_numbered else 3)
            return StructuredBlock(
                page_number=page_num, block_type="heading", text=text, heading_level=level
            )

        return StructuredBlock(page_number=page_num, block_type="paragraph", text=text)

    def _serialize_table(
        self, raw_table: list[list[str | None]], product_model: str | None
    ) -> str:
        cleaned_rows: list[list[str]] = []
        for row in raw_table:
            cells = [self.normalize_text(c or "").replace("\n", " ") for c in row]
            if any(cells):
                cleaned_rows.append(cells)
        if len(cleaned_rows) < 2:
            return ""

        headers = cleaned_rows[0]
        md_lines = [
            "| " + " | ".join(headers) + " |",
            "| " + " | ".join(["---"] * len(headers)) + " |",
        ]
        model_prefix = f"[Model: {product_model}] " if product_model else ""
        for row in cleaned_rows[1:]:
            padded = row + [""] * max(0, len(headers) - len(row))
            kv_pairs = [
                f"{headers[i]}: {padded[i]}" if headers[i] else padded[i]
                for i in range(len(headers))
                if padded[i]
            ]
            row_str = "| " + " | ".join(padded[: len(headers)]) + " |"
            if kv_pairs:
                row_str += f" ({model_prefix}{'; '.join(kv_pairs)})"
            md_lines.append(row_str)
        return "\n".join(md_lines)


class StructureAwareParentChildChunker:
    """
    Động cơ phân mảnh phân cấp 3 tầng:
    - Tạo Parent Chunks theo Section/Clause.
    - Tạo Child Chunks có bảo vệ biên mã lỗi, bảng biểu, cảnh báo và điều kiện chính sách.
    - Tự động gắn Rule-Based Contextual Header vào từng Child Chunk.
    """

    def build_chunks(
        self, blocks: list[StructuredBlock], ctx: DocumentContext
    ) -> list[ChunkRecordDTO]:
        doc_uuid = uuid.UUID(str(ctx.document_id))
        cfg = DOC_TYPE_CHUNK_CONFIG.get(ctx.doc_type.lower(), DOC_TYPE_CHUNK_CONFIG["manual"])

        sections = self._group_blocks_into_sections(blocks, cfg["max_parent"])
        all_records: list[ChunkRecordDTO] = []
        parent_idx = 0
        child_idx = 0

        for sec in sections:
            parent_text = "\n\n".join(b.text for b in sec["blocks"]).strip()
            if not parent_text:
                continue

            sec_path: list[str] = sec["section_path"]
            sec_title = sec_path[-1] if sec_path else DEFAULT_SECTION_TITLE
            page_start = sec["page_start"]
            page_end = sec["page_end"]
            error_codes = sorted({code for b in sec["blocks"] for code in b.error_codes})
            has_conditions = bool(RE_CONDITIONAL_MARKER.search(parent_text))
            has_warning = any(b.block_type == "callout" for b in sec["blocks"])

            header = self._build_contextual_header(ctx, sec_path, page_start)
            child_segments = self._split_section_into_children(sec["blocks"], cfg)

            # Nếu mục ngắn chỉ có 1 đoạn con: Tạo 1 bản ghi 'standalone' duy nhất (tiết kiệm 50% DB rows)
            if len(child_segments) == 1:
                c_text, c_page, c_type, c_errs = child_segments[0]
                c_hash = hashlib.sha256(f"{header}\n{c_text}".encode("utf-8")).hexdigest()
                all_records.append(
                    ChunkRecordDTO(
                        id=uuid.uuid4(),
                        document_id=doc_uuid,
                        parent_chunk_id=None,
                        chunk_index=child_idx,
                        chunk_type="standalone",
                        is_searchable=True,
                        content=c_text,
                        context_header=header,
                        content_hash=c_hash,
                        metadata=self._build_metadata(
                            ctx=ctx,
                            page_number=c_page,
                            section_title=sec_title,
                            section_path=sec_path,
                            chunk_type="standalone",
                            content_type=c_type,
                            page_start=page_start,
                            page_end=page_end,
                            error_codes=c_errs or error_codes,
                            has_conditions=has_conditions,
                            has_warning=has_warning,
                            content_hash=c_hash,
                        ),
                    )
                )
                child_idx += 1
                continue

            # Nếu mục dài (> 1 đoạn con): Tạo 1 Parent Chunk + N Child Chunks liên kết qua parent_chunk_id
            parent_id = uuid.uuid4()
            p_hash = hashlib.sha256(parent_text.encode("utf-8")).hexdigest()
            all_records.append(
                ChunkRecordDTO(
                    id=parent_id,
                    document_id=doc_uuid,
                    parent_chunk_id=None,
                    chunk_index=parent_idx,
                    chunk_type="parent",
                    is_searchable=False,
                    content=parent_text,
                    context_header=header,
                    content_hash=p_hash,
                    metadata=self._build_metadata(
                        ctx=ctx,
                        page_number=page_start,
                        section_title=sec_title,
                        section_path=sec_path,
                        chunk_type="parent",
                        content_type="section_parent",
                        page_start=page_start,
                        page_end=page_end,
                        error_codes=error_codes,
                        has_conditions=has_conditions,
                        has_warning=has_warning,
                        content_hash=p_hash,
                    ),
                )
            )
            parent_idx += 1

            for c_text, c_page, c_type, c_errs in child_segments:
                c_header = self._build_contextual_header(ctx, sec_path, c_page)
                c_hash = hashlib.sha256(f"{c_header}\n{c_text}".encode("utf-8")).hexdigest()
                all_records.append(
                    ChunkRecordDTO(
                        id=uuid.uuid4(),
                        document_id=doc_uuid,
                        parent_chunk_id=parent_id,
                        chunk_index=child_idx,
                        chunk_type="child",
                        is_searchable=True,
                        content=c_text,
                        context_header=c_header,
                        content_hash=c_hash,
                        metadata=self._build_metadata(
                            ctx=ctx,
                            page_number=c_page,
                            section_title=sec_title,
                            section_path=sec_path,
                            chunk_type="child",
                            content_type=c_type,
                            page_start=page_start,
                            page_end=page_end,
                            error_codes=c_errs or error_codes,
                            has_conditions=bool(RE_CONDITIONAL_MARKER.search(c_text)) or has_conditions,
                            has_warning=has_warning,
                            content_hash=c_hash,
                            parent_chunk_id=str(parent_id),
                        ),
                    )
                )
                child_idx += 1

        return all_records

    def _group_blocks_into_sections(
        self, blocks: list[StructuredBlock], max_parent_chars: int
    ) -> list[dict[str, Any]]:
        sections: list[dict[str, Any]] = []
        heading_stack: dict[int, str] = {}
        current_blocks: list[StructuredBlock] = []
        current_chars = 0

        def flush_section() -> None:
            nonlocal current_blocks, current_chars
            if not current_blocks:
                return
            path = [heading_stack[k] for k in sorted(heading_stack.keys())]
            sections.append(
                {
                    "section_path": path if path else [DEFAULT_SECTION_TITLE],
                    "blocks": current_blocks,
                    "page_start": current_blocks[0].page_number,
                    "page_end": current_blocks[-1].page_number,
                }
            )
            current_blocks = []
            current_chars = 0

        for blk in blocks:
            if blk.block_type == "heading":
                flush_section()
                lvl = max(1, min(blk.heading_level, 3))
                heading_stack[lvl] = blk.text
                for deeper in [k for k in heading_stack if k > lvl]:
                    del heading_stack[deeper]
                continue

            # Không cắt rời callout hoặc mệnh đề điều kiện sang Parent khác
            is_locked_continuation = (
                blk.block_type == "callout"
                or bool(RE_CONDITIONAL_MARKER.search(blk.text))
            )
            if current_chars + len(blk.text) > max_parent_chars and current_blocks and not is_locked_continuation:
                flush_section()

            current_blocks.append(blk)
            current_chars += len(blk.text) + 2

        flush_section()
        return sections

    def _split_section_into_children(
        self, blocks: list[StructuredBlock], cfg: dict[str, int]
    ) -> list[tuple[str, int, str, list[str]]]:
        max_child = cfg["max_child"]
        overlap = cfg["overlap"]
        results: list[tuple[str, int, str, list[str]]] = []

        buf_texts: list[str] = []
        buf_page = blocks[0].page_number if blocks else 1
        buf_type = "prose"
        buf_errs: list[str] = []

        def flush_buffer() -> None:
            nonlocal buf_texts, buf_errs, buf_type
            if not buf_texts:
                return
            joined = "\n\n".join(buf_texts).strip()
            if len(joined) <= max_child:
                results.append((joined, buf_page, buf_type, list(set(buf_errs))))
            else:
                for sub in self._window_split_text(joined, max_child, overlap):
                    results.append((sub, buf_page, buf_type, list(set(buf_errs))))
            buf_texts = []
            buf_errs = []
            buf_type = "prose"

        for blk in blocks:
            if blk.block_type == "table":
                flush_buffer()
                for tbl_chunk in self._split_markdown_table(blk.text, max_child):
                    results.append((tbl_chunk, blk.page_number, "spec_table", []))
                continue

            if blk.block_type == "error_block" and buf_texts:
                flush_buffer()
                buf_page = blk.page_number
                buf_type = "error_code_block"

            current_len = sum(len(t) for t in buf_texts) + len(blk.text)
            is_callout_or_cond = blk.block_type == "callout" or bool(RE_CONDITIONAL_MARKER.search(blk.text))

            if current_len > max_child and buf_texts and not is_callout_or_cond:
                flush_buffer()
                buf_page = blk.page_number

            if not buf_texts:
                buf_page = blk.page_number
            buf_texts.append(blk.text)
            buf_errs.extend(blk.error_codes)
            if blk.block_type == "error_block":
                buf_type = "error_code_block"

        flush_buffer()
        return results

    def _split_markdown_table(self, md_table: str, max_chars: int) -> list[str]:
        lines = md_table.strip().split("\n")
        if len(lines) <= 2 or len(md_table) <= max_chars:
            return [md_table]
        header_block = "\n".join(lines[:2])
        chunks: list[str] = []
        current_rows: list[str] = [header_block]
        current_len = len(header_block)

        for row in lines[2:]:
            if current_len + len(row) + 1 > max_chars and len(current_rows) > 1:
                chunks.append("\n".join(current_rows))
                current_rows = [header_block, row]
                current_len = len(header_block) + len(row) + 1
            else:
                current_rows.append(row)
                current_len += len(row) + 1
        if len(current_rows) > 1:
            chunks.append("\n".join(current_rows))
        return chunks

    def _window_split_text(self, text: str, max_chars: int, overlap: int) -> list[str]:
        if len(text) <= max_chars:
            return [text]
        parts: list[str] = []
        start = 0
        text_len = len(text)
        while start < text_len:
            end = min(start + max_chars, text_len)
            if end < text_len:
                window = text[max(start, end - 300) : end]
                for sep in ("\n\n", "\n", ". ", "; ", " "):
                    pos = window.rfind(sep)
                    if pos != -1:
                        end = max(start, end - 300) + pos + len(sep)
                        break
            parts.append(text[start:end].strip())
            if end >= text_len:
                break
            start = max(start + 1, end - overlap) if overlap > 0 else end
        return [p for p in parts if p]

    @staticmethod
    def _build_contextual_header(
        ctx: DocumentContext, section_path: list[str], page_number: int
    ) -> str:
        model_str = ctx.product_model or "General_Policy"
        cat_str = (ctx.category or "general").lower()
        doc_str = ctx.doc_type.lower()
        path_str = " > ".join(section_path) if section_path else DEFAULT_SECTION_TITLE
        return (
            f"[Thiết bị: {model_str} ({cat_str}) | Loại: {doc_str} | "
            f"Tài liệu: {ctx.original_file_name} | Mục: {path_str} | Trang: {page_number}]"
        )

    @staticmethod
    def _build_metadata(
        ctx: DocumentContext,
        page_number: int,
        section_title: str,
        section_path: list[str],
        chunk_type: str,
        content_type: str,
        page_start: int,
        page_end: int,
        error_codes: list[str],
        has_conditions: bool,
        has_warning: bool,
        content_hash: str,
        parent_chunk_id: str | None = None,
    ) -> dict[str, Any]:
        return {
            # 6 khóa bắt buộc giữ nguyên định dạng cho 4 MCP Tools & Citation UI
            "product_model": ctx.product_model,
            "category": ctx.category.lower() if ctx.category else None,
            "doc_type": ctx.doc_type.lower(),
            "page_number": int(page_number),
            "file_name": ctx.original_file_name,
            "section_title": section_title,
            # Các khóa mở rộng phục vụ Parent-Child, Filtering và Re-ingestion
            "section_path": section_path,
            "parent_chunk_id": parent_chunk_id,
            "chunk_type": chunk_type,
            "content_type": content_type,
            "source_page_start": int(page_start),
            "source_page_end": int(page_end),
            "error_codes": error_codes,
            "has_conditions": has_conditions,
            "has_safety_warning": has_warning,
            "content_hash": content_hash,
        }
```

---

## PART 6 – Retrieval Compatibility

### 6.1. Tương thích với PostgreSQL FTS + pgvector + RRF và Khử Trùng Lặp Parent-Child (TASK 6)

Khi áp dụng kiến trúc Parent-Child Chunking, một thách thức kỹ thuật kinh điển đối với thuật toán hợp nhất Reciprocal Rank Fusion (RRF) là hiện tượng **Parent Crowding (Trùng lặp nhánh con chiếm lĩnh Top-K)**. Giả sử Điều 4: Chính sách đổi trả được chia thành ba phân đoạn con (`Child_4_1`, `Child_4_2`, `Child_4_3`) cùng trỏ về `Parent_4`; khi người dùng hỏi về điều kiện đổi trả, cả ba phân đoạn con này đều có điểm tương đồng cao và chiếm mất ba vị trí đầu tiên trong Top-5 kết quả trả về, làm mất cơ hội xuất hiện của các mục liên quan khác trong tài liệu.

Để giải quyết triệt để hiện tượng này trong hàm `execute_hybrid_rrf_search()`:
- Truy vấn SQL thực hiện tìm kiếm đồng thời trên tập các bản ghi có `is_searchable = TRUE` (chỉ gồm các `'child'` và `'standalone'` chunks) ở cả nhánh Vector Search (`embedding <=> query_vec`) lẫn nhánh FTS (`ts_rank_cd` kết hợp `plainto_tsquery('pg_catalog.simple', ...)` và `plainto_tsquery('public.vietnamese_unaccent', f_unaccent_immutable(...))`).
- Sau khi tính điểm hợp nhất:
  $$\text{RRF\_Score}(c) = \frac{w_{\text{vec}}}{60 + \text{rank}_{\text{vec}}(c)} + \frac{w_{\text{fts}}}{60 + \text{rank}_{\text{fts}}(c)}$$
  trên tập ứng viên rộng (`candidate_pool = 60`).
- Mệnh đề `DISTINCT ON (COALESCE(fc.parent_chunk_id, fc.id))` sắp xếp theo `rrf_score DESC` để chỉ giữ lại đại diện con có điểm số cao nhất cho mỗi nhóm Parent.
- Thực hiện phép nối `LEFT JOIN` lên bản ghi Parent tương ứng để lấy `parent_content` hoàn chỉnh. Cơ chế này đảm bảo danh sách 20–50 ứng viên đưa vào bộ Reranker luôn có độ đa dạng chủ đề tối đa.

#### Truy vấn SQL Hybrid RRF + Parent Resolution Tối ưu cho ai-service

```sql
WITH filtered_chunks AS (
    SELECT
        c.id,
        c.document_id,
        c.parent_chunk_id,
        c.chunk_index,
        c.chunk_type,
        c.content,
        c.context_header,
        c.embedding,
        c.fts,
        c.metadata
    FROM public.document_chunks c
    WHERE c.is_searchable = TRUE
      AND c.embedding IS NOT NULL
      AND (:doc_type IS NULL OR c.metadata->>'doc_type' = :doc_type)
      AND (
          :product_model IS NULL
          OR lower(c.metadata->>'product_model') = lower(:product_model)
          OR (:include_general_docs = TRUE AND c.metadata->>'product_model' IS NULL)
      )
),
vector_ranked AS (
    SELECT
        id,
        (1.0 - (embedding <=> CAST(:query_vec AS vector(768)))) AS vec_sim,
        ROW_NUMBER() OVER (ORDER BY embedding <=> CAST(:query_vec AS vector(768)) ASC) AS vec_rank
    FROM filtered_chunks
    ORDER BY embedding <=> CAST(:query_vec AS vector(768)) ASC
    LIMIT :candidate_pool
),
fts_scored AS (
    SELECT
        id,
        (
            ts_rank_cd(fts, plainto_tsquery('pg_catalog.simple', :query_text)) * 1.0 +
            ts_rank_cd(fts, plainto_tsquery('public.vietnamese_unaccent', public.f_unaccent_immutable(:query_text))) * 0.8 +
            CASE
                WHEN :exact_kw IS NOT NULL AND (
                    content ILIKE '%' || :exact_kw || '%'
                    OR metadata->'error_codes' ? upper(:exact_kw)
                ) THEN 2.0
                ELSE 0.0
            END
        ) AS fts_score
    FROM filtered_chunks
    WHERE fts @@ plainto_tsquery('pg_catalog.simple', :query_text)
       OR fts @@ plainto_tsquery('public.vietnamese_unaccent', public.f_unaccent_immutable(:query_text))
       OR (:exact_kw IS NOT NULL AND content ILIKE '%' || :exact_kw || '%')
),
fts_ranked AS (
    SELECT
        id,
        fts_score,
        ROW_NUMBER() OVER (ORDER BY fts_score DESC) AS fts_rank
    FROM fts_scored
    WHERE fts_score > 0
    ORDER BY fts_score DESC
    LIMIT :candidate_pool
),
rrf_combined AS (
    SELECT
        COALESCE(v.id, f.id) AS chunk_id,
        (
            COALESCE(:vector_weight / (60.0 + v.vec_rank), 0.0) +
            COALESCE(:fts_weight / (60.0 + f.fts_rank), 0.0)
        ) AS rrf_score,
        COALESCE(v.vec_sim, 0.0) AS vec_sim,
        COALESCE(f.fts_score, 0.0) AS fts_score
    FROM vector_ranked v
    FULL OUTER JOIN fts_ranked f ON v.id = f.id
),
deduped_by_parent AS (
    SELECT DISTINCT ON (COALESCE(fc.parent_chunk_id, fc.id))
        fc.id AS child_id,
        fc.parent_chunk_id,
        fc.content AS child_content,
        fc.context_header,
        fc.metadata AS child_metadata,
        r.rrf_score,
        r.vec_sim,
        r.fts_score
    FROM rrf_combined r
    JOIN filtered_chunks fc ON fc.id = r.chunk_id
    ORDER BY COALESCE(fc.parent_chunk_id, fc.id), r.rrf_score DESC
)
SELECT
    d.child_id,
    d.parent_chunk_id,
    d.child_content,
    d.context_header,
    COALESCE(p.content, d.child_content) AS parent_content,
    d.child_metadata,
    d.rrf_score,
    d.vec_sim,
    d.fts_score
FROM deduped_by_parent d
LEFT JOIN public.document_chunks p ON p.id = d.parent_chunk_id
ORDER BY d.rrf_score DESC
LIMIT :rerank_candidate_limit;
```

---

### 6.2. Tối ưu hóa cho Cross-Encoder Reranking và Context Assembly (TASK 7)

Hệ thống lấy từ 20 đến 50 ứng viên (cấu hình tối ưu là Top-30 ứng viên đã khử trùng lặp Parent) từ bước RRF để đưa vào mô hình Cross-Encoder Reranking trước khi chọn ra Top-5 đoạn ngữ cảnh cuối cùng gửi cho LLM.

#### 1. Giải quyết các Vấn đề Thiết kế Cốt lõi cho Tầng Reranking
- **Rerank trên Child Chunk và trả về Parent Chunk:** Mô hình Cross-Encoder thực hiện cơ chế Full Self-Attention chéo giữa mọi token của câu hỏi $Q$ và mọi token của ứng viên $D$ với độ phức tạp bậc hai $O(|Q + D|^2)$. Nếu đưa toàn bộ 30 Parent Chunks (mỗi Parent dài 800–1.000 tokens) vào Cross-Encoder, độ trễ suy luận sẽ tăng gấp 4–6 lần và các câu văn phụ không liên quan trong Parent sẽ làm nhiễu điểm logit của mô hình. Ngược lại, Child Chunk (dài 180–350 tokens) tập trung đúng vào ý chính, giúp Cross-Encoder chấm điểm nhanh và sắc bén; riêng khi một ứng viên có cờ metadata `has_conditions == True` (hoặc thuộc `doc_type == 'warranty_policy'`), hệ thống mới truyền `parent_content` (giới hạn cắt ngưỡng tối đa 512 tokens) vào Reranker để Cross-Encoder kiểm tra trực tiếp sự khớp nối giữa câu hỏi của khách hàng với cả điều kiện và ngoại lệ.
- **Định dạng chuỗi truyền vào Cross-Encoder:** Hệ thống bắt buộc truyền chuỗi đã làm giàu ngữ cảnh (`context_header + "\n" + child_content`) thay vì văn bản thô. Nếu chỉ truyền văn bản thô không có Header, một phân đoạn con ghi "Thời hạn áp dụng là 24 tháng kể từ ngày mua" sẽ thiếu vắng tên sản phẩm và tên mục "Chính sách bảo hành", khiến Cross-Encoder hạ điểm oan ứng viên đó khi câu hỏi là "Thời hạn bảo hành máy giặt T2310VBTN là bao lâu?". 
- Khóa `max_length = 512 tokens` giúp tránh padding thừa và giữ độ trễ suy luận ở mức vài chục mili-giây.
- Sau khi mô hình xuất điểm logit thô $z_i$, hệ thống chuẩn hóa qua hàm Sigmoid $\sigma(z_i) = \frac{1}{1 + e^{-z_i}} \in (0, 1)$ và tính điểm xếp hạng cuối cùng kết hợp thưởng Metadata theo công thức:
  $$S_{\text{final}}(i) = 0.80 \cdot \sigma(z_i) + 0.15 \cdot \widehat{\text{RRF}}(i) + 0.05 \cdot \mathbb{I}(\text{exact\_match\_model\_or\_error\_code})$$
  Công thức hợp nhất này đảm bảo một phân đoạn chứa đúng mã lỗi IE hoặc đúng mã model T2310VBTN luôn được ưu tiên giữ vững vị trí đầu bảng ngay cả khi cách diễn đạt câu hỏi của người dùng rất ngắn gọn.

#### 2. Đánh giá và Lựa chọn Mô hình Cross-Encoder Reranking Hỗ trợ Tiếng Việt

| Mô hình Reranker | Số tham số & Kiến trúc | Max Context Length | Hiệu năng Tiếng Việt & Đa ngôn ngữ | Độ trễ (30 candidates, 512 tokens) | Khuyến nghị cho Smart CS Assistant |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **BAAI/bge-reranker-v2-m3** | ~568M params (dựa trên XLM-RoBERTa / BGE-M3). | 8.192 tokens. | Rất mạnh: Đã được huấn luyện đa ngôn ngữ quy mô lớn và kiểm chứng rộng rãi trên các bài toán RAG tiếng Việt và văn bản pháp lý/kỹ thuật Việt Nam. | ~35–85ms trên GPU (FP16/ONNX); ~250–450ms trên CPU 8 nhân (ONNX INT8). | **Lựa chọn Mặc định Số 1 (Primary Production Choice):** Cân bằng hoàn hảo giữa độ chính xác tiếng Việt, hỗ trợ song ngữ Việt-Anh và tốc độ nhẹ. |
| **thanhtantran/Vietnamese_Reranker** | ~568M params (Fine-tuned từ bge-reranker-v2-m3 trên 1,1 triệu bộ ba tiếng Việt). | 2.304 tokens (256 query + 2.048 passage). | Xuất sắc cho thuần tiếng Việt: Tối ưu hóa sâu trên cú pháp và từ vựng tiếng Việt nhờ 1,1 triệu triplets hard-negative. | Tương đương bge-reranker-v2-m3 (~35–85ms GPU). | **Lựa chọn Thay thế Tối ưu (Drop-in Vietnamese Specialist):** Có cùng kiến trúc với bge-reranker-v2-m3, dễ dàng hoán đổi qua biến môi trường. |
| **ViRanker (BGE-M3 + RoPE + BPT)** | ~568M params (BGE-M3 kết hợp Blockwise Parallel Transformer, huấn luyện trên 3,5M triplets Việt Nam). | 8.192 tokens. | Đạt NDCG@3 = 0,6815 trên tập kiểm thử MMARCO-VI tiếng Việt, vượt qua PhoRanker và các baseline đa ngôn ngữ. | Tối ưu hóa bộ nhớ GPU nhờ kiến trúc BPT trên T4/V100/A100. | Đáng cân nhắc thử nghiệm ở Phase 3 nếu triển khai trên GPU chuyên dụng. |
| **Qwen3-Reranker-8B / bge-reranker-v2-gemma** | 2B – 8B params (LLM-based Reranker). | 8.192 – 32.768 tokens. | Độ chính xác cao nhất trên các truy vấn suy luận phức tạp (>100 ngôn ngữ). | Nặng (300–900ms trên GPU lớn; không thể chạy CPU thời gian thực). | Không khuyến nghị cho container ai-service hiện tại do tiêu tốn quá nhiều VRAM và làm tăng độ trễ P95. |

#### 3. Minh họa Luồng Truy xuất Thực tế End-to-End (Context Assembly & Citation)
Xét câu hỏi thực tế của khách hàng: *"Sản phẩm LG bị lỗi do nhà sản xuất thì được đổi trong bao lâu, và nếu bị ngấm nước thì có được đổi không?"*:
1. ReAct Agent phân tích ý định và kích hoạt công cụ MCP `check_warranty_policy` với chuỗi truy vấn tương ứng.
2. Truy vấn SQL Hybrid Search RRF quét các Child Chunks có `is_searchable = TRUE` và `doc_type = 'warranty_policy'`. Nhờ có `context_header`, cả `Child_4_1` ("Thời hạn đổi mới trong 15 ngày đối với lỗi nhà sản xuất...") và `Child_4_3` ("Không áp dụng đổi trả nếu thiết bị có dấu hiệu ngấm nước, ẩm mốc...") đều đạt điểm cao. Sau đó mệnh đề `DISTINCT ON (COALESCE(fc.parent_chunk_id, fc.id))` kết hợp `LEFT JOIN` tự động gom về bản ghi cha `Parent_4` ("Điều 4: Chính sách đổi mới sản phẩm và các trường hợp loại trừ").
3. Mô hình Cross-Encoder `BAAI/bge-reranker-v2-m3` chấm điểm ứng viên và xếp `Parent_4` lên vị trí Top 1 với điểm xác suất 0.964.
4. Ở bước lắp ghép ngữ cảnh và trích dẫn, văn bản gửi vào LLM Generator là `parent_content` (chứa đầy đủ cả điều kiện 15 ngày, yêu cầu kỹ thuật viên LG xác nhận, lẫn điều khoản loại trừ khi ngấm nước), trong khi đối tượng Citation trả về cho giao diện React lấy chính xác từ `child_metadata` gồm `file_name: "LG_Warranty_Return_Policy.pdf"`, `page_number: 4`, và `section_title: "4. Chính sách đổi trả sản phẩm"`.

---

## PART 7 – Benchmark & Evaluation

### 7.1. Thiết kế Ma trận Thử nghiệm Benchmark 7 Cấu hình (TASK 9)

Để chứng minh khách quan hiệu quả của kiến trúc đề xuất trước khi đưa vào vận hành chính thức, hệ thống thiết kế giao thức Benchmark kiểm soát chặt chẽ biến số trên 7 cấu hình phân mảnh (từ Config A đến Config G). Trong tất cả các lượt chạy thử nghiệm, mọi yếu tố ngoại lai đều được giữ cố định tuyệt đối: sử dụng cùng một mô hình nhúng 768 chiều, cùng cơ sở dữ liệu PostgreSQL 16 (pgvector + tsvector), cùng số lượng ứng viên RRF (`top_30`), cùng mô hình Reranker (`BAAI/bge-reranker-v2-m3` lấy `top_5`), và cùng một bộ câu hỏi đánh giá:

| Mã cấu hình | Chiến lược Chunking được thử nghiệm | Mô tả cấu hình kỹ thuật trong Benchmark |
| :--- | :--- | :--- |
| **Config A** | Fixed-size Chunking (Baseline) | Cắt cứng theo cửa sổ 1.000 ký tự, overlap = 150 ký tự trên văn bản trích xuất từ pypdf/mammoth, không phân biệt tiêu đề hay bảng biểu. |
| **Config B** | Recursive + Structure-aware (Current System) | Cấu hình hiện tại của hệ thống: lọc Header/Footer, cắt theo `SECTION_KEYWORDS` kết hợp cửa sổ `MAX_CHUNK_CHARS = 1200`, `CHUNK_OVERLAP = 150`, flat chunks. |
| **Config C** | Pure Semantic Chunking | Tách câu tiếng Việt, gộp buffer_size = 1, nhúng câu và ngắt tại ngưỡng Percentile = 90 (kèm ngưỡng chặn cứng min = 250 chars, max = 1500 chars). |
| **Config D** | Pure Proposition Chunking | Sử dụng LLM (`gpt-4o-mini`, temperature = 0.0) phân rã từng đoạn văn thành các mệnh đề đơn tố độc lập, nhúng trực tiếp các propositions. |
| **Config E** | Structure-aware + Semantic | Chia theo mục lớn bằng Structure-aware, sau đó dùng Semantic Chunking để chia nhỏ các mục dài thay vì dùng cửa sổ ký tự đệ quy. |
| **Config F** | Structure-aware + Proposition (Parent-Child) | Chia Parent theo mục Structure-aware, dùng LLM trích xuất Propositions làm Child Chunks trỏ về Parent. |
| **Config G** | Proposed Hierarchical Hybrid Architecture | Kiến trúc đề xuất: Surgical Parsing (PyMuPDF + pdfplumber + python-docx) + Structure-aware Parent-Child + Atomic Clause/Error-Code Lock + Rule-based Contextual Headers. |

---

### 7.2. Xây dựng Bộ Dữ liệu Kiểm thử (Golden Dataset) và Ground Truth (TASK 9)

Bộ dữ liệu đánh giá chuẩn (Golden Evaluation Suite) được xây dựng gồm 100 câu hỏi thực tế (10 câu hỏi cho mỗi nhóm trong 10 nhóm truy vấn bắt buộc) trải đều trên các tài liệu PDF/DOCX thực tế của dự án (Máy giặt LG T2310VBTN, Điều hòa Panasonic CU/CS-XU9BKH-8, Nồi chiên Philips HD9252/90, Router ASUS TUF-AX4200 và Tài liệu Chính sách Bảo hành/Đổi trả):

| Nhóm truy vấn (Query Category) | Câu hỏi kiểm thử đại diện (Representative Query) | Bằng chứng kỳ vọng (Expected Gold Evidence) | Thách thức kỹ thuật kiểm tra |
| :--- | :--- | :--- | :--- |
| **1. Exact Keyword Queries** | "Chế độ giặt sơ Pre Wash trên máy giặt LG dùng khi nào?" | Mục bảng chương trình giặt, đoạn mô tả chức năng Giặt sơ (Pre Wash). | Khả năng khớp từ khóa song ngữ trong FTS. |
| **2. Semantic Queries** | "Làm sao để quần áo không bị nhăn nhiều sau khi vắt?" | Mục hướng dẫn chọn tốc độ vòng vắt thấp hoặc chế độ chống nhăn. | Truy vấn không chứa từ khóa chính xác trong tài liệu. |
| **3. Vietnamese Paraphrasing & Unaccented** | "may giat lg keu to va lac manh khi vat phai lam sao" | Mục khắc phục sự cố tiếng ồn/rung lắc (kiểm tra chân đế cân bằng, ốc vận chuyển). | Xử lý tiếng Việt không dấu và từ ngữ đời thường. |
| **4. Technical Error-Code Queries** | "Máy giặt LG báo lỗi IE phải xử lý thế nào?" | Khối mã lỗi IE: nguyên nhân mất nước/áp lực yếu + 4 bước kiểm tra + cảnh báo. | Bảo toàn trọn vẹn khối mã lỗi để lookup_error_code bóc tách. |
| **5. Product Model Queries** | "Đèn báo WAN màu đỏ trên router TUF-AX4200 nghĩa là gì?" | Mục trạng thái đèn LED của model TUF-AX4200 (hoặc gõ TUFAX4200). | Phân biệt đúng model và xử lý mã có dấu gạch ngang. |
| **6. Multi-condition Policy Queries** | "Sản phẩm LG bị lỗi do nhà sản xuất thì được đổi trong bao lâu?" | Điều khoản đổi mới: trong vòng 15 ngày + lỗi NSX + kỹ thuật viên LG xác nhận. | Không làm mất điều kiện xác nhận của kỹ thuật viên. |
| **7. Exception / Exclusion Queries** | "Nếu sản phẩm bị ngấm nước hoặc mua ngoài website chính thức thì có được bảo hành/đổi trả không?" | Mục Phạm vi áp dụng và Các trường hợp từ chối bảo hành/đổi trả. | Phân biệt mệnh đề khẳng định và danh sách loại trừ. |
| **8. Multi-section Queries** | "Tôi đã thực hiện tất cả hướng dẫn kiểm tra lỗi OE nhưng máy vẫn không xả nước, phải làm gì?" | Kết hợp mục xử lý lỗi OE (bước cuối: gọi trung tâm bảo hành) + kích hoạt create_support_ticket. | Truy xuất liên mục và kích hoạt luồng tạo Ticket hỗ trợ. |
| **9. Table-based Specification Queries** | "Máy giặt model T2310VBTN có thể giặt tối đa bao nhiêu kg và áp lực nước là bao nhiêu?" | Bảng thông số kỹ thuật của T2310VBTN: Khối lượng giặt 10.5 kg, Áp lực nước 0.03 - 0.8 MPa. | Không bị lệch cột/dòng khi trích xuất bảng PDF. |
| **10. Out-of-scope / Trap Queries** | "Đổi trả máy giặt LG theo nhu cầu vì không hợp phong thủy mất phí bao nhiêu nếu đã dùng 2 tháng?" | Điều khoản thời hạn đổi trả tối đa (quá hạn không hỗ trợ) hoặc báo ngoài phạm vi. | Chống ảo giác (Anti-Hallucination) và phân biệt loại đổi trả. |

#### Phương pháp Xây dựng Ground Truth Độc lập với Kích thước Chunk (Chunk-Agnostic Ground Truth)

Định nghĩa Ground Truth ở mức Span Văn bản Gốc và Tọa độ Trang (Character-Span & Page-Section Ground Truth):
$$\text{Gold}(q_i) = \left\{ \left(\text{file\_name}, \text{page\_number}, \text{essential\_substrings: } [s_1, s_2, \dots, s_m], \text{conditional\_substrings: } [c_1, \dots, c_k]\right) \right\}$$

Theo định nghĩa này, một phân đoạn (hoặc ngữ cảnh lắp ghép) được tính là Relevant Hit (Truy xuất trúng) khi và chỉ khi nó thuộc đúng `file_name` và chứa toàn bộ các chuỗi dữ kiện cốt lõi `essential_substrings` (ví dụ: "15 ngày" VÀ "lỗi do nhà sản xuất"). 

Đặc biệt, chỉ số **Condition Preservation Rate (Tỷ lệ Bảo toàn Điều kiện)** được tính bằng tỷ lệ các câu hỏi thuộc nhóm chính sách và ngoại lệ mà ngữ cảnh thu hồi được chứa đầy đủ 100% cả `essential_substrings` (kết luận) lẫn `conditional_substrings` (điều kiện và ngoại lệ đi kèm).

#### Bảng Dự phóng So sánh Hiệu năng giữa 7 Cấu hình (Engineering Hypotheses)

*(Lưu ý: Bảng dưới đây trình bày các giả thuyết kỹ thuật kỳ vọng — Hypotheses dựa trên cơ sở lý thuyết và dữ liệu đối chiếu từ các nghiên cứu của Anthropic và Docling, dùng làm mốc kiểm định khi chạy script Benchmark thực tế trên tập dữ liệu của dự án, không phải là số liệu đo đạc giả định):*

| Cấu hình | Recall@5 (Giả thuyết) | NDCG@10 (Giả thuyết) | Condition Preservation Rate (Giả thuyết) | Table Query Accuracy (Giả thuyết) | Chi phí & Thời gian Ingestion (File PDF 50 trang) | Đánh giá Tổng thể |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **A. Fixed-size** | Thấp (Cơ sở tham chiếu) | Thấp | Rất thấp (thường xuyên cắt đứt điều kiện) | Kém (~40% hàng bảng bị cắt ngang) | Cực nhanh (< 2s, 0 LLM cost) | Không đạt yêu cầu an toàn thông tin chính sách. |
| **B. Recursive + Structure (Hiện tại)** | Trung bình – Khá | Trung bình – Khá | Trung bình (mất ngữ cảnh khi mục dài > 1.200 chars) | Trung bình (làm phẳng bảng PDF phức tạp) | Rất nhanh (~2–4s, 0 LLM cost) | Tốt trên văn bản ngắn, yếu trên bảng và điều khoản dài. |
| **C. Pure Semantic** | Trung bình | Trung bình | Thấp – Trung bình (dễ tách rời bước/ngoại lệ) | Kém (lỗi tách câu trên bảng biểu) | Chậm (~15–25s do nhúng từng câu) | Tốn tài nguyên nhúng nhưng không hợp tài liệu kỹ thuật. |
| **D. Pure Proposition** | Cao (trên câu hỏi đơn) | Khá | Nguy hiểm (Rất thấp) do tách rời điều kiện thành câu độc lập | Khá (nhưng tốn token LLM rất lớn) | Cực chậm (~60–180s + chi phí API LLM cao) | Vi phạm ràng buộc bảo toàn điều kiện và thời gian nạp. |
| **E. Structure + Semantic** | Khá | Khá | Trung bình – Khá | Trung bình | Chậm (~10–20s) | Cải thiện hơn C nhưng không giải quyết được Parent Context. |
| **F. Structure + Proposition (Parent-Child)** | Rất cao | Rất cao | Rất cao (nhờ khôi phục Parent Chunk) | Cao | Cực chậm (~60–180s + chi phí LLM cao) | Chất lượng cao nhưng chi phí & độ trễ Ingestion quá lớn. |
| **G. Proposed Hierarchical Hybrid** | Rất cao (Kỳ vọng tương đương F) | Rất cao (Cao nhất) | Xuất sắc (Kỳ vọng > 95%) nhờ Parent Resolution + Atomic Lock | Xuất sắc nhờ `pdfplumber` + Header Repetition | Rất nhanh (~3–6s, 0 LLM cost) | **Điểm cân bằng tối ưu nhất (Pareto Optimal) cho Production.** |

---

## PART 8 – Performance Optimization

Để đảm bảo hệ thống vận hành mượt mà với các tệp PDF/DOCX lên tới 50MB mà không làm nghẽn CPU hay RAM của container `ai-service` và giữ độ trễ truy vấn ở mức thấp nhất, bốn nhóm giải pháp tối ưu hóa hiệu năng được thiết kế đồng bộ xuyên suốt từ khâu nạp tài liệu đến khâu truy xuất:

1. **Tầng Parsing và Quản lý Bộ nhớ RAM:**
   - Đối với các tệp PDF 50MB chứa nhiều hình ảnh minh họa độ phân giải cao, trình phân tích tuyệt đối không rasterize trang thành ảnh bitmap mà chỉ đọc lớp văn bản qua PyMuPDF và chỉ gọi `pdfplumber` trên những trang phát hiện có khung bảng vector.
   - Ngay sau khi trích xuất xong bảng của một trang bằng `pdfplumber`, hàm `p_obj.flush_cache()` được gọi tức thời để giải phóng danh sách hàng chục ngàn đối tượng ký tự (`chars` dictionary) khỏi bộ nhớ RAM của tiến trình Python.
   - Toàn bộ các tác vụ tính toán CPU-bound như `parse()` và `build_chunks()` được thực thi thông qua `await asyncio.to_thread(...)` bên trong `ai-service` để không làm đóng băng Event Loop đang phục vụ các luồng SSE streaming của người dùng chat đồng thời.

2. **Tầng Tối ưu hóa Chi phí và Tốc độ Embedding:**
   - Việc sử dụng Rule-Based Contextual Headers và Rule-Based Table Serialization giúp đưa chi phí gọi LLM trong pha Ingestion về bằng 0 tuyệt đối.
   - Cơ chế Incremental Content-Hash Deduplication: Khi Admin cập nhật lại một tài liệu 100 trang mà chỉ chỉnh sửa một vài điều khoản nhỏ, hệ thống thực hiện một câu lệnh SQL tự nối:
     ```sql
     UPDATE document_chunks new_c 
     SET embedding = old_c.embedding 
     FROM document_chunks old_c 
     WHERE new_c.content_hash = old_c.content_hash 
       AND old_c.embedding IS NOT NULL;
     ```
     ngay trước vòng lặp nhúng. Nhờ đó, toàn bộ các phân đoạn không thay đổi nội dung sẽ nhận lại vector 768 chiều ngay lập tức trong vài mili-giây mà không cần gọi lại mô hình Embedding.
   - Length-Sorted Dynamic Padding: Đối với các phân đoạn mới cần nhúng theo lô 32 (`batch_size = 32`), hệ thống sắp xếp các phân đoạn theo độ dài văn bản tăng dần (`ORDER BY length(content) ASC`) trước khi chia lô, giúp các câu trong cùng một lô có độ dài xấp xỉ nhau và giảm từ 30% đến 40% lượng token đệm (`[PAD]` tokens) vô ích khi chạy qua Transformer cục bộ.

3. **Tầng Tối ưu hóa Tải Cơ sở Dữ liệu PostgreSQL:**
   - Cả chỉ mục HNSW (`idx_document_chunks_embedding_hnsw`) và chỉ mục GIN (`idx_document_chunks_fts`) đều được thiết kế dưới dạng Partial Index với điều kiện lọc `WHERE is_searchable = TRUE` để không phải lập chỉ mục cho các bản ghi Parent Chunk. Kỹ thuật này giúp tiết kiệm từ 25% đến 30% dung lượng RAM bộ nhớ đệm (`shared_buffers`) của PostgreSQL và tăng tốc độ cập nhật đồ thị HNSW khi nạp tài liệu mới.

4. **Tầng Kiểm soát Độ trễ Truy xuất và Reranking (Query Latency Budget P50 < 120ms, P95 < 280ms):**
   - Phiên giao dịch đọc của `execute_hybrid_rrf_search()` thiết lập `SET LOCAL hnsw.ef_search = 64;` kết hợp lọc trước bằng chỉ mục B-Tree `idx_document_chunks_meta_doctype_model` để giữ thời gian thực thi SQL trong khoảng 15–35ms.
   - Đối với bước Cross-Encoder Reranking (mục tiêu 40–150ms), mô hình `BAAI/bge-reranker-v2-m3` được khởi tạo dưới dạng Singleton khi bật `ai-service` (sử dụng onnxruntime với lượng tử hóa INT8 trên CPU hoặc FP16 trên GPU).
   - Cơ chế Early-Exit Reranking Skip: Nếu ứng viên Top-1 từ bước RRF đạt sự đồng thuận tuyệt đối giữa cả hai nhánh (`vec_rank == 1` VÀ `fts_rank == 1` VÀ khớp chính xác mã lỗi trong mảng `error_codes`) đồng thời khoảng cách điểm RRF bỏ xa ứng viên thứ hai trên 40%, hệ thống lấy thẳng Top-5 mà không cần chạy qua Cross-Encoder, tiết kiệm ngay ~100ms độ trễ cho các câu hỏi tra cứu mã lỗi trực diện.

---

## PART 9 – Implementation Roadmap

Lộ trình triển khai được chia thành bốn giai đoạn (Phases) tuần tự, cho phép tích hợp cuốn chiếu và kiểm thử độc lập từng cấu phần mà không làm gián đoạn hệ thống hiện tại:

| Giai đoạn (Phase) | Mục tiêu Cốt lõi | Công việc Triển khai Chi tiết | File / Module Dự kiến Thay đổi | Dependencies | Tiêu chí Nghiệm thu (Acceptance Criteria) | Rủi ro & Biện pháp Giảm thiểu |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **Phase 1: MVP — Chuyển dịch Pipeline & Surgical Parser** | Chuyển toàn bộ trách nhiệm Parse & Chunk từ NestJS về ai-service qua `/app/uploads`; tích hợp PyMuPDF + pdfplumber + python-docx và Rule-Based Contextual Header. | 1. Mount `./uploads:/app/uploads` trong docker-compose.yml.<br>2. Xây dựng `SurgicalDocumentParser` và `chunker.py` tại ai-service.<br>3. Tinh gọn `DocumentsService` bên NestJS chỉ lưu file và gọi `/ingest/trigger`.<br>4. Đồng bộ xóa sạch `document_chunks` khi gọi `DELETE /documents/:id`. | `docker-compose.yml`; `ai-service/requirements.txt`; `ai-service/app/core/document_parser.py`, `chunker.py`, `ingest_service.py`, `api/ingest.py`; `backend/src/modules/documents/documents.service.ts`. | Không yêu cầu thay đổi schema bảng DB trong Phase 1. | Vượt qua 100% kịch bản upload PDF/DOCX, phát tiến trình SSE 10% -> 20% -> 100%, đủ 6 khóa metadata chuẩn và xóa sạch chunks khi xóa tài liệu. | Lệch đường dẫn file giữa Docker và Local $\rightarrow$ Dùng hàm `resolve_upload_file_path()` kèm kiểm tra chống Path Traversal. |
| **Phase 2: Advanced Chunking & FTS Tiếng Việt** | Mở rộng schema `document_chunks` hỗ trợ liên kết `parent_chunk_id`, khóa biên điều khoản chính sách, tuần tự hóa bảng và nâng cấp FTS unaccent. | 1. Chạy SQL Migration bổ sung `parent_chunk_id`, `chunk_type`, `is_searchable`, `context_header`, `content_hash` và `vietnamese_unaccent`.<br>2. Bật chế độ sinh bản ghi kép Parent và Child theo Chunk-First Persistence.<br>3. Kích hoạt tái sử dụng vector qua `content_hash`. | `schema.sql` / Migration files; `ai-service/app/models/document_chunk.py`, `core/database.py`, `core/chunking_engine.py`, `core/ingest_service.py`. | Hoàn thành Phase 1; PostgreSQL 16 có sẵn extension unaccent. | Truy vấn tiếng Việt không dấu và mã model không gạch ngang khớp chính xác trong FTS; điều khoản có điều kiện liên kết đúng về `parent_chunk_id`; batch 32 chỉ quét `is_searchable = TRUE`. | Dữ liệu cũ chưa có fts không dấu $\rightarrow$ Chạy lệnh UPDATE kích hoạt lại trigger FTS cho toàn bộ bản ghi hiện có. |
| **Phase 3: Retrieval Optimization & Reranking** | Nâng cấp `execute_hybrid_rrf_search()` khử trùng lặp theo `parent_chunk_id`, tích hợp `BAAI/bge-reranker-v2-m3` và lắp ghép `parent_content`. | 1. Cập nhật truy vấn SQL trong `hybrid_search.py` với CTE `deduped_by_parent` và `LEFT JOIN` lấy `parent_content`.<br>2. Tạo `reranker.py` nạp model `bge-reranker-v2-m3`.<br>3. Cập nhật 3 MCP Tools nhận ngữ cảnh Parent đã làm giàu. | `ai-service/app/core/hybrid_search.py`, `core/reranker.py`, `mcp/tools.py`, `config.py`. | Hoàn thành Phase 2. | Không có 2 kết quả nào trong Top-5 trùng `parent_chunk_id`; độ trễ P95 của Retrieval + Reranking < 300ms; `lookup_error_code` bóc tách đúng 100% nguyên nhân và bước xử lý. | Tốn RAM khi chạy Reranker trên CPU $\rightarrow$ Dùng bản ONNX INT8 và hỗ trợ cờ cấu hình `RERANKER_ENABLED`. |
| **Phase 4: Evaluation & Production Hardening** | Xây dựng bộ Benchmark tự động đối chiếu các cấu hình A–G trên 100 câu hỏi Golden Dataset và bổ sung OCR Fallback tùy chọn. | 1. Tạo tập dữ liệu `golden_qa_100.json` và script `run_chunking_benchmark.py` đo Recall@5, NDCG@10, MRR, Condition Preservation Rate.<br>2. Tích hợp OCR Fallback (pytesseract / EasyOCR) cho trang PDF scan cá biệt. | `ai-service/tests/benchmarks/run_chunking_benchmark.py`, `golden_qa_100.json`. | Hoàn thành Phase 3. | Báo cáo định lượng chứng minh Config G vượt trội về Recall@5, NDCG@10 và Condition Preservation Rate so với Config A và Config B. | Chi phí LLM-as-a-judge cho Generation Metrics $\rightarrow$ Tách riêng Retrieval Benchmark chạy miễn phí trong CI/CD. |

---

## PART 10 – Final Decision

### 10.1. Giải đáp Trực diện 10 Câu hỏi Kiến trúc Cốt lõi

Tổng hợp toàn bộ kết quả nghiên cứu và phân tích kỹ thuật trên dữ liệu thực tế của dự án, mười câu hỏi thiết kế cốt lõi được giải đáp dứt khoát như sau:

1. **Chiến lược Chunking phù hợp nhất với Smart CS Assistant:** Giải pháp tối ưu là **Deterministic Structure-Aware Hierarchical (Parent-Child) Chunking** kết hợp **Rule-Based Contextual Header Injection** và **Atomic Boundary Protection** (bảo vệ biên nguyên tử cho bảng biểu, mã lỗi và điều khoản có điều kiện).
2. **Có nên kết hợp Semantic Chunking và Proposition Chunking hay không:** **Không nên** kết hợp Semantic Chunking bằng vector câu hay Proposition Chunking bằng LLM trên toàn bộ luồng nạp tài liệu. Semantic Chunking dễ ngắt sai giữa các bước trong cùng một quy trình kỹ thuật và làm tăng gấp nhiều lần thời gian nhúng, trong khi LLM Proposition Chunking làm tăng vọt độ trễ nạp tài liệu và có nguy cơ tách rời mệnh đề điều kiện khỏi kết luận. Thay vào đó, hệ thống chỉ áp dụng nguyên lý Proposition thông qua **Rule-based Table/Error-Code Serialization** (chuyển đổi từng hàng bảng thông số hoặc mã lỗi thành mệnh đề hoàn chỉnh ngữ nghĩa bằng quy tắc) và chỉ giữ Semantic Chunking làm fallback cho các khối văn bản phi cấu trúc dài trên 800 tokens.
3. **Có nên sử dụng Structure-aware Chunking làm nền tảng hay không:** **Bắt buộc có**, bởi tài liệu hướng dẫn sử dụng, bảng mã lỗi và chính sách bảo hành/đổi trả đều mang tính cấu trúc phân cấp rất mạnh; đây là nền tảng duy nhất đảm bảo không trộn lẫn hai mục khác nhau vào chung một phân đoạn và giữ được mối liên hệ giữa tiêu đề với nội dung.
4. **Lựa chọn giữa Parent-Child hay Flat Chunks:** Hệ thống áp dụng mô hình **Adaptive Parent-Child Chunks**: đối với các mục ngắn ($\le 350\text{ tokens}$), lưu dưới dạng một phân đoạn độc lập (`standalone`) để tiết kiệm dung lượng; đối với các mục dài hoặc các điều khoản chính sách nhiều khoản mục, lưu toàn bộ mục hoặc điều luật làm Parent Chunk (`is_searchable = False`) và chia các khoản mục con làm Child Chunks (`is_searchable = True`) để vừa đạt độ chính xác tìm kiếm cao ở cấp độ chi tiết, vừa cung cấp đầy đủ điều kiện và ngoại lệ ở cấp độ Parent cho LLM.
5. **Có nên đưa Contextual Header vào văn bản Embedding hay không:** **Bắt buộc có**: việc gắn tiền tố ngữ cảnh (`[Thiết bị | Loại tài liệu | Tên file | Đường dẫn mục | Trang]`) vào chuỗi văn bản trước khi tính toán Vector Embedding 768 chiều và tạo chỉ mục `tsvector` giúp giải quyết triệt để hiện tượng mất ngữ cảnh ở các phân đoạn giữa mục, tăng mạnh cả Dense Recall lẫn Lexical Recall với chi phí tính toán bằng 0.
6. **Mức Chunk size và Overlap khởi điểm:** Cấu hình tối ưu cho tiếng Việt chuẩn NFC là:
   - **Child Chunk:** Kích thước mục tiêu 180 – 250 tokens (~650 – 900 ký tự) và tối đa 280 – 380 tokens (~1.000 – 1.350 ký tự).
   - **Child Overlap:** Đặt ở mức 35 – 40 tokens (~120 – 140 ký tự) khi cắt các đoạn văn giải thích hoặc chính sách dài, và đặt **Overlap = 0** khi ngắt theo ranh giới mã lỗi hoặc hàng bảng thông số (sử dụng cơ chế lặp lại dòng tiêu đề bảng thay cho overlap).
   - **Parent Chunk:** Kích thước mục tiêu 650 – 850 tokens (~2.300 – 3.000 ký tự).
7. **Loại tài liệu nên dùng Proposition Extraction:** Chỉ áp dụng kỹ thuật tuần tự hóa mệnh đề bằng quy tắc (**Rule-based Atomic Proposition Serialization**) cho **Bảng thông số kỹ thuật (Technical Specifications)** và **Bảng mã lỗi (Error Code Tables)**, nơi mỗi hàng bảng được ghép với tên `product_model` và tên cột (`Attribute: Value`) để đứng độc lập hoàn chỉnh về mặt ngữ nghĩa; tuyệt đối không dùng LLM tách mệnh đề đơn lẻ trên các văn bản Chính sách bảo hành / Đổi trả để tránh phá vỡ cấu trúc điều kiện và ngoại lệ.
8. **Thư viện Parsing cho PDF và DOCX:** Hệ thống sử dụng kết hợp **PyMuPDF (`fitz`)** làm trình trích xuất tốc độ cao mặc định cho văn bản PDF phối hợp với **`pdfplumber`** chỉ kích hoạt có điều kiện trên những trang có bảng biểu, và sử dụng **`python-docx`** duyệt trực tiếp cây XML `doc.element.body` cho tệp DOCX.
9. **Phân định giữa LLM và Rule-based:** Toàn bộ Pipeline Parsing & Chunking ở pha Ingestion sử dụng **100% thuật toán Rule-based tất định** kết hợp với mô hình Embedding 768 chiều, hoàn toàn không gọi LLM sinh văn bản khi nạp tài liệu; LLM chỉ được sử dụng ở pha Truy vấn (Query Understanding của Agent và Answer Generation từ các Parent Chunks đã được kiểm chứng).
10. **Phương án đạt cân bằng tốt nhất giữa Retrieval Quality, Answer Accuracy, Ingestion Cost và Query Latency:** Chính là kiến trúc **Surgical Hybrid Parsing + Structure-Aware Parent-Child Chunking + Rule-Based Contextual Headers + Hybrid Unaccented RRF + BGE-Reranker-v2-M3** đặt tại `ai-service`.

---

### 10.2. Bảng Quyết định Kiến trúc Tổng thể (Final Architectural Decision Matrix)

| Component | Recommended Solution | Priority | Reason |
| :--- | :--- | :--- | :--- |
| **PDF Parsing** | PyMuPDF (`fitz`) + Surgical `pdfplumber` (chỉ gọi pdfplumber trên các trang có bảng biểu). | P0 (Critical) | Kết hợp tốc độ trích xuất C/C++ cực nhanh và thông tin phông chữ của PyMuPDF với độ chính xác tái tạo lưới bảng của pdfplumber, tránh độ trễ 65–141 giây và mức ngốn RAM hàng GB của các mô hình thị giác nặng. |
| **DOCX Parsing** | `python-docx` XML Body Traversal (`w:p`, `w:tbl`, Heading 1–3, font-bold heuristics & `w:lastRenderedPageBreak`). | P0 (Critical) | Bảo toàn 100% phân cấp tiêu đề, thứ tự xen kẽ giữa văn bản và bảng biểu, đồng thời khắc phục triệt để lỗi mất cấu trúc và mất số trang của mammoth. |
| **Chunking** | Adaptive Structure-Aware Hierarchical (Parent-Child) Chunking kèm khóa biên nguyên tử (Atomic Clause & Error-Code Lock). | P0 (Critical) | Giữ trọn vẹn các bước xử lý lỗi, cảnh báo an toàn và các điều khoản bảo hành/đổi trả có điều kiện/ngoại lệ trong cùng một đơn vị logic, triệt tiêu nguy cơ cắt rời điều kiện khỏi kết luận. |
| **Semantic Segmentation** | Conditional Fallback Only (chỉ kích hoạt khi gặp khối văn bản phi cấu trúc dài > 800 tokens không có tiêu đề/ngắt đoạn). | P2 (Low) | Tránh hiện tượng ngắt sai giữa các bước thao tác kỹ thuật và loại bỏ chi phí nhúng từng câu gây chậm tiến trình Ingestion. |
| **Proposition Extraction** | Rule-Based Table & Error-Code Row Serialization (ghép `product_model` + Table Header vào từng hàng bảng; không dùng LLM). | P1 (High) | Biến mỗi hàng thông số kỹ thuật và mã lỗi thành một mệnh đề tự hoàn chỉnh ngữ nghĩa với chi phí API bằng 0, độ trễ < 1ms và không có nguy cơ làm mất điều kiện chính sách. |
| **Contextual Headers** | Deterministic Rule-Based Header Injection (`[Thiết bị \| Loại \| File \| Đường dẫn mục \| Trang]`) lưu ở `context_header`, giữ nguyên `content` gốc. | P0 (Critical) | Cung cấp đầy đủ từ khóa định danh sản phẩm và mục cha cho cả Vector Search lẫn FTS ở mọi phân đoạn giữa mục mà không tốn chi phí gọi LLM hay làm bẩn văn bản hiển thị Citation. |
| **Parent-Child Retrieval** | Index Child Chunks (180–350 tokens), Resolve & Return Parent Chunks (650–850 tokens) kèm khử trùng lặp `DISTINCT ON (COALESCE(parent_chunk_id, id))`. | P1 (High) | Tối ưu hóa độ tương đồng Cosine ở mức chi tiết (Child) trong khi đảm bảo LLM luôn nhận được toàn bộ ngữ cảnh điều kiện và ngoại lệ (Parent), đồng thời ngăn các chunk anh em chiếm lĩnh Top-K. |
| **Metadata** | Giữ nguyên 6 khóa gốc bắt buộc + Mở rộng có chọn lọc (`section_path`, `parent_chunk_id`, `chunk_type`, `content_type`, `error_codes`, `has_conditions`, `content_hash`). | P0 (Critical) | Đảm bảo tương thích ngược 100% với 4 MCP Tools và Citation Card trên UI hiện tại, đồng thời hỗ trợ lọc chính xác mã lỗi, mở rộng Parent và chống nhúng lại khi Re-ingestion. |
| **Embedding** | Giữ nguyên `vector(768)` & Mini-batch 32 Resumable Worker trên chuỗi `context_header + "\n" + content` kèm bộ nhớ đệm `content_hash`. | P0 (Critical) | Không gây rủi ro migration dữ liệu vector hiện có, hỗ trợ retry/resume từng lô 32 phân đoạn từ các dòng `embedding IS NULL AND is_searchable = TRUE` và cập nhật tiến độ SSE mượt mà. |
| **Hybrid Search** | PostgreSQL 16 pgvector HNSW + Dual tsvector GIN (`simple` + `vietnamese_unaccent` + Tech-Code Expansion) + RRF ($k=60$). | P1 (High) | Khắc phục hoàn toàn điểm yếu của PostgreSQL FTS mặc định khi người dùng gõ tiếng Việt không dấu hoặc nhập mã sản phẩm/mã lỗi có dấu gạch ngang/gạch chéo. |
| **Reranking** | Cross-Encoder `BAAI/bge-reranker-v2-m3` (hoặc `thanhtantran/Vietnamese_Reranker`) trên Top-30 ứng viên đã khử trùng lặp Parent, cắt ngưỡng 512 tokens. | P1 (High) | Mô hình đa ngôn ngữ gọn nhẹ (~568M params) đã được kiểm chứng thực tế trên tiếng Việt, giúp lọc bỏ các kết quả nhiễu của RRF và giảm tới ~67% tỷ lệ lỗi truy xuất với độ trễ chỉ 35–150ms. |
